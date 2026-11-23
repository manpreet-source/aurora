"""evo_release tables (tenant-scoped, Postgres-portable)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Index, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from ..db import Base, IdMixin, TenantMixin, TimestampMixin


class EvoRelease(IdMixin, TimestampMixin, TenantMixin, Base):
    __tablename__ = "evo_rel_release"

    proposal_id: Mapped[uuid.UUID] = mapped_column(index=True)
    target: Mapped[str] = mapped_column()
    target_key: Mapped[str] = mapped_column()
    status: Mapped[str] = mapped_column(index=True)
    stages: Mapped[list[Any]] = mapped_column(JSON, default=list)
    current_stage_index: Mapped[int] = mapped_column(default=0)
    config_version: Mapped[int] = mapped_column()
    previous_version: Mapped[int | None] = mapped_column(default=None)
    change: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    approval_id: Mapped[uuid.UUID] = mapped_column()
    approved_by: Mapped[uuid.UUID] = mapped_column()
    rollback_reason: Mapped[str | None] = mapped_column(default=None)
    auto_rolled_back: Mapped[bool] = mapped_column(default=False)
    applied: Mapped[bool] = mapped_column(default=False)  # written through the target (100% reached)
    baseline: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)  # real metrics snapshot before release
    created_by: Mapped[uuid.UUID] = mapped_column()


class EvoConfigVersion(IdMixin, TimestampMixin, TenantMixin, Base):
    __tablename__ = "evo_rel_config_version"
    __table_args__ = (UniqueConstraint("tenant_id", "target", "target_key", "version", name="uq_evo_rel_cfg_version"),
                      Index("ix_evo_rel_cfg_lookup", "tenant_id", "target", "target_key"))

    target: Mapped[str] = mapped_column()
    target_key: Mapped[str] = mapped_column()
    version: Mapped[int] = mapped_column()
    value: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)  # {} = "no override" (baseline)
    release_id: Mapped[uuid.UUID | None] = mapped_column(default=None)
    active: Mapped[bool] = mapped_column(default=False)


class EvoReleaseEvent(IdMixin, TenantMixin, Base):
    __tablename__ = "evo_rel_event"

    release_id: Mapped[uuid.UUID] = mapped_column(index=True)
    event: Mapped[str] = mapped_column()
    detail: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    actor_id: Mapped[uuid.UUID | None] = mapped_column(default=None)
    created_at: Mapped[datetime] = mapped_column(index=True)
