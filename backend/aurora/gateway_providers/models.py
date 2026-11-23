"""ORM: one row per configured provider per tenant."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import Boolean, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from aurora.db import Base, IdMixin, TenantMixin, TimestampMixin


class ProviderRow(Base, IdMixin, TenantMixin, TimestampMixin):
    __tablename__ = "gateway_providers_provider"
    __table_args__ = (UniqueConstraint("tenant_id", "name", name="uq_gateway_provider_tenant_name"),)

    name: Mapped[str] = mapped_column(String(80))
    kind: Mapped[str] = mapped_column(String(32))
    base_url: Mapped[str | None] = mapped_column(String(500), default=None)
    api_key_encrypted: Mapped[str | None] = mapped_column(Text, default=None)  # Fernet token; never serialised
    default_model: Mapped[str | None] = mapped_column(String(200), default=None)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    status: Mapped[str] = mapped_column(String(16), default="unconfigured")
    status_detail: Mapped[str] = mapped_column(String(500), default="")
    last_checked_at: Mapped[datetime | None] = mapped_column(default=None)
    config: Mapped[dict[str, Any]] = mapped_column(default=dict)
