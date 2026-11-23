"""complete() / stream(): the entry points other modules use for inference.

Both enforce, in order: STOP, budget pre-check, routing, per-candidate policy gate (external hosts) and circuit
breaker, retries on transient failures, fallback chain, usage record, budget record. Failures are recorded and
re-raised as AppError; nothing is swallowed.
"""

from __future__ import annotations

import logging
import time
import uuid
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy.orm import Session, sessionmaker

from aurora.clock import utcnow
from aurora.contracts.common import AuthContext
from aurora.contracts.gateway import (
    LOCAL_FALLBACK_LABEL,
    ChatMessage,
    CompletionChunk,
    CompletionRequest,
    CompletionResult,
    ResolveIn,
    RouteDecision,
    Usage,
)
from aurora.db import session_scope
from aurora.errors import (
    ApprovalRequired,
    BudgetExceeded,
    PolicyDenied,
    SystemStopped,
    Unavailable,
    UpstreamError,
)

from . import circuit, integrations
from .models import UsageRow
from .service import Candidate, Plan, plan

log = logging.getLogger("aurora.gateway_routing")

MAX_ATTEMPTS = 2  # per candidate (1 retry) for transient failures
BACKOFF_SECONDS = 0.25
EXTERNAL_ACTION = "network.external.model_inference"
_PASS_THROUGH = (SystemStopped, BudgetExceeded)


def _sleep(seconds: float) -> None:
    time.sleep(seconds)


