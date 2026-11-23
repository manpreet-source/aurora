"""Analytics schemas (additive to contracts; analytics routes are not in the generated route table)."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import Field

from aurora.contracts.common import Schema


class AnalyticsResult(Schema):
    dataset: Literal["usage", "tasks"]
    group_by: str
    since: datetime
    until: datetime
    columns: list[str]
    rows: list[dict[str, Any]]
    totals: dict[str, Any]
    notes: list[str] = Field(default_factory=list)  # e.g. truncation, simulated requests
