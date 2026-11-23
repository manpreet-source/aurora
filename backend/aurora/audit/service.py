"""Audit service: record (hash-chained append), verify_chain, query."""

from __future__ import annotations

import hashlib
import json
import re
import threading
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import event, func, select
from sqlalchemy.orm import Session
from sqlalchemy.orm.session import SessionTransaction

from ..clock import ensure_utc, utcnow
from ..contracts.audit import GENESIS_HASH, AuditEventOut, AuditVerifyOut
from ..contracts.common import AuthContext
from ..errors import BadRequest, ValidationFailed
from ..ids import new_id
from ..pagination import clamp_limit
from .models import AuditEvent

OUTCOMES = frozenset({"success", "failure", "denied"})
_SECRET_KEY = re.compile(r"(pass(word|wd)?|secret|token|api[_-]?key|authorization|cookie|credential|private[_-]?key)", re.I)
_MAX_STR = 2000
# Plain Lock (not RLock): a request session's transaction can end on a different worker thread than the one that
# acquired it (sync FastAPI dependencies hop threads); RLock.release from a non-owner thread raises and leaks the lock.
_LOCKS: dict[uuid.UUID, threading.Lock] = {}
_LOCKS_GUARD = threading.Lock()


def canonical_json(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), default=str)


def compute_hash(prev_hash: str, e: AuditEvent | AuditEventOut, tenant_id: uuid.UUID) -> str:
    payload = {
        "seq": e.seq, "tenant_id": str(tenant_id), "ts": ensure_utc(e.ts).isoformat(),
        "actor_id": str(e.actor_id) if e.actor_id else None, "action": e.action,
        "resource_type": e.resource_type, "resource_id": e.resource_id, "outcome": e.outcome,
        "details": e.details, "request_id": e.request_id,
    }
    return hashlib.sha256(f"{prev_hash}|{canonical_json(payload)}".encode()).hexdigest()


def sanitize_details(value: Any, _depth: int = 0) -> Any:
    """JSON-normalise, redact secret-looking keys, truncate long strings (never audit bodies/secrets)."""
    if _depth > 8:
        return "[truncated]"
    if isinstance(value, dict):
        return {str(k): ("[redacted]" if _SECRET_KEY.search(str(k)) else sanitize_details(v, _depth + 1))
                for k, v in value.items()}
    if isinstance(value, (list, tuple, set, frozenset)):
        return [sanitize_details(v, _depth + 1) for v in value]
    if isinstance(value, str):
        return value if len(value) <= _MAX_STR else value[:_MAX_STR] + "...[truncated]"
    if value is None or isinstance(value, (bool, int, float)):
        return value
    return str(value)


def _release(session: Session, _tx: SessionTransaction | None = None) -> None:
    held: dict[uuid.UUID, threading.Lock] = session.info.pop("_audit_locks", {})
    for lock in held.values():
        lock.release()


def _acquire(db: Session, tenant_id: uuid.UUID) -> None:
    """Per-tenant lock held until the caller's transaction ends, so seq has no gaps/forks in-process.
    (The unique (tenant_id, seq) constraint is the cross-process backstop.)"""
    held: dict[uuid.UUID, threading.Lock] = db.info.setdefault("_audit_locks", {})
    if tenant_id in held:
        return
    with _LOCKS_GUARD:
        lock = _LOCKS.setdefault(tenant_id, threading.Lock())
    lock.acquire()
    held[tenant_id] = lock


@event.listens_for(Session, "after_transaction_end")
def _on_tx_end(session: Session, tx: SessionTransaction) -> None:
    if tx.parent is None:
        _release(session, tx)


def _head(db: Session, tenant_id: uuid.UUID) -> tuple[int, str]:
    db.flush()
    row = db.execute(select(AuditEvent.seq, AuditEvent.hash).where(AuditEvent.tenant_id == tenant_id)
                     .order_by(AuditEvent.seq.desc()).limit(1)).first()
    return (row[0], row[1]) if row else (0, GENESIS_HASH)


