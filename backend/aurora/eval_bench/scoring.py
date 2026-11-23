"""Scores derived from stored item rows only (single source of truth)."""

from __future__ import annotations

import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..contracts.eval_bench import SuiteCategory, SuiteScore
from .models import EvalBenchItem, EvalBenchRun


def suite_scores(db: Session, run: EvalBenchRun) -> list[SuiteScore]:
    rows = db.execute(select(EvalBenchItem.suite_key, EvalBenchItem.verdict, func.count())
                      .where(EvalBenchItem.run_id == run.id, EvalBenchItem.tenant_id == run.tenant_id)
                      .group_by(EvalBenchItem.suite_key, EvalBenchItem.verdict)).all()
    counts: dict[str, dict[str, int]] = {}
    for key, verdict, n in rows:
        counts.setdefault(key, {})[verdict] = n
    out: list[SuiteScore] = []
    for key, meta in sorted(run.plan.items()):
        c = counts.get(key, {})
        passed, failed, errors = c.get("passed", 0), c.get("failed", 0), c.get("error", 0)
        executed = passed + failed
        out.append(SuiteScore(suite_key=key, category=SuiteCategory(meta["category"]), total=int(meta["total"]),
                              executed=executed, passed=passed, failed=failed, errors=errors,
                              score=(passed / executed) if executed else None, version=str(meta["version"])))
    return out


def overall(scores: list[SuiteScore]) -> float | None:
    vals = [s.score for s in scores if s.score is not None]
    return sum(vals) / len(vals) if vals else None


def verdict_map(db: Session, run_id: uuid.UUID, tenant_id: uuid.UUID) -> dict[str, dict[str, str]]:
    out: dict[str, dict[str, str]] = {}
    for suite_key, item_id, verdict in db.execute(
            select(EvalBenchItem.suite_key, EvalBenchItem.item_id, EvalBenchItem.verdict)
            .where(EvalBenchItem.run_id == run_id, EvalBenchItem.tenant_id == tenant_id)):
        out.setdefault(suite_key, {})[item_id] = verdict
    return out
