"""tools tables (Postgres-portable: UUID ids, tenant mixin, JSON)."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import JSON, Index, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from ..db import Base, IdMixin, TenantMixin, TimestampMixin


class ToolSetting(IdMixin, TimestampMixin, TenantMixin, Base):
    """Per-tenant operator overrides. Risk and approval are never stored: they derive from code + security policy."""

    __tablename__ = "tool_setting"
    name: Mapped[str] = mapped_column()
    enabled: Mapped[bool] = mapped_column(default=True)
    timeout_seconds: Mapped[float | None] = mapped_column(default=None)
    __table_args__ = (UniqueConstraint("tenant_id", "name", name="uq_tool_setting_name"),)


class ToolAllowlistEntry(IdMixin, TimestampMixin, TenantMixin, Base):
    __tablename__ = "tool_allowlist"
    agent_key: Mapped[str] = mapped_column()
    tools: Mapped[list[Any]] = mapped_column(JSON, default=list)
    __table_args__ = (UniqueConstraint("tenant_id", "agent_key", name="uq_tool_allowlist_agent"),)


class ToolExecution(IdMixin, TimestampMixin, TenantMixin, Base):
    __tablename__ = "tool_execution"
    tool: Mapped[str] = mapped_column(index=True)
    agent_key: Mapped[str | None] = mapped_column(default=None, index=True)
    run_id: Mapped[uuid.UUID | None] = mapped_column(default=None, index=True)
    status: Mapped[str] = mapped_column(index=True)
    args_hash: Mapped[str] = mapped_column()
    args_preview: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    output_preview: Mapped[str | None] = mapped_column(default=None)
    error: Mapped[str | None] = mapped_column(default=None)
    risk_level: Mapped[str] = mapped_column()
    duration_ms: Mapped[float] = mapped_column(default=0.0)
    created_by: Mapped[uuid.UUID] = mapped_column(index=True)
    __table_args__ = (Index("ix_tool_execution_tenant_created", "tenant_id", "created_at"),)
