"""Budget rows and the append-only usage ledger (both tenant-owned)."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import Index
from sqlalchemy.orm import Mapped, mapped_column

from ..db import Base, IdMixin, TenantMixin, TimestampMixin


class Budget(IdMixin, TimestampMixin, TenantMixin, Base):
    __tablename__ = "budgets_budget"

    scope: Mapped[str] = mapped_column()  # BudgetScope
    scope_id: Mapped[uuid.UUID | None] = mapped_column(default=None, index=True)
    period: Mapped[str] = mapped_column()  # BudgetPeriod
    max_tokens: Mapped[int | None] = mapped_column(default=None)
    max_cost_usd: Mapped[float | None] = mapped_column(default=None)
    max_seconds: Mapped[float | None] = mapped_column(default=None)
    hard_limit: Mapped[bool] = mapped_column(default=True)
    used_tokens: Mapped[int] = mapped_column(default=0)
    used_cost_usd: Mapped[float] = mapped_column(default=0.0)
    used_seconds: Mapped[float] = mapped_column(default=0.0)
    window_start: Mapped[datetime] = mapped_column()
    enabled: Mapped[bool] = mapped_column(default=True)

    __table_args__ = (Index("ix_budgets_budget_lookup", "tenant_id", "scope", "scope_id"),)


class UsageRecord(IdMixin, TenantMixin, Base):
    """One row per accounted usage event (ledger). Never updated."""

    __tablename__ = "budgets_usage"

    created_at: Mapped[datetime] = mapped_column(index=True)
    user_id: Mapped[uuid.UUID | None] = mapped_column(default=None, index=True)
    tokens: Mapped[int] = mapped_column(default=0)
    cost_usd: Mapped[float] = mapped_column(default=0.0)
    seconds: Mapped[float] = mapped_column(default=0.0)
    task_id: Mapped[uuid.UUID | None] = mapped_column(default=None)
    conversation_id: Mapped[uuid.UUID | None] = mapped_column(default=None)
