"""Conversation service: persistence, ownership, search, context-window assembly. All DB access lives here."""

from __future__ import annotations

import base64
import html
import json
import re
import uuid
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..audit import service as audit
from ..clock import utcnow
from ..contracts.common import AuthContext, Page
from ..contracts.conversations import (
    ConversationOut,
    ConversationUpdate,
    MessageOut,
    MessageRole,
    MessageStatus,
    SearchHit,
)
from ..contracts.gateway import ChatMessage
from ..errors import BadRequest, NotFound, ValidationFailed
from ..ids import new_id
from ..pagination import clamp_limit, paginate
from .models import Conversation, Message

DEFAULT_TITLE = "New conversation"
TITLE_MAX = 200
AUTO_TITLE_MAX = 60
SYSTEM_PROMPT_MAX = 8000
SNIPPET_MAX = 240
READ_ALL = "chat:read_all"
_ROLES = {r.value for r in MessageRole}
_STATUSES = {s.value for s in MessageStatus}
_UNSET: Any = object()


# ---- helpers ---------------------------------------------------------------------------------------------------
def _scoped(db: Session, ctx: AuthContext, stmt: Any, *, all_users: bool = False) -> Any:
    """Explicit tenant + (unless read_all) owner filter on a select over Conversation or Message."""
    model = stmt.column_descriptions[0]["entity"]
    stmt = stmt.where(model.tenant_id == ctx.tenant_id)
    if not (all_users and ctx.can(READ_ALL)):
        stmt = stmt.where(model.user_id == ctx.user_id)
    return stmt


def _like_escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def derive_title(content: str) -> str:
    """Whitespace-collapsed start of the text, <= 60 chars (ellipsis if cut)."""
    line = re.sub(r"\s+", " ", content).strip()
    if not line:
        return DEFAULT_TITLE
    return line if len(line) <= AUTO_TITLE_MAX else line[: AUTO_TITLE_MAX - 1].rstrip() + "\u2026"


def _clean_title(title: str) -> str:
    t = re.sub(r"\s+", " ", title).strip()
    if not t:
        raise ValidationFailed("Title must not be blank", details={"field": "title"})
    if len(t) > TITLE_MAX:
        raise ValidationFailed("Title too long", details={"field": "title", "max": TITLE_MAX})
    return t


def _check_prompt(prompt: str | None) -> str | None:
    if prompt is not None and len(prompt) > SYSTEM_PROMPT_MAX:
        raise ValidationFailed("system_prompt too long", details={"field": "system_prompt", "max": SYSTEM_PROMPT_MAX})
    return prompt or None


def _out(c: Conversation) -> ConversationOut:
    return ConversationOut.model_validate(c)


def _msg_out(m: Message) -> MessageOut:
    return MessageOut.model_validate(m)


# ---- conversations ---------------------------------------------------------------------------------------------
def create(db: Session, ctx: AuthContext, *, title: str | None = None, model_id: uuid.UUID | None = None,
           system_prompt: str | None = None) -> ConversationOut:
    explicit = title is not None and title.strip() != ""
    conv = Conversation(id=new_id(), tenant_id=ctx.tenant_id, user_id=ctx.user_id,
                        title=_clean_title(title) if (explicit and title is not None) else DEFAULT_TITLE, title_auto=not explicit,
                        model_id=model_id, system_prompt=_check_prompt(system_prompt))
    db.add(conv)
    db.flush()
    audit.record(db, ctx, "conversation.create", resource_type="conversation", resource_id=conv.id,
                 details={"title_len": len(conv.title), "has_system_prompt": conv.system_prompt is not None})
    return _out(conv)


def get_owned(db: Session, ctx: AuthContext, conv_id: uuid.UUID, *, write: bool = True) -> Conversation:
    """Own, non-deleted conversation. Not-found for foreign/cross-tenant/deleted (no existence leak).
    `write=False` additionally allows holders of chat:read_all to read others' conversations in the tenant."""
    stmt = _scoped(db, ctx, select(Conversation).where(Conversation.id == conv_id, Conversation.deleted_at.is_(None)),
                   all_users=not write)
    conv = db.execute(stmt).scalar_one_or_none()
    if conv is None:
        raise NotFound("Conversation not found")
    return conv


