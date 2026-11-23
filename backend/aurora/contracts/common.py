"""Shared contract types. Imported by every module and mirrored by the frontend api-client."""

from __future__ import annotations

import uuid
from datetime import datetime
from enum import StrEnum
from typing import Any, Generic, TypeVar

from pydantic import BaseModel, ConfigDict, Field

T = TypeVar("T")


class Schema(BaseModel):
    """Base for every API schema: ORM-friendly, forbids unknown request fields only where noted."""

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)


class RequestSchema(Schema):
    """Base for request bodies: unknown fields are rejected (422)."""

    model_config = ConfigDict(from_attributes=True, extra="forbid", str_strip_whitespace=True)


class ErrorBody(Schema):
    code: str
    message: str
    details: Any | None = None
    request_id: str | None = None


class ErrorResponse(Schema):
    error: ErrorBody


class Page(Schema, Generic[T]):
    """Cursor page. Query params: ?limit=1..200 (default 50)&cursor=<opaque>."""

    items: list[T]
    next_cursor: str | None = None


class Ok(Schema):
    ok: bool = True


class RiskLevel(StrEnum):
    low = "low"
    medium = "medium"
    high = "high"
    critical = "critical"


class Maturity(StrEnum):
    """Honesty label surfaced in the UI for every capability."""

    implemented = "implemented"
    partial = "partial"
    simulated = "simulated"  # deterministic stand-in, clearly labelled
    planned = "planned"
    research = "research"


class Availability(StrEnum):
    """Runtime honesty label for anything that depends on an external or optional thing. Reported by every adapter /
    backend / provider and shown in the UI. `simulation` = a real computation of a model of the thing (not the thing)."""

    available = "available"  # works here and was exercised locally
    simulation = "simulation"  # runs, but is a simulator / stand-in; results must say so
    unverified = "unverified"  # implemented, never exercised against the real external system
    not_configured = "not_configured"  # needs credentials/URL that are absent
    unavailable = "unavailable"  # dependency missing/unreachable (no docker, no GPU, no hardware, ...)


class CapabilityOut(Schema):
    """Generic honest status row used by adapter/backend/provider listings."""

    name: str
    availability: Availability
    maturity: Maturity = Maturity.partial
    detail: str = ""
    simulated: bool = False


class TaskRefOut(Schema):
    """Returned by routes that start asynchronous work as a task (poll GET /tasks/{id})."""

    task_id: uuid.UUID
    kind: str
    status: str = "queued"


class AuthContext(Schema):
    """Resolved identity for a request/task. Built by core_auth, consumed everywhere."""

    user_id: uuid.UUID
    tenant_id: uuid.UUID
    email: str = ""
    roles: list[str] = Field(default_factory=list)
    permissions: frozenset[str] = frozenset()
    session_id: uuid.UUID | None = None
    is_service: bool = False  # background workers acting for a user keep that user's ctx; True only for system jobs
    request_id: str | None = None

    def can(self, permission: str) -> bool:
        return "*" in self.permissions or permission in self.permissions


class Timestamps(Schema):
    created_at: datetime
    updated_at: datetime | None = None
