"""chat_stream business logic: preflight (STOP, injection guard, budget, context), streaming generator with
incremental persistence, stop, retry, feedback, export."""

from __future__ import annotations

import hashlib
import logging
import queue
import threading
import time
import uuid
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any, cast

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from aurora.clock import utcnow
from aurora.contracts.common import AuthContext
from aurora.contracts.conversations import (
    ChatMeta,
    ChatStopIn,
    ChatStopOut,
    ChatStreamIn,
    ExportMeta,
    FeedbackIn,
    FeedbackOut,
)
from aurora.contracts.gateway import LOCAL_FALLBACK_LABEL, ChatMessage
from aurora.db import session_scope, short_session
from aurora.errors import AppError, BadRequest, Conflict, InjectionBlocked, NotFound, SystemStopped
from aurora.sse import sse_comment, sse_event

from . import integrations as ext
from .models import ChatFeedback
from .prompt import UPLOAD_CHARS, Citation, build_memory_context, build_messages, select_history
from .registry import ActiveGeneration, registry
from .sanitize import ReasoningFilter, one_line, safe_markdown, slug

log = logging.getLogger("aurora.chat_stream")

HEARTBEAT_SECONDS = 15.0
POLL_SECONDS = 0.25
FLUSH_SECONDS = 1.0
STOP_CHECK_SECONDS = 1.0
RETRYABLE = {"upstream_error", "unavailable", "rate_limited"}


@dataclass
class StreamPlan:
    factory: sessionmaker[Session]
    ctx: AuthContext
    meta: ChatMeta
    citations: list[Citation]
    stream: Any
    gw_session: Session
    active: ActiveGeneration
    notices: list[str] = field(default_factory=list)


# ---- preflight --------------------------------------------------------------------------------------------------
def _estimate_tokens(messages: list[ChatMessage], max_tokens: int | None) -> int:
    return sum(len(m.content) for m in messages) // 4 + (max_tokens or 1024)


def _scan_user_text(db: Session, ctx: AuthContext, text: str) -> tuple[bool, bool]:
    """-> (blocked, flagged). Blocked text never reaches the model."""
    scan = ext.scan_text(db, ctx, text, "user_input")
    verdict = str(ext._val(scan.verdict)) if scan is not None else "clean"
    return verdict == "blocked", verdict == "suspicious"


def _attachment_blocks(db: Session, ctx: AuthContext, ids: list[uuid.UUID]) -> tuple[list[str], bool]:
    from .prompt import untrusted_block
    blocks: list[str] = []
    blocked = False
    for uid in ids:
        text = ext.read_upload_text(db, ctx, uid, UPLOAD_CHARS)
        scan = ext.scan_text(db, ctx, text, "upload")
        verdict = str(ext._val(scan.verdict)) if scan is not None else "clean"
        if verdict == "blocked":
            blocked = True
            continue
        blocks.append(untrusted_block("upload", str(uid), text, flagged=verdict == "suspicious"))
    return blocks, blocked


