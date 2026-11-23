"""learning_reports contract: daily/weekly/monthly intelligence reports from REAL data; honest empty state."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from enum import StrEnum
from typing import Any

from .common import RequestSchema, Schema


class Period(StrEnum):
    daily = "daily"
    weekly = "weekly"
    monthly = "monthly"


class LearningReportCreate(RequestSchema):
    period: Period
    anchor_date: date | None = None  # period ends at this date (default today UTC)


class MetricBlock(Schema):
    jobs_run: int
    jobs_failed: int
    sources_processed: int
    records_created: int
    records_rejected: int
    top_reject_reasons: list[dict[str, Any]]
    evaluations_run: int
    latest_scores: list[dict[str, Any]]  # [{suite, score, run_id}] from executed eval runs only
    cost_usd: float
    tokens: int
    simulated_requests: int


class LearningReportOut(Schema):
    id: uuid.UUID
    period: Period
    period_start: datetime
    period_end: datetime
    empty: bool  # True when nothing ran in the period: metrics are zeros and `summary` says so plainly
    summary: str
    metrics: MetricBlock
    sections: list[dict[str, Any]]  # [{title, markdown, record_refs}]
    created_by: uuid.UUID | None  # None = produced by a scheduled job
    created_at: datetime


class LearningReportListItem(Schema):
    id: uuid.UUID
    period: Period
    period_start: datetime
    period_end: datetime
    empty: bool
    created_at: datetime
