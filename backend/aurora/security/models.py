"""security tables."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Boolean, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from ..db import Base, IdMixin, TenantMixin, TimestampMixin


class SecurityPolicy(Base, IdMixin, TimestampMixin, TenantMixin):
    __tablename__ = "security_policy"
    __table_args__ = (UniqueConstraint("tenant_id", "name", name="uq_security_policy_name"),)

    name: Mapped[str] = mapped_column(String(80))
    action_pattern: Mapped[str] = mapped_column(String(160))
    risk_level: Mapped[str] = mapped_column(String(16))
    decision: Mapped[str] = mapped_column(String(24))
    description: Mapped[str] = mapped_column(Text, default="")
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    builtin: Mapped[bool] = mapped_column(Boolean, default=False)
    locked: Mapped[bool] = mapped_column(Boolean, default=False)  # safety floors: cannot be loosened/disabled


class SecurityApproval(Base, IdMixin, TimestampMixin, TenantMixin):
    __tablename__ = "security_approval"

    action: Mapped[str] = mapped_column(String(160))
    resource: Mapped[str | None] = mapped_column(String(500), default=None)
    risk_level: Mapped[str] = mapped_column(String(16))
    status: Mapped[str] = mapped_column(String(16), index=True, default="pending")
    requested_by: Mapped[uuid.UUID] = mapped_column(index=True)
    decided_by: Mapped[uuid.UUID | None] = mapped_column(default=None)
    decision_note: Mapped[str | None] = mapped_column(Text, default=None)
    context: Mapped[dict[str, Any]] = mapped_column(default=dict)  # secret-redacted copy, display only
    fingerprint: Mapped[str] = mapped_column(String(64), index=True)  # sha256(tenant,requester,action,resource,params)
    expires_at: Mapped[datetime] = mapped_column()
    decided_at: Mapped[datetime | None] = mapped_column(default=None)
    consumed_at: Mapped[datetime | None] = mapped_column(default=None)


class SecurityStop(Base, IdMixin, TimestampMixin, TenantMixin):
    """One row per tenant (unique)."""

    __tablename__ = "security_stop"
    __table_args__ = (UniqueConstraint("tenant_id", name="uq_security_stop_tenant"),)

    active: Mapped[bool] = mapped_column(Boolean, default=False)
    scope: Mapped[str | None] = mapped_column(String(16), default=None)
    reason: Mapped[str | None] = mapped_column(Text, default=None)
    engaged_by: Mapped[uuid.UUID | None] = mapped_column(default=None)
    engaged_at: Mapped[datetime | None] = mapped_column(default=None)


class SecurityFinding(Base, IdMixin, TimestampMixin, TenantMixin):
    """Scan result log. Stores rule names only, never the scanned text."""

    __tablename__ = "security_finding"

    source: Mapped[str] = mapped_column(String(40))
    verdict: Mapped[str] = mapped_column(String(16), index=True)
    rules: Mapped[list[str]] = mapped_column(JSON, default=list)
    severity: Mapped[str] = mapped_column(String(16))
    resource_ref: Mapped[str | None] = mapped_column(String(200), default=None)
    user_id: Mapped[uuid.UUID | None] = mapped_column(default=None)
