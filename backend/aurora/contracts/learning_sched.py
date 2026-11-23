"""learning_sched contract: durable DB-backed scheduler. Jobs execute THROUGH the task engine (no private runner)."""

from __future__ import annotations

import uuid
from datetime import datetime
from enum import StrEnum
from typing import Any

from pydantic import Field

from .common import RequestSchema, Schema


class Cadence(StrEnum):
    manual = "manual"
    interval = "interval"  # every `interval_minutes`
    daily = "daily"
    weekly = "weekly"
    monthly = "monthly"


class JobStatus(StrEnum):
    active = "active"
    paused = "paused"
    disabled = "disabled"


class RunStatus(StrEnum):
    scheduled = "scheduled"
    running = "running"
    succeeded = "succeeded"
    failed = "failed"
    skipped_budget = "skipped_budget"  # quota/budget exhausted: skipped honestly, recorded
    skipped_stopped = "skipped_stopped"  # STOP engaged
    cancelled = "cancelled"


class FailurePolicy(Schema):
    max_retries: int = Field(default=2, ge=0, le=10)
    backoff_seconds: float = Field(default=60.0, ge=0, le=86_400)
    pause_after_consecutive_failures: int = Field(default=5, ge=1, le=100)


class JobBudget(Schema):
    max_cost_usd_per_run: float | None = Field(default=None, ge=0)
    max_tokens_per_run: int | None = Field(default=None, ge=0)
    max_runs_per_day: int | None = Field(default=None, ge=1)


class JobCreate(RequestSchema):
    name: str = Field(min_length=1, max_length=120)
    workflow: str = Field(max_length=80)  # key from GET /learning/workflows, or any registered task kind
    cadence: Cadence = Cadence.daily
    interval_minutes: int | None = Field(default=None, ge=1, le=525_600)
    hour_utc: int = Field(default=2, ge=0, le=23)
    weekday: int | None = Field(default=None, ge=0, le=6)  # for weekly (0=Monday)
    day_of_month: int | None = Field(default=None, ge=1, le=28)  # for monthly
    params: dict[str, Any] = Field(default_factory=dict)
    failure_policy: FailurePolicy = Field(default_factory=FailurePolicy)
    budget: JobBudget = Field(default_factory=JobBudget)
    enabled: bool = True


class JobUpdate(RequestSchema):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    cadence: Cadence | None = None
    interval_minutes: int | None = Field(default=None, ge=1, le=525_600)
    hour_utc: int | None = Field(default=None, ge=0, le=23)
    weekday: int | None = Field(default=None, ge=0, le=6)
    day_of_month: int | None = Field(default=None, ge=1, le=28)
    params: dict[str, Any] | None = None
    failure_policy: FailurePolicy | None = None
    budget: JobBudget | None = None


class JobOut(Schema):
    id: uuid.UUID
    name: str
    workflow: str
    cadence: Cadence
    interval_minutes: int | None
    hour_utc: int
    weekday: int | None
    day_of_month: int | None
    params: dict[str, Any]
    failure_policy: FailurePolicy
    budget: JobBudget
    status: JobStatus
    next_run_at: datetime | None
    last_run_at: datetime | None
    last_status: RunStatus | None
    consecutive_failures: int = 0
    created_by: uuid.UUID
    created_at: datetime


class JobRunOut(Schema):
    id: uuid.UUID
    job_id: uuid.UUID
    job_name: str
    status: RunStatus
    task_id: uuid.UUID | None
    attempt: int
    scheduled_for: datetime
    started_at: datetime | None
    finished_at: datetime | None
    cost_usd: float | None = None  # real metered cost; None when unknown
    result: dict[str, Any] | None = None
    error: str | None = None


class WorkflowDefOut(Schema):
    key: str  # e.g. daily.source_scan, weekly.consolidation, monthly.benchmark
    label: str
    cadence_hint: Cadence
    task_kind: str  # the task kind that executes it
    description: str
    default_params: dict[str, Any]
    available: bool  # False when the task kind's module is not loaded
    unavailable_reason: str | None = None


class SchedulerStatusOut(Schema):
    running: bool
    resumable: bool = True  # next_run_at is persisted: restart picks up due jobs
    last_tick_at: datetime | None
    tick_seconds: float
    jobs_total: int
    jobs_active: int
    jobs_due: int
    note: str = "Jobs execute through the task engine; the scheduler only decides WHEN to submit."
