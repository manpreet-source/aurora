"""experiments contract: registry, runs, immutable completed records, datasets+versions, progress dashboard data."""

from __future__ import annotations

import uuid
from datetime import datetime
from enum import StrEnum
from typing import Any

from pydantic import Field

from .common import RequestSchema, Schema


class ExperimentStatus(StrEnum):
    draft = "draft"
    running = "running"
    completed = "completed"  # IMMUTABLE once here (edits -> 409; new experiment/run instead)
    failed = "failed"
    cancelled = "cancelled"


class RunState(StrEnum):
    queued = "queued"
    running = "running"
    succeeded = "succeeded"
    failed = "failed"
    cancelled = "cancelled"


class ExperimentCreate(RequestSchema):
    title: str = Field(min_length=1, max_length=200)
    question: str = Field(min_length=1, max_length=2000)
    hypothesis: str = Field(min_length=1, max_length=2000)
    references: list[str] = Field(default_factory=list, max_length=50)  # paper ids / DOIs / urls
    baseline: str = Field(default="", max_length=2000)
    config: dict[str, Any] = Field(default_factory=dict)
    dataset_version_id: uuid.UUID | None = None
    metrics: list[str] = Field(default_factory=list, max_length=30)
    executor: str = Field(default="manual", max_length=60)  # manual | simulation | benchmark | training | custom plugin key
    project_id: uuid.UUID | None = None  # research_lab project


class ExperimentUpdate(RequestSchema):
    title: str | None = Field(default=None, max_length=200)
    question: str | None = None
    hypothesis: str | None = None
    references: list[str] | None = None
    baseline: str | None = None
    config: dict[str, Any] | None = None
    metrics: list[str] | None = None
    limitations: str | None = Field(default=None, max_length=4000)


class ReproInfo(Schema):
    seed: int | None
    env_hash: str  # sha256 over python version, platform, and pinned package versions of the run environment
    python: str
    packages: dict[str, str]
    config_hash: str
    dataset_version_id: uuid.UUID | None = None
    code_ref: str | None = None


class ExperimentOut(Schema):
    id: uuid.UUID
    title: str
    question: str
    hypothesis: str
    references: list[str]
    baseline: str
    config: dict[str, Any]
    dataset_version_id: uuid.UUID | None
    metrics: list[str]
    executor: str
    project_id: uuid.UUID | None
    status: ExperimentStatus
    limitations: str
    conclusion: str | None
    run_count: int = 0
    reproducible: bool | None = None  # None = never reproduced; True/False from a recorded reproduction comparison
    created_by: uuid.UUID
    created_at: datetime
    completed_at: datetime | None = None


class RunCreate(RequestSchema):
    seed: int = 0
    config_overrides: dict[str, Any] = Field(default_factory=dict)


class RunOut(Schema):
    id: uuid.UUID
    experiment_id: uuid.UUID
    state: RunState
    seed: int
    config: dict[str, Any]
    results: dict[str, Any]  # measured values only; empty until the executor produced them
    repro: ReproInfo | None
    task_id: uuid.UUID | None
    simulated: bool = False
    error: str | None = None
    reproduction_of: uuid.UUID | None = None
    created_at: datetime
    finished_at: datetime | None = None


class CompleteIn(RequestSchema):
    conclusion: str = Field(min_length=1, max_length=4000)
    limitations: str = Field(min_length=1, max_length=4000)  # required: a conclusion without stated limits is rejected
    based_on_run_ids: list[uuid.UUID] = Field(min_length=1, max_length=50)


class ReproduceOut(Schema):
    original_run_id: uuid.UUID
    new_run_id: uuid.UUID
    task_id: uuid.UUID | None


class ReproductionCheckOut(Schema):
    original_run_id: uuid.UUID
    reproduction_run_id: uuid.UUID
    reproducible: bool
    same_env_hash: bool
    metric_diffs: dict[str, float | None]
    tolerance: float


class DatasetCreate(RequestSchema):
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=2000)
    license: str = Field(min_length=1, max_length=200)
    source: str = Field(min_length=1, max_length=500)


class DatasetOut(Schema):
    id: uuid.UUID
    name: str
    description: str
    license: str
    source: str
    latest_version: int
    created_by: uuid.UUID
    created_at: datetime


class DatasetVersionCreate(RequestSchema):
    content_ref: str = Field(min_length=1, max_length=500)  # object_storage id, file path under datasets/, or inline marker
    sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    row_count: int | None = Field(default=None, ge=0)
    notes: str = Field(default="", max_length=2000)


class DatasetVersionOut(Schema):
    id: uuid.UUID
    dataset_id: uuid.UUID
    version: int
    content_ref: str
    sha256: str | None
    row_count: int | None
    notes: str
    created_at: datetime


class ProgressOut(Schema):
    """Dashboard data: every number is a count of stored records."""

    total: int
    draft: int
    ongoing: int
    completed: int
    failed: int
    reproducible: int
    not_yet_reproduced: int
    recent: list[dict[str, Any]]  # [{id, title, status, updated_at}] max 10
