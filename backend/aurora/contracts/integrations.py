"""integrations contract: honest status for every external dependency."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum

from .common import Schema


class IntegrationStatus(StrEnum):
    connected = "connected"
    degraded = "degraded"
    error = "error"
    not_configured = "not_configured"
    unavailable = "unavailable"  # known to be absent on this machine (e.g. docker)
    planned = "planned"


class IntegrationOut(Schema):
    key: str  # database | llm_providers | ollama | vllm | redis | postgres | docker | object_storage | gpu
    name: str
    category: str  # storage | models | compute | infra
    status: IntegrationStatus
    detail: str
    capabilities: list[str]
    last_checked_at: datetime | None
    testable: bool


class IntegrationTestOut(Schema):
    key: str
    ok: bool
    status: IntegrationStatus
    detail: str
    latency_ms: float | None = None
    tested_at: datetime