def list_conversations(db: Session, ctx: AuthContext, *, limit: int | None = None, cursor: str | None = None,
                       archived: bool | None = None, pinned: bool | None = None,
                       q: str | None = None) -> Page[ConversationOut]:
    stmt = _scoped(db, ctx, select(Conversation).where(Conversation.deleted_at.is_(None)))
    stmt = stmt.where(Conversation.archived == bool(archived))  # archived hidden unless archived=true requested
    if pinned is not None:
        stmt = stmt.where(Conversation.pinned == pinned)
    if q and q.strip():
        stmt = stmt.where(Conversation.title.ilike(f"%{_like_escape(q.strip())}%", escape="\\"))
    rows, nxt = paginate(db, stmt, Conversation, limit=limit, cursor=cursor)
    return Page[ConversationOut](items=[_out(r) for r in rows], next_cursor=nxt)


def update(db: Session, ctx: AuthContext, conv_id: uuid.UUID, body: ConversationUpdate) -> ConversationOut:
    conv = get_owned(db, ctx, conv_id)
    sent = body.model_fields_set
    changed: list[str] = []
    if "title" in sent and body.title is not None:
        conv.title, conv.title_auto = _clean_title(body.title), False
        changed.append("title")
    if "pinned" in sent and body.pinned is not None:
        conv.pinned = body.pinned
        changed.append("pinned")
    if "archived" in sent and body.archived is not None:
        conv.archived = body.archived
        changed.append("archived")
    if "model_id" in sent:
        conv.model_id = body.model_id
        changed.append("model_id")
    if "system_prompt" in sent:
        conv.system_prompt = _check_prompt(body.system_prompt)
        changed.append("system_prompt")
    if changed:
        conv.updated_at = utcnow()
        db.flush()
        audit.record(db, ctx, "conversation.update", resource_type="conversation", resource_id=conv.id,
                     details={"fields": changed})
    return _out(conv)


def delete(db: Session, ctx: AuthContext, conv_id: uuid.UUID) -> None:
    conv = get_owned(db, ctx, conv_id)
    conv.deleted_at = utcnow()
    db.flush()
    audit.record(db, ctx, "conversation.delete", resource_type="conversation", resource_id=conv.id,
                 details={"messages": conv.message_count, "soft": True})


# ---- messages --------------------------------------------------------------------------------------------------
def add_message(db: Session, ctx: AuthContext, conv_id: uuid.UUID, role: str, content: str, *,
                status: str = "complete", model_name: str | None = None, provider_kind: str | None = None,
                simulated: bool = False, prompt_tokens: int | None = None, completion_tokens: int | None = None,
                parent_id: uuid.UUID | None = None, attachments: list[uuid.UUID] | None = None,
                meta: dict[str, Any] | None = None) -> MessageOut:
    """Append a message (owner only). The first user message auto-derives the title unless renamed."""
    role = getattr(role, "value", role)
    status = getattr(status, "value", status)
    if role not in _ROLES:
        raise ValidationFailed("Invalid message role", details={"allowed": sorted(_ROLES)})
    if status not in _STATUSES:
        raise ValidationFailed("Invalid message status", details={"allowed": sorted(_STATUSES)})
    conv = get_owned(db, ctx, conv_id)
    now = utcnow()
    seq = (db.execute(select(func.max(Message.seq)).where(Message.conversation_id == conv.id)).scalar() or 0) + 1
    msg = Message(id=new_id(), tenant_id=ctx.tenant_id, user_id=conv.user_id, conversation_id=conv.id, seq=seq,
                  role=role, content=content, status=status, model_name=model_name, provider_kind=provider_kind,
                  simulated=simulated, prompt_tokens=prompt_tokens, completion_tokens=completion_tokens,
                  parent_id=parent_id, attachments=[str(a) for a in (attachments or [])], meta=dict(meta or {}),
                  created_at=now)
    db.add(msg)
    conv.message_count = seq
    conv.last_message_at = now
    conv.updated_at = now
    if role == "user" and conv.title_auto and conv.title == DEFAULT_TITLE and content.strip():
        conv.title = derive_title(content)
    db.flush()
    return _msg_out(msg)


