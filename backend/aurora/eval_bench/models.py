"""eval_bench tables (tenant-scoped, Postgres-portable)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import JSON, BigInteger, Boolean, Float, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from ..db import Base, IdMixin, TenantMixin, TimestampMixin


class EvalBenchRun(IdMixin, TimestampMixin, TenantMixin, Base):
    __tablename__ = "eval_bench_run"

    label: Mapped[str] = mapped_column(String(120), default="")
    state: Mapped[str] = mapped_column(String(16), index=True, default="queued")
    task_id: Mapped[uuid.UUID | None] = mapped_column(default=None, index=True)
    model_id: Mapped[uuid.UUID | None] = mapped_column(default=None)
    agent_key: Mapped[str | None] = mapped_column(String(120), default=None)
    model_label: Mapped[str | None] = mapped_column(String(200), default=None)
    simulated: Mapped[bool] = mapped_column(Boolean, default=False)
    plan: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)  # suite_key -> {category, version, total, item_ids}
    params: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    seed: Mapped[int] = mapped_column(BigInteger, default=0)
    created_by: Mapped[uuid.UUID] = mapped_column(index=True)
    finished_at: Mapped[datetime | None] = mapped_column(default=None)
    error: Mapped[str | None] = mapped_column(Text, default=None)


class EvalBenchItem(IdMixin, TimestampMixin, TenantMixin, Base):
    __tablename__ = "eval_bench_item"

    run_id: Mapped[uuid.UUID] = mapped_column(index=True)
    suite_key: Mapped[str] = mapped_column(String(120), index=True)
    item_id: Mapped[str] = mapped_column(String(200))
    verdict: Mapped[str] = mapped_column(String(16), index=True)
    expected: Mapped[Any] = mapped_column(JSON, default=None)
    actual: Mapped[str | None] = mapped_column(Text, default=None)
    detail: Mapped[str] = mapped_column(Text, default="")
    latency_ms: Mapped[float | None] = mapped_column(Float, default=None)
    tokens: Mapped[int | None] = mapped_column(Integer, default=None)


class EvalBenchBaseline(IdMixin, TimestampMixin, TenantMixin, Base):
    __tablename__ = "eval_bench_baseline"

    label: Mapped[str] = mapped_column(String(120))
    run_id: Mapped[uuid.UUID] = mapped_column(index=True)
    scores: Mapped[list[Any]] = mapped_column(JSON, default=list)  # frozen SuiteScore snapshot
    item_verdicts: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)  # suite_key -> {item_id: verdict}
    simulated: Mapped[bool] = mapped_column(Boolean, default=False)
    created_by: Mapped[uuid.UUID] = mapped_column(index=True)
