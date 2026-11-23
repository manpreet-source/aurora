"""Real metrics from stored gateway usage records. No records -> insufficient data, never invented numbers."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..contracts.evo_release import MonitorOut

THRESHOLDS: dict[str, float] = {
    "min_samples": 20.0, "max_error_rate_increase": 0.10, "max_latency_ratio": 1.5, "max_cost_ratio": 1.5,
}
BASELINE_WINDOW = timedelta(hours=24)


def window_metrics(db: Session, tenant_id: uuid.UUID, start: datetime, end: datetime | None) -> dict[str, float | None]:
    from ..gateway_routing.models import UsageRow

    stmt = select(UsageRow.ok, UsageRow.latency_ms, UsageRow.cost_usd).where(
        UsageRow.tenant_id == tenant_id, UsageRow.created_at >= start)
    if end is not None:
        stmt = stmt.where(UsageRow.created_at < end)
    rows = db.execute(stmt).all()
    n = len(rows)
    if n == 0:
        return {"samples": 0.0, "error_rate": None, "avg_latency_ms": None, "avg_cost_usd": None}
    return {"samples": float(n), "error_rate": sum(0.0 if r[0] else 1.0 for r in rows) / n,
            "avg_latency_ms": sum(r[1] for r in rows) / n, "avg_cost_usd": sum(r[2] for r in rows) / n}


def baseline_snapshot(db: Session, tenant_id: uuid.UUID, release_start: datetime) -> dict[str, float | None]:
    return window_metrics(db, tenant_id, release_start - BASELINE_WINDOW, release_start)


def evaluate(release_id: uuid.UUID, baseline: dict[str, float | None], current: dict[str, float | None]) -> MonitorOut:
    t = THRESHOLDS
    samples = int(current.get("samples") or 0)
    base_n = baseline.get("samples") or 0
    if samples < t["min_samples"] or base_n < t["min_samples"]:
        return MonitorOut(release_id=release_id, baseline_metrics=baseline, current_metrics=current, samples=samples,
                          regression_detected=None, thresholds=t, recommendation="insufficient_data")
    breach = False
    hold = False
    b_err, c_err = baseline["error_rate"] or 0.0, current["error_rate"] or 0.0
    if c_err - b_err > t["max_error_rate_increase"]:
        breach = True
    elif c_err - b_err > t["max_error_rate_increase"] / 2:
        hold = True
    for key, lim in (("avg_latency_ms", t["max_latency_ratio"]), ("avg_cost_usd", t["max_cost_ratio"])):
        b, c = baseline.get(key), current.get(key)
        if b and c is not None and b > 0 and c / b > lim:
            breach = True
    return MonitorOut(release_id=release_id, baseline_metrics=baseline, current_metrics=current, samples=samples,
                      regression_detected=breach, thresholds=t,
                      recommendation="rollback" if breach else ("hold" if hold else "continue"))