def _open_plan(factory: sessionmaker[Session], ctx: AuthContext, *, conversation_id: uuid.UUID | None,
               user_text: str, model_id: uuid.UUID | None, attachments: list[uuid.UUID],
               temperature: float | None, max_tokens: int | None, retry_of: uuid.UUID | None,
               audit_action: str) -> StreamPlan:
    """Everything that can fail with a normal HTTP error happens here, before the SSE response starts."""
    blocked_msg = False
    with session_scope(factory, tenant_id=ctx.tenant_id) as db:
        ext.assert_not_stopped(db, ctx)
        ext.require_allowed(db, ctx, "chat.generate")
        blocked, flagged = (False, False) if retry_of else _scan_user_text(db, ctx, user_text)
        if blocked:
            ext.audit(db, ctx, "security.scan.blocked", resource_type="chat", outcome="denied",
                      details={"source": "user_input", "chars": len(user_text)})
            blocked_msg = True
    if blocked_msg:
        raise InjectionBlocked("Message blocked by the injection scanner")

    notices: list[str] = []
    with session_scope(factory, tenant_id=ctx.tenant_id) as db:
        conv = ext.get_conversation(db, ctx, conversation_id) if conversation_id else None
        if conv and registry.conversation_busy(ctx.tenant_id, conv.id):
            raise Conflict("A generation is already in progress for this conversation")
        existing = ext.list_messages(db, ctx, conv.id) if conv else []
        effective_model = model_id or (conv.model_id if conv else None)
        user_msg_id: uuid.UUID | None = None
        if retry_of is not None:
            idx = next((i for i, m in enumerate(existing) if m.id == retry_of), -1)
            prior = existing[:idx]
            if not prior or prior[-1].role != "user":
                raise BadRequest("Cannot find the user message to regenerate from")
            user_text = prior[-1].content
            user_msg_id = prior[-1].id
            prior = prior[:-1]
            blocked, flagged = _scan_user_text(db, ctx, user_text)
            if blocked:
                raise InjectionBlocked("Message blocked by the injection scanner")
        else:
            prior = existing
        history = select_history(prior)

        data_blocks: list[str] = []
        att_blocks, att_blocked = _attachment_blocks(db, ctx, attachments)
        if att_blocked:
            raise InjectionBlocked("An attachment was blocked by the injection scanner")
        data_blocks += att_blocks
        citations: list[Citation] = []
        try:
            mem_blocks, citations = build_memory_context(db, ctx, user_text)
            data_blocks += mem_blocks
        except AppError:
            raise
        except Exception:
            log.warning("memory retrieval failed; continuing without memory context", exc_info=True)
            notices.append("memory_unavailable")

        messages = build_messages(system_prompt=conv.system_prompt if conv else None, history=history,
                                  user_text=user_text, data_blocks=data_blocks, injection_flagged=flagged)
        ext.budget_check(db, ctx, tokens=_estimate_tokens(messages, max_tokens),
                         conversation_id=conv.id if conv else None)

        # Open the upstream stream (routing, circuit breaker, budget, STOP enforced by the gateway) on its own
        # session: it is driven by the pump thread while this generator persists on another session.
        db.commit()  # release this session's DB lock: the gateway session below needs to write (SQLite: one writer)
        gw_session = short_session(factory)
        gw_session.info["tenant_id"] = ctx.tenant_id
        try:
            stream = ext.open_stream(gw_session, ctx, messages, model_id=effective_model, task_type="chat",
                                     conversation_id=conv.id if conv else None, temperature=temperature,
                                     max_tokens=max_tokens)
            gw_session.commit()  # routing/defaults are durable now; don't hold a write lock while the pump streams
        except BaseException:
            gw_session.rollback()
            gw_session.close()
            raise
        try:
            d = stream.decision
            kind = str(ext._val(d.provider_kind))
            if conv is None:
                conv = ext.create_conversation(db, ctx, model_id=model_id)
            if user_msg_id is None:
                user_msg_id = ext.add_message(db, ctx, conv.id, "user", user_text, status="complete",
                                              attachments=list(attachments))
            asst_id = ext.add_message(db, ctx, conv.id, "assistant", "", status="streaming",
                                      model_name=d.model_name, provider_kind=kind, simulated=bool(d.simulated),
                                      parent_id=retry_of)
            ext.audit(db, ctx, audit_action, resource_type="conversation", resource_id=conv.id,
                      details={"message_id": str(asst_id), "chars": len(user_text),
                               "sha256": hashlib.sha256(user_text.encode()).hexdigest()[:16],
                               "attachments": len(attachments), "citations": len(citations),
                               "model": d.model_name, "simulated": bool(d.simulated)})
            meta = ChatMeta(conversation_id=conv.id, user_message_id=user_msg_id, assistant_message_id=asst_id,
                            model_id=d.model_id, model_name=d.model_name, provider_kind=kind,
                            simulated=bool(d.simulated),
                            label=LOCAL_FALLBACK_LABEL if d.simulated and kind == "local_fallback" else None)
            active = ActiveGeneration(message_id=asst_id, conversation_id=conv.id, tenant_id=ctx.tenant_id,
                                      user_id=ctx.user_id)
            registry.register(active)
        except BaseException:
            _close_quietly(stream)
            gw_session.rollback()
            gw_session.close()
            raise
    return StreamPlan(factory=factory, ctx=ctx, meta=meta, citations=citations, stream=stream,
                      gw_session=gw_session, active=active, notices=notices)


def _close_quietly(stream: Any) -> None:
    try:
        stream.close()
    except Exception:
        log.warning("closing upstream stream failed", exc_info=True)


