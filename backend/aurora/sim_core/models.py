"""sim_core tables (tenant-scoped, Postgres-portable). Runs keep their own copy of assumptions/parameters."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import JSON, BigInteger, Float, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from ..db import Base, IdMixin, TenantMixin, TimestampMixin


class SimScenario(IdMixin, TimestampMixin, TenantMixin, Base):
    __tablename__ = "sim_core_scenario"

    name: Mapped[str] = mapped_column(String(160))
    domain: Mapped[str] = mapped_column(String(60), index=True)
    parameters: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    assumptions: Mapped[str] = mapped_column(Text)
    validation_notes: Mapped[str] = mapped_column(Text)
    description: Mapped[str] = mapped_column(Text, default="")
    version: Mapped[int] = mapped_column(Integer, default=1)
    created_by: Mapped[uuid.UUID] = mapped_column(index=True)


class SimRun(IdMixin, TimestampMixin, TenantMixin, Base):
    __tablename__ = "sim_core_run"

    scenario_id: Mapped[uuid.UUID] = mapped_column(index=True)  # no FK: runs outlive a deleted scenario
    scenario_version: Mapped[int] = mapped_column(Integer, default=1)
    domain: Mapped[str] = mapped_column(String(60), index=True)
    state: Mapped[str] = mapped_column(String(16), index=True, default="queued")
    seed: Mapped[int] = mapped_column(BigInteger, default=0)
    parameters: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    summary: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    series: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    tables: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    result_hash: Mapped[str | None] = mapped_column(String(64), default=None)
    assumptions: Mapped[str] = mapped_column(Text, default="")
    validation_notes: Mapped[str] = mapped_column(Text, default="")
    duration_ms: Mapped[float | None] = mapped_column(Float, default=None)
    task_id: Mapped[uuid.UUID | None] = mapped_column(default=None, index=True)
    error: Mapped[str | None] = mapped_column(Text, default=None)
    created_by: Mapped[uuid.UUID] = mapped_column(index=True)
