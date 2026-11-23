"""observability contract."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from .common import Schema


class LiveOut(Schema):
    status: Literal["ok"] = "ok"


class HealthCheck(Schema):
    name: str
    status: Literal["ok", "degraded", "down", "unconfigured"]
    detail: str = ""
    latency_ms: float | None = None


class ReadyOut(Schema):
    status: Literal["ok", "degraded", "down"]
    checks: list[HealthCheck]
    version: str
    uptime_seconds: float
    checked_at: datetime


class ModuleHealthOut(Schema):
    name: str
    status: Literal["loaded", "skipped", "error"]
    detail: str = ""