def prepare_stream(factory: sessionmaker[Session], ctx: AuthContext, body: ChatStreamIn) -> StreamPlan:
    return _open_plan(factory, ctx, conversation_id=body.conversation_id, user_text=body.message,
                      model_id=body.model_id, attachments=list(body.attachments), temperature=body.temperature,
                      max_tokens=body.max_tokens, retry_of=None, audit_action="chat.message")


def prepare_retry(factory: sessionmaker[Session], ctx: AuthContext, message_id: uuid.UUID) -> StreamPlan:
    with session_scope(factory, tenant_id=ctx.tenant_id) as db:
        msg = ext.get_message(db, ctx, message_id)
        ext.get_conversation(db, ctx, msg.conversation_id)  # ownership / tenant
        if msg.role != "assistant":
            raise BadRequest("Only assistant messages can be regenerated")
        if msg.status == "streaming":
            raise Conflict("This message is still being generated")
        conv_id = msg.conversation_id
    return _open_plan(factory, ctx, conversation_id=conv_id, user_text="", model_id=None, attachments=[],
                      temperature=None, max_tokens=None, retry_of=message_id, audit_action="chat.retry")


# ---- streaming --------------------------------------------------------------------------------------------------
class _Pump(threading.Thread):
    """Drives the (blocking) upstream iterator so the SSE generator can heartbeat and react to stop."""

    def __init__(self, stream: Any, session: Session, q: queue.Queue[tuple[str, Any]],
                 cancel: threading.Event) -> None:
        super().__init__(daemon=True, name="chat-stream-pump")
        self._stream, self._session, self._q, self._cancel = stream, session, q, cancel

    def run(self) -> None:
        try:
            for chunk in self._stream:
                if self._cancel.is_set():
                    break
                self._q.put(("chunk", chunk))
            else:
                self._q.put(("end", getattr(self._stream, "result", None)))
        except BaseException as exc:  # noqa: BLE001 - forwarded to the generator
            self._q.put(("error", exc))
        finally:
            _close_quietly(self._stream)
            try:
                self._session.commit()
            except Exception:
                log.warning("gateway session commit failed", exc_info=True)
                self._session.rollback()
            finally:
                self._session.close()


def _error_payload(exc: BaseException) -> dict[str, Any]:
    if isinstance(exc, AppError):
        return {"code": exc.code, "message": exc.message, "retryable": exc.code in RETRYABLE}
    log.error("chat stream failed", exc_info=exc)
    return {"code": "internal_error", "message": "Generation failed unexpectedly", "retryable": False}


