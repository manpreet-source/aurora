"""Read-only collectors over stored records. Other modules' tables are located through the shared SQLAlchemy metadata
(no cross-module model imports); a missing table means that source is reported as unavailable, never as zeros-as-fact."""

from __future__ import annotations

import uuid
from collections import Counter
from datetime import datetime
from typing import Any

from sqlalchemy import Integer, Table, and_, cast, func, or_, select
from sqlalchemy.orm import Session

from ..db import Base

LEARNING_KIND_PREFIXES = ("learning.", "eval.")
MAX_REFS = 50
FAILED_STATUSES = ("failed", "dead_letter", "timed_out")


def find_table(names: tuple[str, ...], required: tuple[str, ...]) -> Table | None:
    """First registered table among `names` that has all `required` columns."""
    for n in names:
        t = Base.metadata.tables.get(n)
        if t is not None and all(c in t.c for c in required) and "tenant_id" in t.c:
            return t
    return None


def _clean(text: Any, limit: int = 160) -> str:
    return " ".join(str(text).split())[:limit]


def collect_jobs(db: Session, tenant_id: uuid.UUID, start: datetime, end: datetime) -> dict[str, Any]:
    t = find_table(("tasks_task",), ("kind", "status", "created_at", "result"))
    if t is None:
        return {"available": False, "jobs_run": 0, "jobs_failed": 0, "sources_processed": 0, "task_ids": [], "by_kind": {}}
    kinds = [t.c.kind.like(f"{p}%") for p in LEARNING_KIND_PREFIXES]
    rows = db.execute(select(t.c.id, t.c.kind, t.c.status, t.c.result).where(
        and_(t.c.tenant_id == tenant_id, t.c.created_at >= start, t.c.created_at < end, or_(*kinds)))
        .order_by(t.c.created_at, t.c.id)).all()
    sources = 0
    by_kind: Counter[str] = Counter()
    for r in rows:
        by_kind[r.kind] += 1
        res = r.result if isinstance(r.result, dict) else {}
        v = res.get("sources_processed")
        if isinstance(v, int) and not isinstance(v, bool) and v > 0:
            sources += v
    return {"available": True, "jobs_run": len(rows), "jobs_failed": sum(1 for r in rows if r.status in FAILED_STATUSES),
            "sources_processed": sources, "task_ids": [str(r.id) for r in rows], "by_kind": dict(by_kind)}


def collect_validation(db: Session, tenant_id: uuid.UUID, start: datetime, end: datetime) -> dict[str, Any]:
    t = find_table(("learning_validation_candidate", "learning_validation_candidates"), ("status", "reasons", "created_at"))
    if t is None:
        return {"available": False, "created": 0, "rejected": 0, "reasons": [], "distinct_sources": 0, "refs": []}
    rows = db.execute(select(t.c.id, t.c.status, t.c.reasons, *([t.c.source_ref] if "source_ref" in t.c else []))
                      .where(and_(t.c.tenant_id == tenant_id, t.c.created_at >= start, t.c.created_at < end))
                      .order_by(t.c.created_at, t.c.id)).all()
    reasons: Counter[str] = Counter()
    for r in rows:
        if r.status == "rejected" and isinstance(r.reasons, list):
            reasons.update(_clean(x) for x in r.reasons if str(x).strip())
    srcs = {r.source_ref for r in rows if getattr(r, "source_ref", None)}
    return {"available": True, "created": sum(1 for r in rows if r.status == "accepted"),
            "rejected": sum(1 for r in rows if r.status == "rejected"),
            "reasons": [{"reason": k, "count": v} for k, v in reasons.most_common(5)],
            "distinct_sources": len(srcs), "refs": [str(r.id) for r in rows]}


def collect_evals(db: Session, tenant_id: uuid.UUID, start: datetime, end: datetime) -> dict[str, Any]:
    """Per-suite scores are recomputed from the stored item verdicts of completed runs (score = passed / (passed + failed);
    items that errored or were skipped are not executed and never count). Suites with nothing executed are omitted."""
    t = find_table(("eval_bench_run", "eval_bench_runs"), ("state", "created_at"))
    it = find_table(("eval_bench_item",), ("run_id", "suite_key", "verdict"))
    if t is None or it is None:
        return {"available": False, "runs": 0, "latest_scores": [], "refs": []}
    sim = [t.c.simulated] if "simulated" in t.c else []
    rows = db.execute(select(t.c.id, t.c.state, *sim).where(
        and_(t.c.tenant_id == tenant_id, t.c.created_at >= start, t.c.created_at < end))
        .order_by(t.c.created_at, t.c.id)).all()
    done_ids = [r.id for r in rows if r.state in ("completed", "succeeded", "done")]
    counts: dict[tuple[Any, str], list[int]] = {}
    if done_ids:
        for run_id, suite, verdict, n in db.execute(
                select(it.c.run_id, it.c.suite_key, it.c.verdict, func.count()).where(
                    and_(it.c.tenant_id == tenant_id, it.c.run_id.in_(done_ids), it.c.verdict.in_(("passed", "failed"))))
                .group_by(it.c.run_id, it.c.suite_key, it.c.verdict)).all():
            c = counts.setdefault((run_id, suite), [0, 0])
            c[0 if verdict == "passed" else 1] += int(n)
    latest: dict[str, dict[str, Any]] = {}
    for r in rows:  # ascending: later runs overwrite earlier ones
        for (run_id, suite), (passed, failed) in counts.items():
            if run_id == r.id and passed + failed > 0:
                latest[suite] = {"suite": suite, "score": passed / (passed + failed), "run_id": str(r.id),
                                 "simulated": bool(getattr(r, "simulated", False))}
    return {"available": True, "runs": len(rows), "latest_scores": sorted(latest.values(), key=lambda x: x["suite"]),
            "refs": [str(r.id) for r in rows]}


def collect_usage(db: Session, tenant_id: uuid.UUID, start: datetime, end: datetime,
                  task_ids: list[str]) -> dict[str, Any]:
    """Gateway usage attributed to the period's learning/eval tasks (task_id link), not all tenant spend."""
    t = find_table(("gateway_usage",), ("cost_usd", "prompt_tokens", "completion_tokens", "task_id", "created_at"))
    if t is None or not task_ids:
        return {"available": t is not None, "cost_usd": 0.0, "tokens": 0, "simulated": 0, "calls": 0}
    ids = [uuid.UUID(i) for i in task_ids]
    sim = func.sum(cast(t.c.simulated, Integer)) if "simulated" in t.c else func.sum(0)
    row = db.execute(select(func.count(), func.coalesce(func.sum(t.c.cost_usd), 0.0),
                            func.coalesce(func.sum(t.c.prompt_tokens + t.c.completion_tokens), 0),
                            func.coalesce(sim, 0)).where(
        and_(t.c.tenant_id == tenant_id, t.c.created_at >= start, t.c.created_at < end, t.c.task_id.in_(ids)))).one()
    return {"available": True, "calls": int(row[0]), "cost_usd": round(float(row[1]), 6), "tokens": int(row[2]),
            "simulated": int(row[3])}

