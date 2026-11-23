"""Tenant-scoped custom roles. Built-in roles live in code (contracts.rbac), never in the DB."""

from __future__ import annotations

from typing import Any

from sqlalchemy import JSON, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from ..db import Base, IdMixin, TenantMixin, TimestampMixin


class Role(Base, IdMixin, TenantMixin, TimestampMixin):
    __tablename__ = "rbac_role"
    __table_args__ = (UniqueConstraint("tenant_id", "name", name="uq_rbac_role_tenant_name"),)

    name: Mapped[str] = mapped_column(index=True)
    description: Mapped[str] = mapped_column(default="")
    permissions: Mapped[list[Any]] = mapped_column(type_=JSON, default=list)
