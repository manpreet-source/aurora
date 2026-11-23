"""Idempotency-Key support for POST create endpoints (marked `idem` in the route table).

Usage in a router:
    guard = IdempotencyGuard(db, ctx, request, body_model.model_dump_json())
    if guard.replay is not None: return guard.replay            # same key + same body => stored response
    ... create ...
    return guard.store(201, out.model_dump(mode="json"))        # persists + returns JSONResponse
Same key with a different body => 409 idempotency_key_reuse. No header => guard is a no-op.
"""

from __future__ import annotations

import hashlib
import uuid
from datetime import datetime
from typing import Any, cast

from fastapi import Request
from fastapi.responses import JSONResponse
from sqlalchemy import UniqueConstraint, delete, select
from sqlalchemy.engine import CursorResult
from sqlalchemy.orm import Mapped, Session, mapped_column

from .clock import utcnow
from .contracts.common import AuthContext
from .db import Base, IdMixin, TenantMixin, TimestampMixin
from .errors import IdempotencyConflict

HEADER = "Idempotency-Key"


class IdempotencyRecord(Base, IdMixin, TenantMixin, TimestampMixin):
    __tablename__ = "idempotency_records"
    __table_args__ = (UniqueConstraint("tenant_id", "user_id", "key", "method", "path"),)

    user_id: Mapped[uuid.UUID]
    key: Mapped[str] = mapped_column(index=True)
    method: Mapped[str]
    path: Mapped[str]
    request_hash: Mapped[str]
    status_code: Mapped[int]
    response: Mapped[dict[str, Any]]
    expires_at: Mapped[datetime]


def prune_expired(db: Session) -> int:
    """Delete idempotency records past their expiry (stored response bodies must not outlive the window)."""
    res = cast("CursorResult[Any]", db.execute(delete(IdempotencyRecord).where(IdempotencyRecord.expires_at < utcnow())))
    return res.rowcount or 0


class IdempotencyGuard:
    def __init__(self, db: Session, ctx: AuthContext, request: Request, body: str | bytes = b"") -> None:
        self.db, self.ctx, self.request = db, ctx, request
        self.key = request.headers.get(HEADER)
        raw = body.encode() if isinstance(body, str) else body
        self.hash = hashlib.sha256(raw).hexdigest()
        self.replay: JSONResponse | None = None
        self._rec: IdempotencyRecord | None = None
        if not self.key:
            return
        self._rec = db.execute(select(IdempotencyRecord).where(
            IdempotencyRecord.tenant_id == ctx.tenant_id, IdempotencyRecord.user_id == ctx.user_id,
            IdempotencyRecord.key == self.key, IdempotencyRecord.method == request.method,
            IdempotencyRecord.path == request.url.path)).scalar_one_or_none()
        if self._rec is not None:
            if self._rec.expires_at < utcnow():
                db.delete(self._rec)
                db.flush()
                self._rec = None
            elif self._rec.request_hash != self.hash:
                raise IdempotencyConflict("Idempotency-Key was already used with a different request body")
            else:
                self.replay = JSONResponse(self._rec.response, status_code=self._rec.status_code,
                                           headers={"Idempotent-Replayed": "true"})

    def store(self, status_code: int, payload: dict[str, Any]) -> JSONResponse:
        if self.key:
            from datetime import timedelta
            self.db.add(IdempotencyRecord(
                tenant_id=self.ctx.tenant_id, user_id=self.ctx.user_id, key=self.key,
                method=self.request.method, path=self.request.url.path, request_hash=self.hash,
                status_code=status_code, response=payload, expires_at=utcnow() + timedelta(hours=24)))
            self.db.flush()
        return JSONResponse(payload, status_code=status_code)