def estimate_tokens(text: str) -> int:
    return max(1, len(text) // 4) if text else 0


def _retryable(exc: Exception) -> bool:
    if isinstance(exc, _PASS_THROUGH):
        return False
    flag = getattr(exc, "retryable", None)
    if isinstance(flag, bool):
        return flag
    return True  # unknown error shape: transient until proven otherwise


def _err(exc: Exception) -> str:
    msg = getattr(exc, "message", None) or str(exc)
    return f"{type(exc).__name__}: {msg}"[:200]


def _build_request(cand: Candidate, messages: list[ChatMessage], temperature: float | None,
                   max_tokens: int | None) -> CompletionRequest:
    extra: dict[str, Any] = {}
    if temperature is not None:
        extra["temperature"] = temperature
    if max_tokens is not None:
        extra["max_tokens"] = max_tokens
    return CompletionRequest(model=cand.model_name, messages=messages, **extra)


def _gate(db: Session, ctx: AuthContext, cand: Candidate, explicit: bool) -> str | None:
    """None = admitted. Otherwise the reason this candidate is skipped (raises instead when explicitly requested)."""
    if cand.external:
        try:
            integrations.require_allowed(db, ctx, EXTERNAL_ACTION, resource=cand.provider_name)
        except (PolicyDenied, ApprovalRequired) as exc:
            if explicit:
                raise
            return f"policy: {exc.code}"
    if not circuit.acquire(db, ctx.tenant_id, cand.provider_id):
        if explicit:
            raise Unavailable("Circuit breaker is open for this provider", details={"provider": cand.provider_name})
        return "circuit open"
    return None


def _record(db: Session, ctx: AuthContext, cand: Candidate, *, ok: bool, error: str | None, usage: Usage | None,
            prompt_chars: int, completion_chars: int, latency_ms: float, task_type: str,
            task_id: uuid.UUID | None, conversation_id: uuid.UUID | None) -> Usage:
    """Write the usage row (+ budget accounting). Tokens are estimated, and flagged as such, if upstream gave none."""
    u = usage or Usage()
    estimated = False
    prompt, completion = u.prompt_tokens, u.completion_tokens
    if ok and prompt + completion == 0:
        prompt, completion, estimated = estimate_tokens("x" * prompt_chars), estimate_tokens("x" * completion_chars), True
    cost = u.cost_usd
    if cost <= 0 and not cand.simulated:
        cost = (prompt * cand.input_cost_per_1k + completion * cand.output_cost_per_1k) / 1000
    latency = u.latency_ms if u.latency_ms > 0 else latency_ms
    db.add(UsageRow(
        tenant_id=ctx.tenant_id, created_at=utcnow(), user_id=ctx.user_id, model_id=cand.model_id,
        model_name=cand.model_name, provider_id=cand.provider_id, provider_name=cand.provider_name,
        task_type=task_type, prompt_tokens=prompt, completion_tokens=completion, tokens_estimated=estimated,
        cost_usd=cost, latency_ms=latency, ok=ok, error=error, simulated=cand.simulated, task_id=task_id,
        conversation_id=conversation_id))
    db.flush()
    if ok and prompt + completion > 0:
        integrations.budget_record(db, ctx, tokens=prompt + completion, cost_usd=cost, seconds=latency / 1000,
                                   task_id=task_id, conversation_id=conversation_id)
    return Usage(prompt_tokens=prompt, completion_tokens=completion, total_tokens=prompt + completion,
                 cost_usd=cost, latency_ms=latency)


def _pre(db: Session, ctx: AuthContext, messages: list[ChatMessage], model_id: uuid.UUID | str | None,
         task_type: str, task_id: uuid.UUID | None, conversation_id: uuid.UUID | None,
         max_tokens: int | None) -> Plan:
    integrations.assert_not_stopped(db, ctx)
    p = plan(db, ctx, ResolveIn(task_type=task_type, requested_model_id=uuid.UUID(str(model_id)) if model_id
                                else None))
    est = estimate_tokens(" ".join(m.content for m in messages)) + (max_tokens or 1024)
    integrations.budget_check(db, ctx, tokens=est, task_id=task_id, conversation_id=conversation_id)
    return p


def complete(db: Session, ctx: AuthContext, messages: list[ChatMessage], *, model_id: uuid.UUID | str | None = None,
             task_type: str = "chat", conversation_id: uuid.UUID | None = None, task_id: uuid.UUID | None = None,
             temperature: float | None = None, max_tokens: int | None = None) -> tuple[CompletionResult, RouteDecision]:
    p = _pre(db, ctx, messages, model_id, task_type, task_id, conversation_id, max_tokens)
    prompt_chars = sum(len(m.content) for m in messages)
    attempts: list[dict[str, str]] = []
    for idx, cand in enumerate(p.candidates):
        skip = _gate(db, ctx, cand, p.explicit)
        if skip:
            attempts.append({"model": cand.model_name, "error": skip})
            continue
        req = _build_request(cand, messages, temperature, max_tokens)
        for attempt in range(MAX_ATTEMPTS):
            t0 = time.perf_counter()
            try:
                result = integrations.providers().get_adapter(db, cand.provider_id, ctx.tenant_id).complete(req)
            except _PASS_THROUGH:
                circuit.release_probe(ctx.tenant_id, cand.provider_id)
                raise
            except Exception as exc:  # noqa: BLE001 - any adapter failure counts against the provider
                lat = (time.perf_counter() - t0) * 1000
                circuit.record_failure(db, ctx.tenant_id, cand.provider_id, _err(exc))
                last = attempt == MAX_ATTEMPTS - 1 or not _retryable(exc) or circuit.is_open(
                    db, ctx.tenant_id, cand.provider_id)
                if not last:
                    _sleep(BACKOFF_SECONDS * (2 ** attempt))
                    continue
                attempts.append({"model": cand.model_name, "error": _err(exc)})
                _record(db, ctx, cand, ok=False, error=type(exc).__name__, usage=None, prompt_chars=prompt_chars,
                        completion_chars=0, latency_ms=lat, task_type=task_type, task_id=task_id,
                        conversation_id=conversation_id)
                break
            lat = (time.perf_counter() - t0) * 1000
            circuit.record_success(db, ctx.tenant_id, cand.provider_id)
            used = _record(db, ctx, cand, ok=True, error=None, usage=result.usage, prompt_chars=prompt_chars,
                           completion_chars=len(result.text), latency_ms=lat, task_type=task_type, task_id=task_id,
                           conversation_id=conversation_id)
            result = result.model_copy(update={"usage": used, "simulated": cand.simulated or result.simulated,
                                               "label": result.label or (LOCAL_FALLBACK_LABEL if cand.simulated
                                                                         else None)})
            reason = p.reason if idx == 0 else f"fallback after failure of {idx} candidate(s); {p.reason}"
            db.commit()
            return result, p.decision(idx, reason)
    db.commit()  # persist failure usage rows + circuit state even though we raise
    raise UpstreamError("All candidate models failed or were unavailable", details={"attempts": attempts})


@dataclass
class RoutedStream:
    """Iterable of CompletionChunk. `.decision` is the current route (it changes if a pre-first-chunk fallback
    happens). `.result` is set once the stream ends, errors or is closed. close() aborts the upstream call."""

    decision: RouteDecision
    result: CompletionResult | None = None
    _gen: Iterator[CompletionChunk] | None = field(default=None, repr=False)

    def __iter__(self) -> Iterator[CompletionChunk]:
        return self._gen if self._gen is not None else iter(())

    def close(self) -> None:
        if self._gen is not None:
            self._gen.close()  # type: ignore[attr-defined]


def stream(db: Session, ctx: AuthContext, messages: list[ChatMessage], *, model_id: uuid.UUID | str | None = None,
           task_type: str = "chat", conversation_id: uuid.UUID | None = None, task_id: uuid.UUID | None = None,
           temperature: float | None = None, max_tokens: int | None = None) -> RoutedStream:
    p = _pre(db, ctx, messages, model_id, task_type, task_id, conversation_id, max_tokens)
    factory = sessionmaker(bind=db.get_bind(), expire_on_commit=False, autoflush=False)
    rs = RoutedStream(decision=p.decision())
    rs._gen = _run_stream(rs, factory, ctx, p, messages, task_type, task_id, conversation_id, temperature,
                          max_tokens)
    return rs


def _run_stream(rs: RoutedStream, factory: sessionmaker[Session], ctx: AuthContext, p: Plan,
                messages: list[ChatMessage], task_type: str, task_id: uuid.UUID | None,
                conversation_id: uuid.UUID | None, temperature: float | None,
                max_tokens: int | None) -> Iterator[CompletionChunk]:
    prompt_chars = sum(len(m.content) for m in messages)
    attempts: list[dict[str, str]] = []
    tid = ctx.tenant_id
    for idx, cand in enumerate(p.candidates):
        with session_scope(factory, tenant_id=tid) as s:
            skip = _gate(s, ctx, cand, p.explicit)
            adapter = None
            if skip is None:
                try:
                    adapter = integrations.providers().get_adapter(s, cand.provider_id, tid)
                except Exception as exc:  # noqa: BLE001 - recorded, releases the half-open probe, candidate skipped
                    circuit.record_failure(s, tid, cand.provider_id, _err(exc))
                    skip = _err(exc)
                    if p.explicit:
                        raise
        if adapter is None:
            attempts.append({"model": cand.model_name, "error": skip or "unavailable"})
            continue
        rs.decision = p.decision(idx, p.reason if idx == 0 else f"fallback after {idx} failed candidate(s); "
                                 + p.reason)
        req = _build_request(cand, messages, temperature, max_tokens)
        text: list[str] = []
        last_usage: Usage | None = None
        finish: str | None = None
        t0 = time.perf_counter()
        upstream: Iterator[CompletionChunk] | None = None
        outcome, err_name = "completed", None
        try:
            upstream = iter(adapter.stream(req))
            for chunk in upstream:
                if chunk.delta:
                    text.append(chunk.delta)
                if chunk.usage:
                    last_usage = chunk.usage
                if chunk.finish_reason:
                    finish = chunk.finish_reason
                yield chunk
        except GeneratorExit:
            outcome = "cancelled"
            raise
        except Exception as exc:  # noqa: BLE001 - recorded below, then re-raised or fallen back
            outcome, err_name = "error", type(exc).__name__
            failure = exc
        finally:
            closer = getattr(upstream, "close", None)
            if callable(closer):
                closer()
            lat = (time.perf_counter() - t0) * 1000
            ok = outcome != "error"
            joined = "".join(text)
            with session_scope(factory, tenant_id=tid) as s:
                if outcome == "error":
                    circuit.record_failure(s, tid, cand.provider_id, _err(failure))
                elif outcome == "completed":
                    circuit.record_success(s, tid, cand.provider_id)
                else:
                    circuit.release_probe(tid, cand.provider_id)
                used = _record(s, ctx, cand, ok=ok, error=err_name or ("cancelled" if outcome == "cancelled"
                                                                      else None),
                               usage=last_usage, prompt_chars=prompt_chars, completion_chars=len(joined),
                               latency_ms=lat, task_type=task_type, task_id=task_id,
                               conversation_id=conversation_id)
            rs.result = CompletionResult(
                text=joined, finish_reason="cancelled" if outcome == "cancelled" else (
                    "error" if outcome == "error" else (finish or "stop")),
                usage=used, model=cand.model_name, provider_kind=cand.provider_kind, simulated=cand.simulated,
                label=LOCAL_FALLBACK_LABEL if cand.simulated else None)
        if outcome == "completed":
            return
        if text:  # failed after output was delivered: no silent substitution mid-answer
            raise failure
        attempts.append({"model": cand.model_name, "error": _err(failure)})
        if p.explicit:
            raise failure
    raise UpstreamError("All candidate models failed or were unavailable", details={"attempts": attempts})
