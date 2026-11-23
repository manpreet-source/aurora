"""training tables (tenant-scoped, Postgres-portable)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import JSON, BigInteger, Boolean, Integer, LargeBinary, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from ..db import Base, IdMixin, TenantMixin, TimestampMixin


class TrainingDataset(IdMixin, TimestampMixin, TenantMixin, Base):
    __tablename__ = "training_dataset"

    name: Mapped[str] = mapped_column(String(120), index=True)
    task: Mapped[str] = mapped_column(String(60), default="text_classification")
    status: Mapped[str] = mapped_column(String(16), default="valid")
    description: Mapped[str] = mapped_column(Text, default="")
    items: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)  # deduplicated {id,text,label}
    label_counts: Mapped[dict[str, int]] = mapped_column(JSON, default=dict)
    duplicates_removed: Mapped[int] = mapped_column(Integer, default=0)
    source: Mapped[str] = mapped_column(String(500))
    license: Mapped[str] = mapped_column(String(200))
    sha256: Mapped[str] = mapped_column(String(64))
    errors: Mapped[list[str]] = mapped_column(JSON, default=list)
    splits: Mapped[dict[str, list[str]] | None] = mapped_column(JSON, default=None)  # split -> item ids
    split_seed: Mapped[int | None] = mapped_column(BigInteger, default=None)
    leakage: Mapped[dict[str, Any] | None] = mapped_column(JSON, default=None)
    created_by: Mapped[uuid.UUID] = mapped_column(index=True)


class TrainingJob(IdMixin, TimestampMixin, TenantMixin, Base):
    __tablename__ = "training_job"

    name: Mapped[str] = mapped_column(String(120), index=True)
    dataset_id: Mapped[uuid.UUID] = mapped_column(index=True)
    trainer: Mapped[str] = mapped_column(String(80))
    config: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    state: Mapped[str] = mapped_column(String(16), index=True, default="queued")
    task_id: Mapped[uuid.UUID | None] = mapped_column(default=None, index=True)
    metrics: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    model_id: Mapped[uuid.UUID | None] = mapped_column(default=None)
    error: Mapped[str | None] = mapped_column(Text, default=None)
    simulated: Mapped[bool] = mapped_column(Boolean, default=False)
    created_by: Mapped[uuid.UUID] = mapped_column(index=True)
    finished_at: Mapped[datetime | None] = mapped_column(default=None)


class TrainingCheckpoint(IdMixin, TimestampMixin, TenantMixin, Base):
    __tablename__ = "training_checkpoint"

    job_id: Mapped[uuid.UUID] = mapped_column(index=True)
    epoch: Mapped[int] = mapped_column(Integer)
    metrics: Mapped[dict[str, float]] = mapped_column(JSON, default=dict)
    object_id: Mapped[uuid.UUID | None] = mapped_column(default=None)
    sha256: Mapped[str] = mapped_column(String(64))


class TrainingModelVersion(IdMixin, TimestampMixin, TenantMixin, Base):
    __tablename__ = "training_model_version"

    name: Mapped[str] = mapped_column(String(120), index=True)
    version: Mapped[int] = mapped_column(Integer)
    trainer: Mapped[str] = mapped_column(String(80))
    job_id: Mapped[uuid.UUID] = mapped_column(index=True)
    dataset_id: Mapped[uuid.UUID] = mapped_column(index=True)
    stage: Mapped[str] = mapped_column(String(16), index=True, default="candidate")
    metrics: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    regression: Mapped[dict[str, Any] | None] = mapped_column(JSON, default=None)
    object_id: Mapped[uuid.UUID | None] = mapped_column(default=None)
    blob: Mapped[bytes | None] = mapped_column(LargeBinary, default=None)  # only when no object store is registered
    sha256: Mapped[str] = mapped_column(String(64))
