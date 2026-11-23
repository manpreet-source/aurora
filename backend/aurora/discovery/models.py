"""discovery tables (tenant-scoped, Postgres-portable)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from ..db import Base, IdMixin, TenantMixin, TimestampMixin, UTCDateTime


class DiscoveryProject(IdMixin, TimestampMixin, TenantMixin, Base):
    __tablename__ = "discovery_project"

    domain: Mapped[str] = mapped_column(String(200))
    question: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(32), default="queued", index=True)
    current_stage: Mapped[str | None] = mapped_column(String(32), default=None)
    review_gates: Mapped[list[Any]] = mapped_column(JSON, default=list)
    source_names: Mapped[list[Any]] = mapped_column(JSON, default=list)
    max_papers: Mapped[int] = mapped_column(Integer, default=10)
    simulation_scenario_id: Mapped[uuid.UUID | None] = mapped_column(default=None)
    experiment_executor: Mapped[str | None] = mapped_column(String(60), default=None)
    research_project_id: Mapped[uuid.UUID | None] = mapped_column(default=None)
    experiment_ids: Mapped[list[Any]] = mapped_column(JSON, default=list)
    simulation_run_ids: Mapped[list[Any]] = mapped_column(JSON, default=list)
    report_id: Mapped[uuid.UUID | None] = mapped_column(default=None)
    task_id: Mapped[uuid.UUID | None] = mapped_column(default=None)
    conclusion: Mapped[str | None] = mapped_column(Text, default=None)
    simulated_components: Mapped[list[Any]] = mapped_column(JSON, default=list)
    state: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)  # scratch: hypothesis ids, runs, follow-ups
    created_by: Mapped[uuid.UUID] = mapped_column(index=True)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime, default=None)


class DiscoveryStageRow(IdMixin, TimestampMixin, TenantMixin, Base):
    __tablename__ = "discovery_stage"

    discovery_id: Mapped[uuid.UUID] = mapped_column(index=True)
    stage: Mapped[str] = mapped_column(String(32))
    status: Mapped[str] = mapped_column(String(24), default="pending")
    summary: Mapped[str] = mapped_column(Text, default="")
    record_refs: Mapped[list[Any]] = mapped_column(JSON, default=list)
    started_at: Mapped[datetime | None] = mapped_column(UTCDateTime, default=None)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime, default=None)
    decided_by: Mapped[uuid.UUID | None] = mapped_column(default=None)
    decision: Mapped[str | None] = mapped_column(String(16), default=None)
    decision_note: Mapped[str | None] = mapped_column(Text, default=None)
    review_item_id: Mapped[uuid.UUID | None] = mapped_column(default=None)


class DiscoveryFinding(IdMixin, TimestampMixin, TenantMixin, Base):
    __tablename__ = "discovery_finding"

    discovery_id: Mapped[uuid.UUID] = mapped_column(index=True)
    statement: Mapped[str] = mapped_column(Text)
    kind: Mapped[str] = mapped_column(String(32))
    verification: Mapped[str] = mapped_column(String(16))
    evidence: Mapped[list[Any]] = mapped_column(JSON, default=list)


class DiscoveryReport(IdMixin, TimestampMixin, TenantMixin, Base):
    __tablename__ = "discovery_report"

    discovery_id: Mapped[uuid.UUID] = mapped_column(index=True)
    body: Mapped[str] = mapped_column(Text)
    citations: Mapped[list[Any]] = mapped_column(JSON, default=list)
    verdict: Mapped[str] = mapped_column(String(32))
