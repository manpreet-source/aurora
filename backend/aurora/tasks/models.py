"""ORM tables: tasks_task, tasks_event, tasks_step (all tenant-scoped)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Index, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from ..db import Base, IdMixin, TenantMixin, TimestampMixin


class TasksTask(IdMixin, TimestampMixin, TenantMixin, Base):
    __tablename__ = "tasks_task"

    created_by: Mapped[uuid.UUID] = mapped_column(index=True)
    kind: Mapped[str] = mapped_column(index=True)
    title: Mapped[str]
    status: Mapped[str] = mapped_column(index=True, default="queued")
    priority: Mapped[int] = mapped_column(default=5)
    progress: Mapped[float] = mapped_column(default=0.0)
    input: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    result: Mapped[dict[str, Any] | None] = mapped_column(JSON, default=None)
    error: Mapped[str | None] = mapped_column(default=None)
    attempt: Mapped[int] = mapped_column(default=0)
    checkpoint: Mapped[dict[str, Any] | None] = mapped_column(JSON, default=None)
    # Execution identity snapshot (roles + permissions of the submitter at submit time): workers act with exactly
    # these and never more. The model is never an authority on permissions.
    permissions: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    budget: Mapped[dict[str, Any] | None] = mapped_column(JSON, default=None)
    agents: Mapped[list[Any]] = mapped_column(JSON, default=list)  # always empty in Phase 1 (no agent runtime)
    model_info: Mapped[dict[str, Any] | None] = mapped_column(JSON, default=None)  # model/provider/simulated used
    score: Mapped[float | None] = mapped_column(default=None)  # e.g. benchmark.smoke pass rate
    event_seq: Mapped[int] = mapped_column(default=0)
    cancel_requested: Mapped[bool] = mapped_column(default=False)
    started_at: Mapped[datetime | None] = mapped_column(default=None)
    finished_at: Mapped[datetime | None] = mapped_column(default=None)
    heartbeat_at: Mapped[datetime | None] = mapped_column(default=None)

    __table_args__ = (Index("ix_tasks_task_claim", "tenant_id", "status", "priority"),)


class TasksEvent(IdMixin, TenantMixin, Base):
    __tablename__ = "tasks_event"

    task_id: Mapped[uuid.UUID] = mapped_column(index=True)
    seq: Mapped[int]
    type: Mapped[str]
    data: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    ts: Mapped[datetime]

    __table_args__ = (UniqueConstraint("task_id", "seq"),)


class TasksStep(IdMixin, TenantMixin, Base):
    __tablename__ = "tasks_step"

    task_id: Mapped[uuid.UUID] = mapped_column(index=True)
    index: Mapped[int]
    name: Mapped[str]
    status: Mapped[str] = mapped_column(default="running")
    started_at: Mapped[datetime | None] = mapped_column(default=None)
    finished_at: Mapped[datetime | None] = mapped_column(default=None)
    detail: Mapped[str | None] = mapped_column(default=None)

    __table_args__ = (UniqueConstraint("task_id", "index"),)
