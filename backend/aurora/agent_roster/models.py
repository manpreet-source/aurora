"""One row per roster invocation (audit-grade record; raw input is NOT stored, only hash + length)."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import JSON, Index
from sqlalchemy.orm import Mapped, mapped_column

from ..db import Base, IdMixin, TenantMixin, TimestampMixin


class RosterInvocation(IdMixin, TimestampMixin, TenantMixin, Base):
    __tablename__ = "agent_roster_invocation"

    created_by: Mapped[uuid.UUID] = mapped_column(index=True)
    agent_key: Mapped[str] = mapped_column(index=True)
    run_id: Mapped[uuid.UUID] = mapped_column(index=True)
    status: Mapped[str] = mapped_column()
    input_sha256: Mapped[str] = mapped_column()
    input_chars: Mapped[int] = mapped_column(default=0)
    output: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    tool_calls: Mapped[int] = mapped_column(default=0)
    simulated: Mapped[bool] = mapped_column(default=False)
    provider_label: Mapped[str | None] = mapped_column(default=None)
    error: Mapped[str | None] = mapped_column(default=None)
    duration_ms: Mapped[float] = mapped_column(default=0.0)

    __table_args__ = (Index("ix_agent_roster_invocation_run", "tenant_id", "run_id"),)
