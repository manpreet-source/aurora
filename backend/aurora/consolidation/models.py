"""consolidation tables (Postgres-portable: UUID ids, tenant mixin, JSON)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Index, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from ..db import Base, IdMixin, TenantMixin, TimestampMixin


class ConsolidationRun(IdMixin, TimestampMixin, TenantMixin, Base):
    __tablename__ = "consolidation_run"

    kind: Mapped[str] = mapped_column(index=True)
    state: Mapped[str] = mapped_column(default="queued", index=True)
    dry_run: Mapped[bool] = mapped_column(default=True)
    similarity_threshold: Mapped[float] = mapped_column(default=0.92)
    task_id: Mapped[uuid.UUID | None] = mapped_column(default=None, index=True)
    summary: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    error: Mapped[str | None] = mapped_column(default=None)
    created_by: Mapped[uuid.UUID] = mapped_column()
    finished_at: Mapped[datetime | None] = mapped_column(default=None)


class ConsolidationDuplicateGroup(IdMixin, TimestampMixin, TenantMixin, Base):
    __tablename__ = "consolidation_duplicate_group"

    group_key: Mapped[str] = mapped_column()  # sha256 of the sorted member ids
    record_ids: Mapped[list[Any]] = mapped_column(JSON, default=list)
    similarity: Mapped[float] = mapped_column(default=1.0)
    method: Mapped[str] = mapped_column()
    status: Mapped[str] = mapped_column(default="open", index=True)
    owner_id: Mapped[uuid.UUID | None] = mapped_column(default=None, index=True)  # None for shared-record groups
    shared: Mapped[bool] = mapped_column(default=False)
    keep_record_id: Mapped[uuid.UUID | None] = mapped_column(default=None)
    decided_by: Mapped[uuid.UUID | None] = mapped_column(default=None)
    run_id: Mapped[uuid.UUID | None] = mapped_column(default=None)

    __table_args__ = (UniqueConstraint("tenant_id", "group_key", name="uq_consolidation_dup_key"),)


class ConsolidationContradiction(IdMixin, TimestampMixin, TenantMixin, Base):
    __tablename__ = "consolidation_contradiction"

    pair_key: Mapped[str] = mapped_column()
    record_a: Mapped[uuid.UUID] = mapped_column(index=True)
    record_b: Mapped[uuid.UUID] = mapped_column(index=True)
    reason: Mapped[str] = mapped_column()
    evidence: Mapped[list[Any]] = mapped_column(JSON, default=list)
    status: Mapped[str] = mapped_column(default="open", index=True)
    resolution: Mapped[str | None] = mapped_column(default=None)
    owner_id: Mapped[uuid.UUID | None] = mapped_column(default=None, index=True)
    shared: Mapped[bool] = mapped_column(default=False)
    decided_by: Mapped[uuid.UUID | None] = mapped_column(default=None)
    run_id: Mapped[uuid.UUID | None] = mapped_column(default=None)

    __table_args__ = (UniqueConstraint("tenant_id", "pair_key", name="uq_consolidation_contra_key"),)


class ConsolidationPoisonItem(IdMixin, TimestampMixin, TenantMixin, Base):
    __tablename__ = "consolidation_poison_item"

    record_id: Mapped[uuid.UUID] = mapped_column(index=True)
    content_sha256: Mapped[str] = mapped_column()
    reasons: Mapped[list[Any]] = mapped_column(JSON, default=list)
    status: Mapped[str] = mapped_column(default="pending", index=True)
    note: Mapped[str | None] = mapped_column(default=None)
    decided_by: Mapped[uuid.UUID | None] = mapped_column(default=None)
    run_id: Mapped[uuid.UUID | None] = mapped_column(default=None)

    __table_args__ = (Index("ix_consolidation_poison_rec", "tenant_id", "record_id"),)


class ConsolidationRecordEvent(IdMixin, TimestampMixin, TenantMixin, Base):
    """Version events that memory_record_version does not hold (merges, verification changes)."""

    __tablename__ = "consolidation_record_event"

    record_id: Mapped[uuid.UUID] = mapped_column(index=True)
    version: Mapped[int] = mapped_column()
    content_sha256: Mapped[str] = mapped_column()
    change: Mapped[str] = mapped_column()  # merged | verification_changed
    actor_id: Mapped[uuid.UUID | None] = mapped_column(default=None)


class ConsolidationMergeLink(IdMixin, TimestampMixin, TenantMixin, Base):
    """Provenance: which removed record was folded into which kept record (content kept only as a hash)."""

    __tablename__ = "consolidation_merge_link"

    keeper_id: Mapped[uuid.UUID] = mapped_column(index=True)
    merged_record_id: Mapped[uuid.UUID] = mapped_column()
    merged_sha256: Mapped[str] = mapped_column()
    merged_source: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    merged_created_by: Mapped[uuid.UUID] = mapped_column()
    group_id: Mapped[uuid.UUID] = mapped_column()
    decided_by: Mapped[uuid.UUID] = mapped_column()
