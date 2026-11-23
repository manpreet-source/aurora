"""Per-tenant settings row (one per tenant). Defaults live in contracts.system.TenantSettings, not in the DB."""

from __future__ import annotations

import uuid

from sqlalchemy import UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from aurora.db import Base, IdMixin, TenantMixin, TimestampMixin


class SystemSettings(IdMixin, TimestampMixin, TenantMixin, Base):
    __tablename__ = "system_settings"
    __table_args__ = (UniqueConstraint("tenant_id", name="uq_system_settings_tenant"),)

    default_model_id: Mapped[uuid.UUID | None] = mapped_column(default=None)
    chat_temperature: Mapped[float] = mapped_column(default=0.2)
    chat_max_tokens: Mapped[int] = mapped_column(default=1024)
    memory_default_retention_days: Mapped[int | None] = mapped_column(default=None)
    require_approval_for_high_risk: Mapped[bool] = mapped_column(default=True)
    allow_cloud_compute: Mapped[bool] = mapped_column(default=False)
