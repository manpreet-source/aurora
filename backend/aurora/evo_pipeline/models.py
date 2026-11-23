"""evo_pipeline tables (tenant-scoped, Postgres-portable)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import JSON, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from ..db import Base, IdMixin, TenantMixin, TimestampMixin, UTCDateTime


class EvoObservation(IdMixin, TimestampMixin, TenantMixin, Base):
    __tablename__ = "evo_pipeline_observation"
    __table_args__ = (UniqueConstraint("tenant_id", "source", "ref_module", "ref_id", name="uq_evo_obs_ref"),)

    source: Mapped[str] = mapped_column(String(32), index=True)
    ref_module: Mapped[str] = mapped_column(String(64))
    ref_id: Mapped[str] = mapped_column(String(200))
    summary: Mapped[str] = mapped_column(Text)
    severity: Mapped[str] = mapped_column(String(16))
    proposal_id: Mapped[uuid.UUID | None] = mapped_column(default=None, index=True)


class EvoProposal(IdMixin, TimestampMixin, TenantMixin, Base):
    __tablename__ = "evo_pipeline_proposal"

    title: Mapped[str] = mapped_column(String(200))
    stage: Mapped[str] = mapped_column(String(24), index=True)
    kind: Mapped[str] = mapped_column(String(16), index=True)
    target: Mapped[str] = mapped_column(String(120))
    change: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    diagnosis: Mapped[str] = mapped_column(Text)
    rationale: Mapped[str] = mapped_column(Text, default="")
    observation_ids: Mapped[list[Any]] = mapped_column(JSON, default=list)
    proposal_hash: Mapped[str] = mapped_column(String(64))
    baseline_run_id: Mapped[uuid.UUID | None] = mapped_column(default=None)
    candidate_run_id: Mapped[uuid.UUID | None] = mapped_column(default=None)
    sandbox_run_id: Mapped[uuid.UUID | None] = mapped_column(default=None)
    security_review_id: Mapped[uuid.UUID | None] = mapped_column(default=None)
    approval_id: Mapped[uuid.UUID | None] = mapped_column(default=None)
    release_id: Mapped[uuid.UUID | None] = mapped_column(default=None)
    baseline_snapshot: Mapped[dict[str, Any] | None] = mapped_column(JSON, default=None)
    candidate_snapshot: Mapped[dict[str, Any] | None] = mapped_column(JSON, default=None)
    comparison: Mapped[dict[str, Any] | None] = mapped_column(JSON, default=None)
    history: Mapped[list[Any]] = mapped_column(JSON, default=list)
    proposed_by: Mapped[uuid.UUID] = mapped_column(index=True)
    approved_by: Mapped[uuid.UUID | None] = mapped_column(default=None)
    rejection_reason: Mapped[str | None] = mapped_column(Text, default=None)


class EvoSecurityReview(IdMixin, TimestampMixin, TenantMixin, Base):
    __tablename__ = "evo_pipeline_security_review"

    proposal_id: Mapped[uuid.UUID] = mapped_column(index=True)
    reviewer_id: Mapped[uuid.UUID] = mapped_column()
    verdict: Mapped[str] = mapped_column(String(8))
    findings: Mapped[list[Any]] = mapped_column(JSON, default=list)
    auto_findings: Mapped[list[Any]] = mapped_column(JSON, default=list)
    notes: Mapped[str] = mapped_column(Text, default="")
    proposal_hash: Mapped[str] = mapped_column(String(64))


class EvoSandboxRun(IdMixin, TimestampMixin, TenantMixin, Base):
    __tablename__ = "evo_pipeline_sandbox_run"

    proposal_id: Mapped[uuid.UUID] = mapped_column(index=True)
    status: Mapped[str] = mapped_column(String(16))
    code_sha256: Mapped[str] = mapped_column(String(64))
    result: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    created_by: Mapped[uuid.UUID] = mapped_column()
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime, default=None)
