"""Single time source. Always use utcnow(); never datetime.now() / utcnow() directly."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime, timedelta

_override: Callable[[], datetime] | None = None


def utcnow() -> datetime:
    """Timezone-aware UTC now (testable via set_clock)."""
    return _override() if _override else datetime.now(UTC)


def set_clock(fn: Callable[[], datetime] | None) -> None:
    """Install (or clear with None) a fake clock. Test use only."""
    global _override
    _override = fn


def ensure_utc(dt: datetime) -> datetime:
    """Coerce naive datetimes (e.g. from SQLite) to aware UTC."""
    return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)


def in_seconds(seconds: float) -> datetime:
    return utcnow() + timedelta(seconds=seconds)
