"""cognitive tables: the BCI / neural / cognitive-modelling research registry (literature and ideas only)."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import JSON, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from ..db import Base, IdMixin, TenantMixin, TimestampMixin


class CognitiveResearchEntry(IdMixin, TimestampMixin, TenantMixin, Base):
    __tablename__ = "cognitive_research_entry"

    title: Mapped[str] = mapped_column(String(200))
    area: Mapped[str] = mapped_column(String(32), index=True)
    summary: Mapped[str] = mapped_column(Text)
    references: Mapped[list[Any]] = mapped_column(JSON, default=list)
    created_by: Mapped[uuid.UUID] = mapped_column(index=True)
