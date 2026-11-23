"""Per-tenant compute limits and the task lease ledger."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import Index
from sqlalchemy.orm import Mapped, mapped_column

from ..db import Base, IdMixin, TenantMixin, TimestampMixin


class ComputeLimitsRow(IdMixin, TimestampMixin, TenantMixin, Base):
    __tablename__ = "compute_limits"

    max_concurrent_tasks: Mapped[int] = mapped_column(default=2)
    max_cpu_percent: Mapped[float] = mapped_column(default=85.0)
    max_ram_percent: Mapped[float] = mapped_column(default=85.0)
    cloud_enabled: Mapped[bool] = mapped_column(default=False)
    cloud_requires_approval: Mapped[bool] = mapped_column(default=True)

    __table_args__ = (Index("uq_compute_limits_tenant", "tenant_id", unique=True),)


class ComputeLease(IdMixin, TenantMixin, Base):
    """A slot held by a running task. Active while `released_at IS NULL`."""

    __tablename__ = "compute_lease"

    owner: Mapped[str] = mapped_column(default="")  # e.g. "task:<id>"
    acquired_at: Mapped[datetime] = mapped_column()
    released_at: Mapped[datetime | None] = mapped_column(default=None)
