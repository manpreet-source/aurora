"""agent_graph tables (Postgres-portable: UUID ids, tenant mixin, JSON columns)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Index, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from ..db import Base, IdMixin, TenantMixin, TimestampMixin


class AgentGraphWorkflow(IdMixin, TimestampMixin, TenantMixin, Base):
    __tablename__ = "agent_graph_workflow"

    created_by: Mapped[uuid.UUID] = mapped_column(index=True)
    task_id: Mapped[uuid.UUID | None] = mapped_column(default=None, index=True)
    goal: Mapped[str] = mapped_column()
    status: Mapped[str] = mapped_column(default="queued", index=True)
    phase: Mapped[str] = mapped_column(default="plan")
    step_count: Mapped[int] = mapped_column(default=0)
    max_steps: Mapped[int] = mapped_column(default=20)
    config: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)  # agents, limits, require_plan_approval, ...
    plan: Mapped[list[Any] | None] = mapped_column(JSON, default=None)
    result: Mapped[dict[str, Any] | None] = mapped_column(JSON, default=None)
    error: Mapped[str | None] = mapped_column(default=None)
    pending_approval_id: Mapped[uuid.UUID | None] = mapped_column(default=None)
    simulated: Mapped[bool] = mapped_column(default=False)
    checkpoint_count: Mapped[int] = mapped_column(default=0)
    finished_at: Mapped[datetime | None] = mapped_column(default=None)


class AgentGraphCheckpoint(IdMixin, TimestampMixin, TenantMixin, Base):
    """One row per executed graph node. `state` is the full LangGraph state (internal); `state_summary` is bounded."""

    __tablename__ = "agent_graph_checkpoint"
    __table_args__ = (UniqueConstraint("workflow_id", "seq", name="uq_agent_graph_checkpoint_seq"),
                      Index("ix_agent_graph_checkpoint_wf", "tenant_id", "workflow_id"))

    workflow_id: Mapped[uuid.UUID] = mapped_column()
    seq: Mapped[int] = mapped_column()
    phase: Mapped[str] = mapped_column()
    node: Mapped[str] = mapped_column()
    state_summary: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    state: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
