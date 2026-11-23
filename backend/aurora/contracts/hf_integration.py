"""hf_integration contract: Hugging Face Hub metadata + inference-endpoint adapter + download PLAN (no downloads)."""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import Field

from .common import Availability, RequestSchema, Schema


class HFStatusOut(Schema):
    token_configured: bool  # a token is OPTIONAL; never returned
    availability: Availability  # unverified unless a live call succeeded in this process
    hub_url: str
    live_verified: bool = False
    detail: str = ""


class HFModelOut(Schema):
    repo_id: str
    pipeline_tag: str | None = None
    license: str | None = None
    size_bytes: int | None = None
    downloads: int | None = None
    likes: int | None = None
    gated: bool = False
    tags: list[str] = Field(default_factory=list)
    last_modified: datetime | None = None
    licence_warnings: list[str] = Field(default_factory=list)  # missing / non-commercial / gated / unknown
    source_url: str


class DownloadPlanCreate(RequestSchema):
    repo_id: str = Field(min_length=3, max_length=200, pattern=r"^[\w.-]+/[\w.-]+$")
    revision: str = Field(default="main", max_length=100)
    purpose: str = Field(default="", max_length=500)


class DownloadPlanOut(Schema):
    id: uuid.UUID
    repo_id: str
    revision: str
    status: str  # planned | approval_pending | approved | rejected | expired (NO download is ever executed by this module)
    estimated_size_bytes: int | None = None
    files: list[str] = Field(default_factory=list)
    licence_warnings: list[str] = Field(default_factory=list)
    approval_id: uuid.UUID | None = None
    created_at: datetime


class HFEndpointCheckIn(RequestSchema):
    base_url: str = Field(max_length=500)
    model: str = Field(max_length=200)


class HFEndpointCheckOut(Schema):
    availability: Availability
    detail: str
    latency_ms: float | None = None
