"""Pure schedule math (UTC)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from aurora.learning_sched.schedule import next_run_after

N = datetime(2026, 3, 11, 10, 30, tzinfo=UTC)  # a Wednesday


def test_manual_is_none() -> None:
    assert next_run_after("manual", N) is None


def test_interval() -> None:
    assert next_run_after("interval", N, interval_minutes=15) == N + timedelta(minutes=15)
    with pytest.raises(ValueError):
        next_run_after("interval", N)


def test_daily_before_and_after_hour() -> None:
    assert next_run_after("daily", N, hour_utc=12) == datetime(2026, 3, 11, 12, tzinfo=UTC)
    assert next_run_after("daily", N, hour_utc=2) == datetime(2026, 3, 12, 2, tzinfo=UTC)
    assert next_run_after("daily", N.replace(hour=2, minute=0), hour_utc=2) == datetime(2026, 3, 12, 2, tzinfo=UTC)


def test_weekly() -> None:
    assert next_run_after("weekly", N, hour_utc=3, weekday=0) == datetime(2026, 3, 16, 3, tzinfo=UTC)  # Monday
    assert next_run_after("weekly", N, hour_utc=12, weekday=2) == datetime(2026, 3, 11, 12, tzinfo=UTC)
    assert next_run_after("weekly", N, hour_utc=3, weekday=2) == datetime(2026, 3, 18, 3, tzinfo=UTC)


def test_monthly_rolls_over_year() -> None:
    assert next_run_after("monthly", N, hour_utc=2, day_of_month=15) == datetime(2026, 3, 15, 2, tzinfo=UTC)
    assert next_run_after("monthly", N, hour_utc=2, day_of_month=1) == datetime(2026, 4, 1, 2, tzinfo=UTC)
    dec = datetime(2026, 12, 20, tzinfo=UTC)
    assert next_run_after("monthly", dec, hour_utc=2, day_of_month=5) == datetime(2027, 1, 5, 2, tzinfo=UTC)