def _get_message(db: Session, ctx: AuthContext, message_id: uuid.UUID, *, write: bool) -> Message:
    stmt = _scoped(db, ctx, select(Message).join(Conversation, Conversation.id == Message.conversation_id)
                   .where(Message.id == message_id, Conversation.deleted_at.is_(None)), all_users=not write)
    msg = db.execute(stmt).scalar_one_or_none()
    if msg is None:
        raise NotFound("Message not found")
    return msg


def get_message(db: Session, ctx: AuthContext, message_id: uuid.UUID, *, write: bool = False) -> MessageOut:
    return _msg_out(_get_message(db, ctx, message_id, write=write))


def update_message(db: Session, ctx: AuthContext, message_id: uuid.UUID, *, content: str | None = None,
                   status: str | None = None, model_name: str | None = None, provider_kind: str | None = None,
                   simulated: bool | None = None, prompt_tokens: int | None = None,
                   completion_tokens: int | None = None, meta: dict[str, Any] | None = None,
                   feedback: Any = _UNSET) -> MessageOut:
    """Update own message (incremental streaming persistence, final status/usage). `feedback=None` clears it."""
    msg = _get_message(db, ctx, message_id, write=True)
    if content is not None:
        msg.content = content
    if status is not None:
        status = getattr(status, "value", status)
        if status not in _STATUSES:
            raise ValidationFailed("Invalid message status", details={"allowed": sorted(_STATUSES)})
        msg.status = status
    for attr, val in (("model_name", model_name), ("provider_kind", provider_kind), ("simulated", simulated),
                      ("prompt_tokens", prompt_tokens), ("completion_tokens", completion_tokens)):
        if val is not None:
            setattr(msg, attr, val)
    if meta is not None:
        msg.meta = {**(msg.meta or {}), **meta}
    if feedback is not _UNSET:
        if feedback not in (None, "up", "down"):
            raise ValidationFailed("feedback must be 'up', 'down' or None")
        msg.feedback = feedback
    msg.updated_at = utcnow()
    db.flush()
    return _msg_out(msg)


def _enc_seq(seq: int) -> str:
    return base64.urlsafe_b64encode(json.dumps({"s": seq}).encode()).decode().rstrip("=")


def _dec_seq(cursor: str) -> int:
    try:
        return int(json.loads(base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4)))["s"])
    except Exception as exc:  # noqa: BLE001
        raise ValidationFailed("Invalid pagination cursor", details={"field": "cursor"}) from exc


def list_messages(db: Session, ctx: AuthContext, conv_id: uuid.UUID, *, limit: int | None = None,
                  cursor: str | None = None) -> Page[MessageOut]:
    """Oldest first; the cursor pages forward in time."""
    conv = get_owned(db, ctx, conv_id, write=False)
    n = clamp_limit(limit)
    stmt = select(Message).where(Message.conversation_id == conv.id, Message.tenant_id == ctx.tenant_id)
    if cursor:
        stmt = stmt.where(Message.seq > _dec_seq(cursor))
    rows = list(db.execute(stmt.order_by(Message.seq.asc()).limit(n + 1)).scalars())
    nxt = None
    if len(rows) > n:
        rows = rows[:n]
        nxt = _enc_seq(rows[-1].seq)
    return Page[MessageOut](items=[_msg_out(r) for r in rows], next_cursor=nxt)


