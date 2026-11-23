"""Object metadata. Blob bytes live in the configured backend under `<tenant>/<namespace>/<id>/<name>`."""

from __future__ import annotations

import uuid

from sqlalchemy import Index
from sqlalchemy.orm import Mapped, mapped_column

from ..db import Base, IdMixin, TenantMixin, TimestampMixin


class StoredObject(IdMixin, TimestampMixin, TenantMixin, Base):
    __tablename__ = "object_storage_object"

    namespace: Mapped[str] = mapped_column()
    name: Mapped[str] = mapped_column()
    key: Mapped[str] = mapped_column(unique=True)
    size: Mapped[int] = mapped_column()
    sha256: Mapped[str] = mapped_column()
    content_type: Mapped[str] = mapped_column(default="application/octet-stream")
    backend: Mapped[str] = mapped_column(default="local")
    created_by: Mapped[uuid.UUID | None] = mapped_column(default=None)

    __table_args__ = (Index("ix_object_storage_object_ns", "tenant_id", "namespace", "created_at"),)
