"""research_reports tables (tenant-scoped, Postgres-portable)."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import JSON, String
from sqlalchemy.orm import Mapped, mapped_column

from ..db import Base, IdMixin, TenantMixin, TimestampMixin


class ResearchReport(IdMixin, TimestampMixin, TenantMixin, Base):
    __tablename__ = "research_report"

    project_id: Mapped[uuid.UUID] = mapped_column(index=True)
    title: Mapped[str] = mapped_column(String(300))
    status: Mapped[str] = mapped_column(String(24), index=True)
    sections: Mapped[list[Any]] = mapped_column(JSON, default=list)
    citation_check: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    generated_from: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    experiment_ids: Mapped[list[Any]] = mapped_column(JSON, default=list)
    simulation_run_ids: Mapped[list[Any]] = mapped_column(JSON, default=list)
    created_by: Mapped[uuid.UUID] = mapped_column(index=True)
