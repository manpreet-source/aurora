"""training contract: dataset validation/provenance/dedup/split, jobs, checkpoints, registry, rollback, Trainer plugins.

Demonstration scale only: the one real trainer is a numpy softmax text classifier. GPU trainers report `unavailable`.
The production model cannot rewrite its own weights: nothing in this module changes a gateway model; registry
promotion to `active` needs a bound approval and only moves a pointer within the registry.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from enum import StrEnum
from typing import Any

from pydantic import Field

from .common import Availability, RequestSchema, Schema
from .learning_validation import LeakageReport


class TrainerOut(Schema):
    name: str
    description: str
    availability: Availability
    requires_gpu: bool
    config_schema: dict[str, Any]
    detail: str = ""


class DatasetCreate(RequestSchema):
    name: str = Field(min_length=1, max_length=120)
    task: str = Field(default="text_classification", max_length=60)
    items: list[dict[str, Any]] = Field(min_length=2, max_length=100_000)  # {"id"?, "text", "label"}
    source: str = Field(min_length=1, max_length=500)  # provenance (required)
    license: str = Field(min_length=1, max_length=200)  # required
    description: str = Field(default="", max_length=2000)


class DatasetOut(Schema):
    id: uuid.UUID
    name: str
    task: str
    status: str  # valid | invalid
    item_count: int
    label_counts: dict[str, int]
    duplicates_removed: int
    source: str
    license: str
    sha256: str
    errors: list[str]
    splits: dict[str, int] | None = None
    leakage: LeakageReport | None = None
    created_by: uuid.UUID
    created_at: datetime


class SplitDatasetIn(RequestSchema):
    ratios: tuple[float, float, float] = (0.7, 0.15, 0.15)
    seed: int = 0


class JobState(StrEnum):
    queued = "queued"
    running = "running"
    succeeded = "succeeded"
    failed = "failed"
    cancelled = "cancelled"


class JobCreate(RequestSchema):
    name: str = Field(min_length=1, max_length=120)
    dataset_id: uuid.UUID
    trainer: str = "numpy_softmax"
    config: dict[str, Any] = Field(default_factory=dict)  # trainer-specific (epochs, lr, l2, seed)


class JobOut(Schema):
    id: uuid.UUID
    name: str
    dataset_id: uuid.UUID
    trainer: str
    config: dict[str, Any]
    state: JobState
    task_id: uuid.UUID | None
    metrics: dict[str, Any]  # real train/validation/test metrics; empty until computed
    model_id: uuid.UUID | None = None
    error: str | None = None
    simulated: bool = False
    created_by: uuid.UUID
    created_at: datetime
    finished_at: datetime | None = None


class CheckpointOut(Schema):
    id: uuid.UUID
    job_id: uuid.UUID
    epoch: int
    metrics: dict[str, float]
    object_id: uuid.UUID | None  # object_storage reference
    sha256: str
    created_at: datetime


class ModelStage(StrEnum):
    candidate = "candidate"
    validated = "validated"  # regression test passed
    active = "active"  # registry pointer only; requires bound approval
    retired = "retired"


class ModelVersionOut(Schema):
    id: uuid.UUID
    name: str
    version: int
    trainer: str
    job_id: uuid.UUID
    stage: ModelStage
    metrics: dict[str, Any]
    regression: dict[str, Any] | None
    object_id: uuid.UUID | None
    sha256: str
    created_at: datetime


class StageChangeIn(RequestSchema):
    stage: ModelStage
    approval_id: uuid.UUID | None = None  # required for `active`


class CompareModelsIn(RequestSchema):
    other_id: uuid.UUID


class CompareModelsOut(Schema):
    a: uuid.UUID
    b: uuid.UUID
    metrics_a: dict[str, Any]
    metrics_b: dict[str, Any]
    deltas: dict[str, float | None]
    comparable: bool
    notes: list[str]


class RegressionOut(Schema):
    model_id: uuid.UUID
    passed: bool | None  # None = no earlier version / no comparable metric
    detail: dict[str, Any]


class RollbackOut(Schema):
    name: str
    restored_version: int
    previous_active_version: int | None
