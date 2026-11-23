"""Readiness checks. Details never include exception text (no internals leaked on a public endpoint)."""

from __future__ import annotations

import os
import time
from datetime import datetime
from typing import Literal

from fastapi import FastAPI
from sqlalchemy import text

from .. import __version__
from ..clock import utcnow
from ..contracts.observability import HealthCheck, ModuleHealthOut, ReadyOut


def check_database(app: FastAPI) -> HealthCheck:
    t0 = time.perf_counter()
    try:
        with app.state.engine.connect() as conn:
            conn.execute(text("SELECT 1"))
    except Exception as exc:  # noqa: BLE001 - reported as a failed check
        return HealthCheck(name="database", status="down", detail=f"query failed ({type(exc).__name__})")
    return HealthCheck(name="database", status="ok", latency_ms=round((time.perf_counter() - t0) * 1000, 2))


def check_modules(app: FastAPI) -> HealthCheck:
    mods = getattr(app.state, "module_status", None)
    if mods is None:
        return HealthCheck(name="modules", status="unconfigured", detail="module status unavailable")
    bad = [m.name for m in mods if m.status == "error"]
    skipped = [m.name for m in mods if m.status == "skipped"]
    if bad:
        return HealthCheck(name="modules", status="degraded", detail=f"failed to load: {', '.join(bad)}")
    return HealthCheck(name="modules", status="ok",
                       detail=f"skipped (not implemented): {', '.join(skipped)}" if skipped else "")


def check_data_dir(app: FastAPI) -> HealthCheck:
    d = app.state.settings.data_dir
    if d.is_dir() and os.access(d, os.W_OK):
        return HealthCheck(name="data_dir", status="ok")
    return HealthCheck(name="data_dir", status="down", detail="data directory missing or not writable")


def readiness(app: FastAPI) -> ReadyOut:
    checks = [check_database(app), check_modules(app), check_data_dir(app)]
    overall: Literal["ok", "degraded", "down"]
    if any(c.status == "down" for c in checks):
        overall = "down"
    elif any(c.status == "degraded" for c in checks):
        overall = "degraded"
    else:
        overall = "ok"
    now: datetime = utcnow()
    started = getattr(app.state, "started_monotonic", time.monotonic())
    return ReadyOut(status=overall, checks=checks, version=__version__, checked_at=now,
                    uptime_seconds=round(time.monotonic() - started, 3))


def module_health(app: FastAPI) -> list[ModuleHealthOut]:
    return [ModuleHealthOut(name=m.name, status=m.status, detail=m.detail)  # type: ignore[arg-type]
            for m in getattr(app.state, "module_status", [])]
