"""experiments tables (tenant-scoped, Postgres-portable)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import JSON, BigInteger, Boolean, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from ..db import Base, IdMixin, TenantMixin, TimestampMixin, UTCDateTime


class ExpDataset(IdMixin, TimestampMixin, TenantMixin, Base):
    __tablename__ = "experiments_dataset"
    __table_args__ = (UniqueConstraint("tenant_id", "name", name="uq_experiments_dataset_name"),)

    name: Mapped[str] = mapped_column(String(120))
    description: Mapped[str] = mapped_column(Text, default="")
    license: Mapped[str] = mapped_column(String(200))
    source: Mapped[str] = mapped_column(String(500))
    latest_version: Mapped[int] = mapped_column(Integer, default=0)
    created_by: Mapped[uuid.UUID] = mapped_column()


class ExpDatasetVersion(IdMixin, TimestampMixin, TenantMixin, Base):
    """Immutable: no update/delete route exists."""

    __tablename__ = "experiments_dataset_version"
    __table_args__ = (UniqueConstraint("dataset_id", "version", name="uq_experiments_dataset_version"),)

    dataset_id: Mapped[uuid.UUID] = mapped_column(index=True)
    version: Mapped[int] = mapped_column(Integer)
    content_ref: Mapped[str] = mapped_column(String(500))
    sha256: Mapped[str | None] = mapped_column(String(64), default=None)
    row_count: Mapped[int | None] = mapped_column(Integer, default=None)
    notes: Mapped[str] = mapped_column(Text, default="")


class Experiment(IdMixin, TimestampMixin, TenantMixin, Base):
    __tablename__ = "experiments_experiment"

    title: Mapped[str] = mapped_column(String(200))
    question: Mapped[str] = mapped_column(Text)
    hypothesis: Mapped[str] = mapped_column(Text)
    references: Mapped[list[Any]] = mapped_column(JSON, default=list)
    baseline: Mapped[str] = mapped_column(Text, default="")
    config: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    dataset_version_id: Mapped[uuid.UUID | None] = mapped_column(default=None)
    metrics: Mapped[list[Any]] = mapped_column(JSON, default=list)
    executor: Mapped[str] = mapped_column(String(60), default="manual")
    project_id: Mapped[uuid.UUID | None] = mapped_column(default=None)
    status: Mapped[str] = mapped_column(String(16), default="draft", index=True)
    limitations: Mapped[str] = mapped_column(Text, default="")
    conclusion: Mapped[str | None] = mapped_column(Text, default=None)
    based_on_run_ids: Mapped[list[Any]] = mapped_column(JSON, default=list)
    created_by: Mapped[uuid.UUID] = mapped_column(index=True)
    completed_at: Mapped[datetime | None] = mapped_column(UTCDateTime, default=None)


class ExperimentRun(IdMixin, TimestampMixin, TenantMixin, Base):
    __tablename__ = "experiments_run"

    experiment_id: Mapped[uuid.UUID] = mapped_column(index=True)
    state: Mapped[str] = mapped_column(String(16), default="queued", index=True)
    seed: Mapped[int] = mapped_column(BigInteger, default=0)
    config: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    results: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    repro: Mapped[dict[str, Any] | None] = mapped_column(JSON, default=None)
    task_id: Mapped[uuid.UUID | None] = mapped_column(default=None, index=True)
    simulated: Mapped[bool] = mapped_column(Boolean, default=False)
    error: Mapped[str | None] = mapped_column(Text, default=None)
    reproduction_of: Mapped[uuid.UUID | None] = mapped_column(default=None, index=True)
    reproducible: Mapped[bool | None] = mapped_column(Boolean, default=None)  # set on finished reproduction runs only
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime, default=None)
