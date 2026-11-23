"""robotics tables (tenant-scoped, Postgres-portable)."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import JSON, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from ..db import Base, IdMixin, TenantMixin, TimestampMixin


class RoboticsProfile(IdMixin, TimestampMixin, TenantMixin, Base):
    __tablename__ = "robotics_profile"

    name: Mapped[str] = mapped_column(String(120))
    adapter: Mapped[str] = mapped_column(String(60))
    limits: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    description: Mapped[str] = mapped_column(Text, default="")
    created_by: Mapped[uuid.UUID] = mapped_column(index=True)


class RoboticsDevice(IdMixin, TimestampMixin, TenantMixin, Base):
    __tablename__ = "robotics_device"

    name: Mapped[str] = mapped_column(String(120))
    adapter: Mapped[str] = mapped_column(String(60))
    profile_id: Mapped[uuid.UUID | None] = mapped_column(default=None, index=True)
    connection: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    state: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    created_by: Mapped[uuid.UUID] = mapped_column(index=True)


class RoboticsCommand(IdMixin, TimestampMixin, TenantMixin, Base):
    __tablename__ = "robotics_command"

    device_id: Mapped[uuid.UUID] = mapped_column(index=True)
    action: Mapped[str] = mapped_column(String(60))
    params: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(String(24), index=True)
    approval_id: Mapped[uuid.UUID | None] = mapped_column(default=None, index=True)
    simulated: Mapped[bool] = mapped_column(default=True)
    result: Mapped[dict[str, Any] | None] = mapped_column(JSON, default=None)
    error: Mapped[str | None] = mapped_column(Text, default=None)
    issued_by: Mapped[uuid.UUID] = mapped_column(index=True)