def run_stream(plan: StreamPlan) -> Iterator[str]:
    ctx, meta, active = plan.ctx, plan.meta, plan.active
    q: queue.Queue[tuple[str, Any]] = queue.Queue()
    _Pump(plan.stream, plan.gw_session, q, active.cancel).start()
    sess = short_session(plan.factory)
    sess.info["tenant_id"] = ctx.tenant_id
    flt = ReasoningFilter()
    parts: list[str] = []
    index = 0
    usage: Any = None
    finish = "stop"
    outcome: tuple[str, Any] = ("stopped", "client_disconnect")  # overwritten by every normal exit; stays for GeneratorExit
    finalized = False
    now = time.monotonic()
    last_flush = last_emit = last_stop = now
    dirty = False
    announced = (meta.model_name, meta.provider_kind, meta.simulated)

    def route_event() -> str | None:
        """The gateway may fall back to another model before the first chunk: tell the client (honesty: the
        simulated badge must match what actually answered)."""
        nonlocal announced
        d = plan.stream.decision
        cur = (d.model_name, str(ext._val(d.provider_kind)), bool(d.simulated))
        if cur == announced:
            return None
        announced = cur
        return sse_event("route", {"model_id": str(d.model_id), "model_name": cur[0], "provider_kind": cur[1],
                                   "simulated": cur[2],
                                   "label": LOCAL_FALLBACK_LABEL if cur[2] and cur[1] == "local_fallback" else None})

    def persist(status: str) -> None:
        d = plan.stream.decision  # may differ from the planned route after a pre-first-chunk fallback
        fields: dict[str, Any] = {"content": "".join(parts), "status": status, "model_name": d.model_name,
                                  "provider_kind": str(ext._val(d.provider_kind)), "simulated": bool(d.simulated)}
        if usage is not None:
            fields["prompt_tokens"] = usage.prompt_tokens
            fields["completion_tokens"] = usage.completion_tokens
        ext.update_message(sess, ctx, meta.assistant_message_id, **fields)
        sess.commit()

    try:
        yield sse_event("meta", meta.model_dump(mode="json"))
        if plan.citations:
            yield sse_event("citations", {"items": [c.as_dict() for c in plan.citations]})
        for n in plan.notices:
            yield sse_event("notice", {"code": n})
        while True:
            if active.cancel.is_set():
                outcome = ("stopped", active.reason or "user")
                break
            try:
                kind, payload = q.get(timeout=POLL_SECONDS)
            except queue.Empty:
                t = time.monotonic()
                if t - last_emit >= HEARTBEAT_SECONDS:
                    last_emit = t
                    yield sse_comment("ping")
                if t - last_stop >= STOP_CHECK_SECONDS:
                    last_stop = t
                    try:
                        ext.assert_not_stopped(sess, ctx)
                    except SystemStopped:
                        outcome = ("stopped", "system_stop")
                        break
                    finally:
                        sess.rollback()  # end the read tx: a stale snapshot can't be upgraded to a write on SQLite
                continue
            re_ev = route_event()
            if re_ev:
                yield re_ev
            if kind == "chunk":
                text = flt.feed(payload.delta or "")
                if payload.usage is not None:
                    usage = payload.usage
                if payload.finish_reason:
                    finish = payload.finish_reason
                if text:
                    parts.append(text)
                    dirty = True
                    yield sse_event("token", {"delta": text, "index": index})
                    index += 1
                    last_emit = time.monotonic()
                t = time.monotonic()
                if dirty and t - last_flush >= FLUSH_SECONDS:
                    last_flush, dirty = t, False
                    persist("streaming")
                if t - last_stop >= STOP_CHECK_SECONDS:
                    last_stop = t
                    try:
                        ext.assert_not_stopped(sess, ctx)
                    except SystemStopped:
                        outcome = ("stopped", "system_stop")
                        break
                    finally:
                        sess.rollback()  # end the read tx: a stale snapshot can't be upgraded to a write on SQLite
            elif kind == "end":
                result = payload
                if result is not None:
                    usage = usage or getattr(result, "usage", None)
                    finish = getattr(result, "finish_reason", None) or finish
                outcome = ("done", finish)
                break
            else:
                outcome = ("error", payload)
                break

        tail = flt.flush() if outcome[0] == "done" else ""
        if tail:
            parts.append(tail)
            yield sse_event("token", {"delta": tail, "index": index})
        if outcome[0] == "done" and outcome[1] == "error":
            outcome = ("error", AppError("Upstream reported an error finish", code="upstream_error"))
        status = {"done": "complete", "stopped": "stopped", "error": "error"}[outcome[0]]
        if outcome[0] != "done":
            active.cancel.set()
        persist(status)
        finalized = True
        ext.metric_inc("chat_streams_total", outcome=outcome[0], simulated=str(meta.simulated).lower())
        usage_out = ({"prompt_tokens": usage.prompt_tokens, "completion_tokens": usage.completion_tokens,
                      "cost_usd": usage.cost_usd} if usage is not None else {})
        if outcome[0] == "done":
            if usage_out:
                yield sse_event("usage", usage_out)
            yield sse_event("done", {"assistant_message_id": str(meta.assistant_message_id),
                                     "finish_reason": outcome[1], "usage": usage_out})
        elif outcome[0] == "stopped":
            yield sse_event("stopped", {"assistant_message_id": str(meta.assistant_message_id),
                                        "reason": outcome[1]})
        else:
            yield sse_event("error", _error_payload(cast("BaseException", outcome[1])))
    finally:
        if not finalized:  # client disconnected or unexpected failure: keep the partial text as stopped
            active.cancel.set()
            try:
                persist("stopped")
            except Exception:
                log.error("failed to persist partial message %s", meta.assistant_message_id, exc_info=True)
                sess.rollback()
        registry.unregister(meta.assistant_message_id)
        sess.close()


# ---- stop -------------------------------------------------------------------------------------------------------
def stop(db: Session, ctx: AuthContext, body: ChatStopIn) -> ChatStopOut:
    if body.conversation_id is None and body.message_id is None:
        raise BadRequest("conversation_id or message_id is required")
    hits = registry.stop(tenant_id=ctx.tenant_id, user_id=ctx.user_id, conversation_id=body.conversation_id,
                         message_id=body.message_id)
    for g in hits:
        ext.audit(db, ctx, "chat.stop", resource_type="conversation", resource_id=g.conversation_id,
                  details={"message_id": str(g.message_id)})
    return ChatStopOut(stopped=bool(hits))


