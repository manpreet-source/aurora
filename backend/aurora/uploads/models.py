"""Upload metadata row. File bytes live on disk under <data_dir>/uploads/<tenant>/..., never under a web root."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import JSON, Index
from sqlalchemy.orm import Mapped, mapped_column

from ..db import Base, IdMixin, TenantMixin, TimestampMixin


class Upload(IdMixin, TimestampMixin, TenantMixin, Base):
    __tablename__ = "uploads_file"

    user_id: Mapped[uuid.UUID] = mapped_column(index=True)
    filename: Mapped[str] = mapped_column()
    content_type: Mapped[str] = mapped_column()
    size_bytes: Mapped[int] = mapped_column()
    sha256: Mapped[str] = mapped_column()
    purpose: Mapped[str] = mapped_column(default="chat_attachment")
    scan_verdict: Mapped[str] = mapped_column(default="clean")
    text_preview: Mapped[str | None] = mapped_column(default=None)
    storage_rel: Mapped[str] = mapped_column()  # relative to <data_dir>/uploads
    memory_record_ids: Mapped[list[Any]] = mapped_column(JSON, default=list)  # list[str]

    __table_args__ = (Index("ix_uploads_file_owner", "tenant_id", "user_id", "created_at"),)
