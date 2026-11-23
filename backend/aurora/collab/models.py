"""collab tables."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Boolean, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from ..db import Base, IdMixin, TenantMixin, TimestampMixin


class CollabSettings(Base, IdMixin, TimestampMixin, TenantMixin):
    """One row per tenant."""

    __tablename__ = "collab_settings"
    __table_args__ = (UniqueConstraint("tenant_id", name="uq_collab_settings_tenant"),)

    default_mode: Mapped[str] = mapped_column(String(32), default="suggest")
    per_domain: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    updated_by: Mapped[uuid.UUID | None] = mapped_column(default=None)


class CollabProposal(Base, IdMixin, TimestampMixin, TenantMixin):
    __tablename__ = "collab_proposal"

    mode: Mapped[str] = mapped_column(String(32), index=True)
    effective_mode: Mapped[str] = mapped_column(String(32))
    domain: Mapped[str] = mapped_column(String(60), index=True)
    title: Mapped[str] = mapped_column(String(200))
    summary: Mapped[str] = mapped_column(Text, default="")
    action: Mapped[str | None] = mapped_column(String(160), default=None)
    payload: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    risk_level: Mapped[str] = mapped_column(String(16), default="low")
    status: Mapped[str] = mapped_column(String(24), index=True)
    approval_id: Mapped[uuid.UUID | None] = mapped_column(default=None)
    proposed_by: Mapped[uuid.UUID] = mapped_column(index=True)
    proposed_by_agent: Mapped[str | None] = mapped_column(String(120), default=None)
    decided_by: Mapped[uuid.UUID | None] = mapped_column(default=None)
    decision_note: Mapped[str | None] = mapped_column(Text, default=None)
    result: Mapped[dict[str, Any] | None] = mapped_column(JSON, default=None)
    decided_at: Mapped[datetime | None] = mapped_column(default=None)


class CollabFeedback(Base, IdMixin, TimestampMixin, TenantMixin):
    __tablename__ = "collab_feedback"

    target_type: Mapped[str] = mapped_column(String(40), index=True)
    target_id: Mapped[str] = mapped_column(String(80), index=True)
    rating: Mapped[int] = mapped_column(Integer)
    comment: Mapped[str | None] = mapped_column(Text, default=None)
    labels: Mapped[list[Any]] = mapped_column(JSON, default=list)
    correctness: Mapped[bool | None] = mapped_column(Boolean, default=None)
    created_by: Mapped[uuid.UUID] = mapped_column(index=True)


class CollabExpertInput(Base, IdMixin, TimestampMixin, TenantMixin):
    """Stores hashes/metadata only; the content lives in memory (guarded)."""

    __tablename__ = "collab_expert_input"

    memory_record_id: Mapped[uuid.UUID | None] = mapped_column(default=None)
    domain: Mapped[str] = mapped_column(String(80), index=True)
    verification: Mapped[str] = mapped_column(String(24))
    status: Mapped[str] = mapped_column(String(16))
    content_sha256: Mapped[str] = mapped_column(String(64))
    credentials_note: Mapped[str | None] = mapped_column(String(500), default=None)  # self-declared, unverified
    created_by: Mapped[uuid.UUID] = mapped_column(index=True)


class CollabReviewItem(Base, IdMixin, TimestampMixin, TenantMixin):
    __tablename__ = "collab_review_item"

    kind: Mapped[str] = mapped_column(String(32), index=True)
    status: Mapped[str] = mapped_column(String(16), index=True, default="pending")
    title: Mapped[str] = mapped_column(String(300))
    summary: Mapped[str] = mapped_column(Text, default="")
    ref_module: Mapped[str] = mapped_column(String(60))
    ref_id: Mapped[str] = mapped_column(String(80))
    evidence: Mapped[list[Any]] = mapped_column(JSON, default=list)
    requested_by: Mapped[uuid.UUID | None] = mapped_column(default=None)
    resolved_by: Mapped[uuid.UUID | None] = mapped_column(default=None)
    resolution_note: Mapped[str | None] = mapped_column(Text, default=None)
    resolved_at: Mapped[datetime | None] = mapped_column(default=None)
