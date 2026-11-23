"""learning_validation tables (tenant-scoped, Postgres-portable)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Float, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from ..db import Base, IdMixin, TenantMixin, TimestampMixin, UTCDateTime


class LvCandidate(IdMixin, TimestampMixin, TenantMixin, Base):
    __tablename__ = "learning_validation_candidate"

    status: Mapped[str] = mapped_column(String(16), index=True)
    reasons: Mapped[list[Any]] = mapped_column(JSON, default=list)
    reason_codes: Mapped[list[Any]] = mapped_column(JSON, default=list)
    scores: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    total_score: Mapped[float] = mapped_column(Float, default=0.0)
    retention: Mapped[str] = mapped_column(String(16))
    retention_until: Mapped[datetime | None] = mapped_column(UTCDateTime, default=None)
    conflicts_with: Mapped[list[Any]] = mapped_column(JSON, default=list)
    memory_record_id: Mapped[uuid.UUID | None] = mapped_column(default=None)
    scan_verdict: Mapped[str] = mapped_column(String(16))
    source_type: Mapped[str] = mapped_column(String(16))
    source_ref: Mapped[str | None] = mapped_column(String(1000), default=None)
    license: Mapped[str | None] = mapped_column(String(200), default=None)
    topic: Mapped[str] = mapped_column(String(200), default="")
    content: Mapped[str] = mapped_column(Text)
    content_sha256: Mapped[str] = mapped_column(String(64), index=True)
    created_by: Mapped[uuid.UUID] = mapped_column()


class LvPolicy(IdMixin, TimestampMixin, TenantMixin, Base):
    """One row per tenant; absent row = documented defaults."""

    __tablename__ = "learning_validation_policy"

    data: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    updated_by: Mapped[uuid.UUID | None] = mapped_column(default=None)

    __table_args__ = (UniqueConstraint("tenant_id", name="uq_lv_policy_tenant"),)
