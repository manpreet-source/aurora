"""hf_integration tables."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import JSON
from sqlalchemy.orm import Mapped, mapped_column

from ..db import Base, IdMixin, TenantMixin, TimestampMixin


class HFDownloadPlan(IdMixin, TimestampMixin, TenantMixin, Base):
    """A PLAN to fetch a repo. Nothing is ever downloaded by this module; a future fetch needs a bound approval."""

    __tablename__ = "hf_download_plan"

    repo_id: Mapped[str] = mapped_column(index=True)
    revision: Mapped[str] = mapped_column(default="main")
    purpose: Mapped[str] = mapped_column(default="")
    status: Mapped[str] = mapped_column(default="planned")
    estimated_size_bytes: Mapped[int | None] = mapped_column(default=None)
    files: Mapped[list[Any]] = mapped_column(JSON, default=list)
    licence_warnings: Mapped[list[Any]] = mapped_column(JSON, default=list)
    approval_id: Mapped[uuid.UUID | None] = mapped_column(default=None)
    created_by: Mapped[uuid.UUID | None] = mapped_column(default=None)