# ---- context window --------------------------------------------------------------------------------------------
def estimate_tokens(text: str) -> int:
    """Rough estimate (~4 chars/token). Not a tokenizer; used only to bound prompt size."""
    return max(1, (len(text) + 3) // 4) if text else 0


def assemble_context(db: Session, ctx: AuthContext, conv_id: uuid.UUID, *, max_messages: int = 50,
                     max_tokens: int | None = None, before_message_id: uuid.UUID | None = None,
                     include_system_prompt: bool = True) -> list[ChatMessage]:
    """Build the model prompt history for a conversation (owner only).

    * conversation system prompt first (never trimmed); then the newest messages that fit, oldest first
    * only `complete`/`stopped` messages with content (streaming/error placeholders are skipped)
    * `before_message_id` excludes that message and everything after it (retry/regenerate)
    * `max_tokens` is an estimate budget (see estimate_tokens); the newest message is always kept
    Content is returned verbatim: callers must wrap any untrusted text themselves.
    """
    conv = get_owned(db, ctx, conv_id)
    stmt = select(Message).where(Message.conversation_id == conv.id, Message.tenant_id == ctx.tenant_id,
                                 Message.status.in_(["complete", "stopped"]), Message.content != "")
    if before_message_id is not None:
        cut = db.execute(select(Message.seq).where(Message.id == before_message_id,
                                                   Message.conversation_id == conv.id)).scalar_one_or_none()
        if cut is None:
            raise BadRequest("before_message_id is not in this conversation")
        stmt = stmt.where(Message.seq < cut)
    rows = list(db.execute(stmt.order_by(Message.seq.desc()).limit(max(1, max_messages))).scalars())
    out: list[ChatMessage] = []
    used = 0
    if include_system_prompt and conv.system_prompt:
        used = estimate_tokens(conv.system_prompt)
    kept: list[Message] = []
    for m in rows:  # newest -> oldest
        cost = estimate_tokens(m.content) + 4
        if max_tokens is not None and kept and used + cost > max_tokens:
            break
        kept.append(m)
        used += cost
    if include_system_prompt and conv.system_prompt:
        out.append(ChatMessage(role="system", content=conv.system_prompt))
    out.extend(ChatMessage(role=m.role, content=m.content) for m in reversed(kept))  # type: ignore[arg-type]
    return out


def history(db: Session, ctx: AuthContext, conv_id: uuid.UUID, limit: int = 50, **kw: Any) -> list[ChatMessage]:
    return assemble_context(db, ctx, conv_id, max_messages=limit, **kw)


# ---- search ----------------------------------------------------------------------------------------------------
def make_snippet(content: str, q: str) -> str:
    """<=240 chars; HTML-escaped; every match of q wrapped in <mark>."""
    text = re.sub(r"\s+", " ", content)
    pat = re.compile(re.escape(q.strip()), re.I)
    m = pat.search(text)
    width = 160
    while True:
        start = max(0, (m.start() if m else 0) - width // 3)
        window = text[start:start + width]
        parts, pos = [], 0
        for hit in pat.finditer(window):
            parts += [html.escape(window[pos:hit.start()]), "<mark>", html.escape(hit.group()), "</mark>"]
            pos = hit.end()
        parts.append(html.escape(window[pos:]))
        s = ("…" if start > 0 else "") + "".join(parts) + ("…" if start + width < len(text) else "")
        if len(s) <= SNIPPET_MAX or width <= 20:
            return s[:SNIPPET_MAX] if len(s) > SNIPPET_MAX else s
        width = int(width * 0.7)


def search(db: Session, ctx: AuthContext, q: str, *, limit: int | None = None,
           cursor: str | None = None) -> Page[SearchHit]:
    """Substring search over own, non-deleted conversations' messages (LIKE, input escaped; case-insensitive)."""
    q = q.strip()
    if not q:
        raise ValidationFailed("q is required", details={"field": "q"})
    stmt = _scoped(db, ctx, select(Message).join(Conversation, Conversation.id == Message.conversation_id)
                   .where(Conversation.deleted_at.is_(None), Message.role.in_(["user", "assistant"]),
                          Message.content.ilike(f"%{_like_escape(q)}%", escape="\\")))
    rows, nxt = paginate(db, stmt, Message, limit=limit, cursor=cursor)
    titles = {c.id: c.title for c in db.execute(
        select(Conversation).where(Conversation.id.in_({r.conversation_id for r in rows}))).scalars()} if rows else {}
    items = [SearchHit(conversation_id=r.conversation_id, conversation_title=titles.get(r.conversation_id, ""),
                       message_id=r.id, role=MessageRole(r.role), snippet=make_snippet(r.content, q),
                       created_at=r.created_at) for r in rows]
    return Page[SearchHit](items=items, next_cursor=nxt)


# ---- overview --------------------------------------------------------------------------------------------------
def overview(db: Session, ctx: AuthContext) -> dict[str, Any]:
    stmt = select(func.count(), func.max(Conversation.last_message_at)).where(
        Conversation.tenant_id == ctx.tenant_id, Conversation.deleted_at.is_(None))
    if not ctx.can(READ_ALL):
        stmt = stmt.where(Conversation.user_id == ctx.user_id)
    total, last = db.execute(stmt).one()
    return {"total": int(total), "last_activity_at": last}
