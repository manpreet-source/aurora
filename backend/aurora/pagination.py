"""Keyset (cursor) pagination ordered by (created_at DESC, id DESC). Cursor is opaque base64 JSON."""

from __future__ import annotations

import base64
import json
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from .clock import ensure_utc
from .errors import ValidationFailed

DEFAULT_LIMIT, MAX_LIMIT = 50, 200


def encode_cursor(created_at: datetime, id_: uuid.UUID) -> str:
    raw = json.dumps({"t": ensure_utc(created_at).isoformat(), "i": str(id_)}, separators=(",", ":"))
    return base64.urlsafe_b64encode(raw.encode()).decode().rstrip("=")


def decode_cursor(cursor: str) -> tuple[datetime, uuid.UUID]:
    try:
        raw = base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4))
        d = json.loads(raw)
        return ensure_utc(datetime.fromisoformat(d["t"])), uuid.UUID(d["i"])
    except Exception as exc:  # noqa: BLE001
        raise ValidationFailed("Invalid pagination cursor", details={"field": "cursor"}) from exc


def clamp_limit(limit: int | None) -> int:
    return max(1, min(limit or DEFAULT_LIMIT, MAX_LIMIT))


def paginate(db: Session, stmt: Any, model: Any, *, limit: int | None, cursor: str | None) -> tuple[list[Any], str | None]:
    """Return (rows, next_cursor). `stmt` = select(model).where(...) WITHOUT order_by/limit.
    model needs created_at + id columns."""
    n = clamp_limit(limit)
    if cursor:
        t, i = decode_cursor(cursor)
        stmt = stmt.where(or_(model.created_at < t, and_(model.created_at == t, model.id < i)))
    rows = list(db.execute(stmt.order_by(model.created_at.desc(), model.id.desc()).limit(n + 1)).scalars())
    nxt = None
    if len(rows) > n:
        rows = rows[:n]
        nxt = encode_cursor(rows[-1].created_at, rows[-1].id)
    return rows, nxt


def count(db: Session, stmt: Any, model: Any) -> int:
    from sqlalchemy import func
    return db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
