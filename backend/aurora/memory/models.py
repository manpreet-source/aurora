"""memory tables. `embedding` is a JSON float list (pgvector `vector` column is a later, Postgres-only migration)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Index
from sqlalchemy.orm import Mapped, mapped_column

from ..db import Base, IdMixin, TenantMixin, TimestampMixin


class MemoryRecord(IdMixin, TimestampMixin, TenantMixin, Base):
    __tablename__ = "memory_record"

    created_by: Mapped[uuid.UUID] = mapped_column(index=True)
    content: Mapped[str] = mapped_column()
    content_hash: Mapped[str] = mapped_column()
    kind: Mapped[str] = mapped_column()
    source: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    verification: Mapped[str] = mapped_column(default="unverified")
    status: Mapped[str] = mapped_column(default="active")
    quarantine_reason: Mapped[str | None] = mapped_column(default=None)
    trust_score: Mapped[float] = mapped_column(default=0.0)
    retention: Mapped[str] = mapped_column(default="keep")
    expires_at: Mapped[datetime | None] = mapped_column(default=None, index=True)
    tags: Mapped[list[Any]] = mapped_column(JSON, default=list)
    tags_flat: Mapped[str] = mapped_column(default="")  # "|a|b|" for portable tag filtering
    meta: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    guard: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    shared: Mapped[bool] = mapped_column(default=False)
    version: Mapped[int] = mapped_column(default=1)
    embedding: Mapped[list[Any]] = mapped_column(JSON, default=list)
    embedding_model: Mapped[str] = mapped_column(default="")

    __table_args__ = (Index("ix_memory_record_dedup", "tenant_id", "created_by", "content_hash"),)


class MemoryRecordVersion(IdMixin, TimestampMixin, TenantMixin, Base):
    """Snapshot of the content a record had BEFORE an edit."""

    __tablename__ = "memory_record_version"

    record_id: Mapped[uuid.UUID] = mapped_column(index=True)
    version: Mapped[int] = mapped_column()
    content: Mapped[str] = mapped_column()
    content_hash: Mapped[str] = mapped_column()
    verification: Mapped[str] = mapped_column()
    edited_by: Mapped[uuid.UUID] = mapped_column()
