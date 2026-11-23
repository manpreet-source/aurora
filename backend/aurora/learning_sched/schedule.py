"""Pure next-run computation (UTC). Missed windows coalesce into ONE run: next_run_at is always computed from `now`."""

from __future__ import annotations

import calendar
from datetime import datetime, timedelta

from ..contracts.learning_sched import Cadence


def next_run_after(cadence: str, now: datetime, *, interval_minutes: int | None = None, hour_utc: int = 2,
                   weekday: int | None = None, day_of_month: int | None = None) -> datetime | None:
    """First scheduled instant strictly after `now`; None for manual cadence."""
    c = Cadence(cadence)
    if c == Cadence.manual:
        return None
    if c == Cadence.interval:
        if not interval_minutes:
            raise ValueError("interval cadence needs interval_minutes")
        return now + timedelta(minutes=interval_minutes)
    base = now.replace(hour=hour_utc, minute=0, second=0, microsecond=0)
    if c == Cadence.daily:
        return base if base > now else base + timedelta(days=1)
    if c == Cadence.weekly:
        wd = 0 if weekday is None else weekday
        cand = base + timedelta(days=(wd - base.weekday()) % 7)
        return cand if cand > now else cand + timedelta(days=7)
    dom = day_of_month or 1  # monthly; contract caps day_of_month at 28 so every month has it
    cand = base.replace(day=dom)
    if cand > now:
        return cand
    year, month = (now.year + 1, 1) if now.month == 12 else (now.year, now.month + 1)
    assert dom <= calendar.monthrange(year, month)[1]  # nosec B101 - internal invariant / type narrowing, not a security control
    return base.replace(year=year, month=month, day=dom)
