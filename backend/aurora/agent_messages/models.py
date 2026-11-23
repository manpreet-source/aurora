"""agent_messages tables (Postgres-portable: UUID ids, tenant mixin, JSON columns)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Index
from sqlalchemy.orm import Mapped, mapped_column

from ..db import Base, IdMixin, TenantMixin, TimestampMixin


class AgentRunRow(IdMixin, TimestampMixin, TenantMixin, Base):
    __tablename__ = "agent_messages_run"

    goal: Mapped[str] = mapped_column()
    entry_agent: Mapped[str] = mapped_column(index=True)
    status: Mapped[str] = mapped_column(default="pending", index=True)
    limits: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    steps: Mapped[int] = mapped_column(default=0)
    tool_calls: Mapped[int] = mapped_column(default=0)
    messages: Mapped[int] = mapped_column(default=0)
    max_depth_seen: Mapped[int] = mapped_column(default=0)
    failures: Mapped[int] = mapped_column(default=0)
    workflow_id: Mapped[uuid.UUID | None] = mapped_column(default=None)
    task_id: Mapped[uuid.UUID | None] = mapped_column(default=None)
    error: Mapped[str | None] = mapped_column(default=None)
    result: Mapped[dict[str, Any] | None] = mapped_column(JSON, default=None)
    simulated: Mapped[bool] = mapped_column(default=False)
    created_by: Mapped[uuid.UUID] = mapped_column()
    finished_at: Mapped[datetime | None] = mapped_column(default=None)


class AgentMessageRow(IdMixin, TimestampMixin, TenantMixin, Base):
    __tablename__ = "agent_messages_message"

    run_id: Mapped[uuid.UUID] = mapped_column(index=True)
    seq: Mapped[int] = mapped_column()
    type: Mapped[str] = mapped_column()
    sender: Mapped[str] = mapped_column()
    recipient: Mapped[str] = mapped_column()
    content: Mapped[str] = mapped_column(default="")
    payload: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    parent_message_id: Mapped[uuid.UUID | None] = mapped_column(default=None)
    depth: Mapped[int] = mapped_column(default=0)
    scan_verdict: Mapped[str | None] = mapped_column(default=None)

    __table_args__ = (Index("ix_agent_messages_message_run_seq", "run_id", "seq"),)


class AgentEdgeRow(IdMixin, TimestampMixin, TenantMixin, Base):
    __tablename__ = "agent_messages_edge"

    run_id: Mapped[uuid.UUID] = mapped_column(index=True)
    from_agent: Mapped[str] = mapped_column()
    to_agent: Mapped[str] = mapped_column()
    depth: Mapped[int] = mapped_column(default=1)
    message_id: Mapped[uuid.UUID | None] = mapped_column(default=None)
    status: Mapped[str] = mapped_column(default="delegated")


class AgentConflictRow(IdMixin, TimestampMixin, TenantMixin, Base):
    __tablename__ = "agent_messages_conflict"

    run_id: Mapped[uuid.UUID] = mapped_column(index=True)
    topic: Mapped[str] = mapped_column()
    agents: Mapped[list[Any]] = mapped_column(JSON, default=list)
    outputs: Mapped[list[Any]] = mapped_column(JSON, default=list)
    status: Mapped[str] = mapped_column(default="open")
    resolution: Mapped[str | None] = mapped_column(default=None)
    chosen_agent: Mapped[str | None] = mapped_column(default=None)
    review_item_id: Mapped[uuid.UUID | None] = mapped_column(default=None)
    resolved_by: Mapped[uuid.UUID | None] = mapped_column(default=None)
