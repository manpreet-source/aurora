"""tasks contract: model, lifecycle, WorkflowEngine protocol, events."""

from __future__ import annotations

import uuid
from datetime import datetime
from enum import StrEnum
from typing import Any, Protocol

from pydantic import Field

from .budgets import BudgetEnvelope
from .common import RequestSchema, Schema


class TaskStatus(StrEnum):
    queued = "queued"
    running = "running"
    waiting_approval = "waiting_approval"
    paused = "paused"
    succeeded = "succeeded"
    failed = "failed"
    cancelled = "cancelled"
    interrupted = "interrupted"  # process died while running; recoverable via resume


TERMINAL_STATUSES = frozenset({TaskStatus.succeeded, TaskStatus.failed, TaskStatus.cancelled})

# Allowed transitions (enforced in tasks.service.transition(); anything else -> 409 conflict).
TRANSITIONS: dict[TaskStatus, frozenset[TaskStatus]] = {
    TaskStatus.queued: frozenset({TaskStatus.running, TaskStatus.cancelled}),
    TaskStatus.running: frozenset({TaskStatus.succeeded, TaskStatus.failed, TaskStatus.cancelled,
                                   TaskStatus.waiting_approval, TaskStatus.paused, TaskStatus.interrupted}),
    TaskStatus.waiting_approval: frozenset({TaskStatus.running, TaskStatus.cancelled, TaskStatus.failed}),
    TaskStatus.paused: frozenset({TaskStatus.queued, TaskStatus.cancelled}),
    TaskStatus.interrupted: frozenset({TaskStatus.queued, TaskStatus.cancelled, TaskStatus.failed}),
    TaskStatus.failed: frozenset({TaskStatus.queued}),  # resume = retry from last checkpoint
    TaskStatus.succeeded: frozenset(),
    TaskStatus.cancelled: frozenset(),
}


class TaskCreate(RequestSchema):
    kind: str  # must be registered; see GET /tasks/kinds
    title: str = Field(min_length=1, max_length=200)
    input: dict[str, Any] = Field(default_factory=dict)
    priority: int = Field(default=5, ge=0, le=9)
    budget: BudgetEnvelope | None = None


class TaskStepOut(Schema):
    index: int
    name: str
    status: str
    started_at: datetime | None = None
    finished_at: datetime | None = None
    detail: str | None = None


class TaskOut(Schema):
    id: uuid.UUID
    kind: str
    title: str
    status: TaskStatus
    priority: int
    progress: float  # 0..1
    created_by: uuid.UUID
    input: dict[str, Any]
    result: dict[str, Any] | None
    error: str | None
    attempt: int
    checkpoint: dict[str, Any] | None = None
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    updated_at: datetime


class TaskDetail(TaskOut):
    steps: list[TaskStepOut] = Field(default_factory=list)


class TaskEventOut(Schema):
    seq: int  # per-task monotonically increasing; SSE id
    task_id: uuid.UUID
    type: str  # status | progress | log | step | result | error
    data: dict[str, Any]
    ts: datetime


class TaskKindOut(Schema):
    kind: str
    description: str
    input_schema: dict[str, Any]
    risk_level: str
    maturity: str


class TaskStats(Schema):
    counts_by_status: dict[str, int]
    avg_duration_seconds: float | None
    success_rate_7d: float | None


class TaskContext(Schema):
    """Passed to task handlers by the runner."""

    task_id: uuid.UUID
    attempt: int
    checkpoint: dict[str, Any] | None = None


class WorkflowEngine(Protocol):
    """The seam that lets a durable engine (Temporal etc.) replace the DB-backed runner later.
    All methods are sync, idempotent, and must not raise for unknown ids except NotFound.

    `resume(task_id, lease)`: the service has already moved the row to `queued` (resume from paused/interrupted/
    failed) or to `running` (resume after approval, in which case it also acquired a compute `lease`). An engine that
    adopts a `running` row owns that lease and must release it when the run ends; one that does not adopt it must
    release it immediately. Engines without compute leases accept and ignore `lease`."""

    def start(self) -> None: ...  # start workers, run recovery()
    def stop(self, timeout: float = 10.0) -> None: ...
    def submit(self, task_id: uuid.UUID) -> None: ...  # enqueue an already-persisted task
    def cancel(self, task_id: uuid.UUID) -> None: ...
    def resume(self, task_id: uuid.UUID, lease: Any = None) -> None: ...  # lease: opaque compute lease or None
    def has_capacity(self) -> bool: ...  # a worker slot is free (service gates approval-resume on it)
    def recover(self) -> int: ...  # mark orphaned `running` tasks interrupted; returns count
