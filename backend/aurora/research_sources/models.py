"""research_sources tables: a tenant-scoped query log (provenance of what was asked, never the fetched content)."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import JSON
from sqlalchemy.orm import Mapped, mapped_column

from ..db import Base, IdMixin, TenantMixin, TimestampMixin


class SourceQuery(IdMixin, TimestampMixin, TenantMixin, Base):
    __tablename__ = "research_source_query"

    user_id: Mapped[uuid.UUID] = mapped_column(index=True)
    kind: Mapped[str] = mapped_column()  # search | lookup
    query: Mapped[str] = mapped_column()
    sources: Mapped[list[Any]] = mapped_column(JSON, default=list)
    result_count: Mapped[int] = mapped_column(default=0)
    statuses: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)  # source -> status value