# ---- feedback ---------------------------------------------------------------------------------------------------
def set_feedback(db: Session, ctx: AuthContext, message_id: uuid.UUID, body: FeedbackIn) -> FeedbackOut:
    msg = ext.get_message(db, ctx, message_id)
    ext.get_conversation(db, ctx, msg.conversation_id)  # raises NotFound for other users / tenants
    if msg.role != "assistant":
        raise BadRequest("Feedback can only be given on assistant messages")
    tags = list(dict.fromkeys(one_line(t, 40) for t in body.tags if one_line(t, 40)))
    comment = body.comment.strip() if body.comment and body.comment.strip() else None
    row = db.scalars(select(ChatFeedback).where(
        ChatFeedback.tenant_id == ctx.tenant_id, ChatFeedback.message_id == message_id,
        ChatFeedback.user_id == ctx.user_id)).first()
    if row is None:
        row = ChatFeedback(tenant_id=ctx.tenant_id, message_id=message_id, conversation_id=msg.conversation_id,
                           user_id=ctx.user_id, rating=body.rating, comment=comment, tags=tags)
        db.add(row)
    else:
        row.rating, row.comment, row.tags = body.rating, comment, tags
        row.updated_at = utcnow()
    db.flush()
    ext.update_message(db, ctx, message_id, feedback=body.rating)  # surfaces as MessageOut.feedback
    ext.audit(db, ctx, "chat.feedback", resource_type="message", resource_id=message_id,
              details={"rating": body.rating, "has_comment": comment is not None, "tags": len(tags)})
    return FeedbackOut(message_id=message_id, rating=body.rating, comment=comment, tags=tags,
                       created_at=row.created_at or utcnow())


# ---- export -----------------------------------------------------------------------------------------------------
def export_conversation(db: Session, ctx: AuthContext, conversation_id: uuid.UUID,
                        fmt: str) -> tuple[str, str, str]:
    """-> (body, media_type, filename). Markdown is copy-safe (see sanitize.safe_markdown)."""
    conv = ext.get_conversation(db, ctx, conversation_id)
    msgs = ext.list_messages(db, ctx, conversation_id)
    fb = {r.message_id: r for r in db.scalars(select(ChatFeedback).where(
        ChatFeedback.tenant_id == ctx.tenant_id, ChatFeedback.conversation_id == conversation_id,
        ChatFeedback.user_id == ctx.user_id))}
    now = utcnow()
    ext.audit(db, ctx, "conversation.export", resource_type="conversation", resource_id=conversation_id,
              details={"format": fmt, "messages": len(msgs)})
    base = slug(conv.title)
    if fmt == "json":
        rows = [{"id": str(m.id), "role": m.role, "content": m.content, "status": m.status,
                 "model_name": m.model_name, "provider_kind": m.provider_kind, "simulated": m.simulated,
                 "parent_id": str(m.parent_id) if m.parent_id else None,
                 "feedback": fb[m.id].rating if m.id in fb else None,
                 "created_at": m.created_at.isoformat() if m.created_at else None} for m in msgs]
        out = ExportMeta(conversation_id=conversation_id, format="json", exported_at=now, messages=rows)
        return out.model_dump_json(indent=2), "application/json", f"{base}.json"
    lines = [f"# {one_line(conv.title) or 'Conversation'}", "",
             f"_Exported from Aurora at {now.isoformat()}. Messages marked simulated come from the deterministic "
             "local fallback, not a language model._", ""]
    for m in msgs:
        if m.role not in ("user", "assistant"):
            continue
        who = "User" if m.role == "user" else "Assistant"
        tags = []
        if m.role == "assistant":
            if m.model_name:
                tags.append(one_line(m.model_name, 80))
            if m.simulated:
                tags.append("simulated")
            if m.status != "complete":
                tags.append(m.status)
            if m.parent_id:
                tags.append("regenerated")
            if m.id in fb:
                tags.append(f"feedback: {fb[m.id].rating}")
        lines += [f"## {who}" + (f" ({', '.join(tags)})" if tags else ""), "", safe_markdown(m.content), ""]
    return "\n".join(lines), "text/markdown; charset=utf-8", f"{base}.md"


__all__ = ["prepare_stream", "prepare_retry", "run_stream", "stop", "set_feedback", "export_conversation",
           "NotFound", "Conflict"]
