"""quantum tables (tenant-scoped, Postgres-portable)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import JSON, BigInteger, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from ..db import Base, IdMixin, TenantMixin, TimestampMixin, UTCDateTime


class QuantumCircuit(IdMixin, TimestampMixin, TenantMixin, Base):
    __tablename__ = "quantum_circuit"

    name: Mapped[str] = mapped_column(String(120))
    description: Mapped[str] = mapped_column(Text, default="")
    circuit: Mapped[dict[str, Any]] = mapped_column(JSON)
    created_by: Mapped[uuid.UUID] = mapped_column(index=True)


class QuantumJob(IdMixin, TimestampMixin, TenantMixin, Base):
    __tablename__ = "quantum_job"

    circuit_id: Mapped[uuid.UUID | None] = mapped_column(default=None, index=True)  # no FK: jobs outlive circuits
    circuit: Mapped[dict[str, Any]] = mapped_column(JSON)  # copy executed
    state: Mapped[str] = mapped_column(String(16), index=True, default="queued")
    backend: Mapped[str] = mapped_column(String(60), default="numpy_statevector")
    shots: Mapped[int] = mapped_column(Integer, default=1024)
    seed: Mapped[int] = mapped_column(BigInteger, default=0)
    return_statevector: Mapped[bool] = mapped_column(default=False)
    result: Mapped[dict[str, Any] | None] = mapped_column(JSON, default=None)
    error: Mapped[str | None] = mapped_column(Text, default=None)
    task_id: Mapped[uuid.UUID | None] = mapped_column(default=None, index=True)
    created_by: Mapped[uuid.UUID] = mapped_column(index=True)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime, default=None)