def record(db: Session, ctx: AuthContext | None, action: str, *, resource_type: str | None = None,
           resource_id: str | uuid.UUID | None = None, outcome: str = "success",
           details: dict[str, Any] | None = None, tenant_id: uuid.UUID | None = None,
           actor_id: uuid.UUID | None = None, request_id: str | None = None) -> AuditEventOut:
    """Append one event to the tenant chain inside the caller's transaction (caller commits)."""
    tid = tenant_id or (ctx.tenant_id if ctx else None)
    if tid is None:
        raise BadRequest("audit.record requires a tenant (ctx or tenant_id)")
    if ctx is not None and tenant_id is not None and tenant_id != ctx.tenant_id:
        raise BadRequest("tenant_id does not match ctx tenant")
    if not action or len(action) > 128:
        raise ValidationFailed("audit action must be 1..128 chars")
    if outcome not in OUTCOMES:
        raise ValidationFailed("invalid audit outcome", details={"allowed": sorted(OUTCOMES)})
    _acquire(db, tid)
    seq, prev = _head(db, tid)
    ev = AuditEvent(
        id=new_id(), tenant_id=tid, seq=seq + 1, ts=utcnow(),
        actor_id=actor_id or (ctx.user_id if ctx else None), action=action, resource_type=resource_type,
        resource_id=str(resource_id) if resource_id is not None else None, outcome=outcome,
        details=sanitize_details(details or {}), request_id=request_id or (ctx.request_id if ctx else None),
        prev_hash=prev, hash="",
    )
    ev.hash = compute_hash(prev, ev, tid)
    db.add(ev)
    db.flush()
    return AuditEventOut.model_validate(ev)


def verify_chain(db: Session, tenant_id: uuid.UUID, *, batch: int = 500) -> AuditVerifyOut:
    """Recompute the whole tenant chain; reports the first broken seq (gap, link or hash mismatch)."""
    db.flush()
    expected_seq, prev, checked = 1, GENESIS_HASH, 0
    while True:
        rows = list(db.execute(select(AuditEvent).where(AuditEvent.tenant_id == tenant_id,
                                                        AuditEvent.seq >= expected_seq)
                               .order_by(AuditEvent.seq).limit(batch)).scalars())
        if not rows:
            break
        for r in rows:
            checked += 1
            if r.seq != expected_seq or r.prev_hash != prev or r.hash != compute_hash(prev, r, tenant_id):
                return AuditVerifyOut(valid=False, checked=checked, first_broken_seq=expected_seq, head_hash=prev)
            prev, expected_seq = r.hash, expected_seq + 1
    return AuditVerifyOut(valid=True, checked=checked, first_broken_seq=None, head_hash=prev)


def _encode_cursor(seq: int) -> str:
    return f"s{seq}"


def _decode_cursor(cursor: str) -> int:
    if not re.fullmatch(r"s\d{1,15}", cursor):
        raise ValidationFailed("Invalid pagination cursor", details={"field": "cursor"})
    return int(cursor[1:])


def query_events(db: Session, tenant_id: uuid.UUID, *, limit: int | None = None, cursor: str | None = None,
                 actor_id: uuid.UUID | None = None, action: str | None = None,
                 resource_type: str | None = None, resource_id: str | None = None,
                 outcome: str | None = None, since: datetime | None = None,
                 until: datetime | None = None) -> tuple[list[AuditEvent], str | None]:
    """Newest first (seq DESC). `action` matches exactly, or as prefix when it ends with '.' or '*'."""
    n = clamp_limit(limit)
    stmt = select(AuditEvent).where(AuditEvent.tenant_id == tenant_id)
    if actor_id:
        stmt = stmt.where(AuditEvent.actor_id == actor_id)
    if action:
        if action.endswith("*") or action.endswith("."):
            stmt = stmt.where(AuditEvent.action.startswith(action.rstrip("*")))
        else:
            stmt = stmt.where(AuditEvent.action == action)
    if resource_type:
        stmt = stmt.where(AuditEvent.resource_type == resource_type)
    if resource_id:
        stmt = stmt.where(AuditEvent.resource_id == resource_id)
    if outcome:
        stmt = stmt.where(AuditEvent.outcome == outcome)
    if since:
        stmt = stmt.where(AuditEvent.ts >= ensure_utc(since))
    if until:
        stmt = stmt.where(AuditEvent.ts <= ensure_utc(until))
    if cursor:
        stmt = stmt.where(AuditEvent.seq < _decode_cursor(cursor))
    rows = list(db.execute(stmt.order_by(AuditEvent.seq.desc()).limit(n + 1)).scalars())
    nxt = None
    if len(rows) > n:
        rows = rows[:n]
        nxt = _encode_cursor(rows[-1].seq)
    return rows, nxt


def stats(db: Session, tenant_id: uuid.UUID) -> tuple[int, datetime | None]:
    total, last = db.execute(select(func.count(AuditEvent.id), func.max(AuditEvent.ts))
                             .where(AuditEvent.tenant_id == tenant_id)).one()
    return int(total), (ensure_utc(last) if last else None)
