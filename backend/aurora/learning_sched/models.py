"""learning_sched tables (tenant-scoped, Postgres-portable)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Float, Index, String
from sqlalchemy.orm import Mapped, mapped_column

from ..db import Base, IdMixin, TenantMixin, TimestampMixin


class LearningJob(IdMixin, TimestampMixin, TenantMixin, Base):
    __tablename__ = "learning_job"

    name: Mapped[str] = mapped_column(String(120))
    workflow: Mapped[str] = mapped_column(String(80))
    task_kind: Mapped[str] = mapped_column(String(120))
    cadence: Mapped[str] = mapped_column(String(16))
    interval_minutes: Mapped[int | None] = mapped_column(default=None)
    hour_utc: Mapped[int] = mapped_column(default=2)
    weekday: Mapped[int | None] = mapped_column(default=None)
    day_of_month: Mapped[int | None] = mapped_column(default=None)
    params: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    failure_policy: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    budget: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(String(16), index=True)
    next_run_at: Mapped[datetime | None] = mapped_column(default=None, index=True)
    last_run_at: Mapped[datetime | None] = mapped_column(default=None)
    last_status: Mapped[str | None] = mapped_column(String(24), default=None)
    consecutive_failures: Mapped[int] = mapped_column(default=0)
    created_by: Mapped[uuid.UUID] = mapped_column()
    owner: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)  # submit-identity snapshot (email, roles, perms)
    deleted_at: Mapped[datetime | None] = mapped_column(default=None)


class LearningJobRun(IdMixin, TimestampMixin, TenantMixin, Base):
    __tablename__ = "learning_job_run"
    __table_args__ = (Index("ix_learning_job_run_job_created", "job_id", "created_at"),)

    job_id: Mapped[uuid.UUID] = mapped_column(index=True)
    job_name: Mapped[str] = mapped_column(String(120))
    status: Mapped[str] = mapped_column(String(24), index=True)
    trigger: Mapped[str] = mapped_column(String(16), default="schedule")  # schedule | manual | retry
    task_id: Mapped[uuid.UUID | None] = mapped_column(default=None, index=True)
    attempt: Mapped[int] = mapped_column(default=1)
    scheduled_for: Mapped[datetime] = mapped_column()
    started_at: Mapped[datetime | None] = mapped_column(default=None)
    finished_at: Mapped[datetime | None] = mapped_column(default=None)
    cost_usd: Mapped[float | None] = mapped_column(Float, default=None)
    result: Mapped[dict[str, Any] | None] = mapped_column(JSON, default=None)
    error: Mapped[str | None] = mapped_column(String(2000), default=None)
    requested_by: Mapped[uuid.UUID | None] = mapped_column(default=None)
