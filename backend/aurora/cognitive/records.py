"""Collect graded records (correct/incorrect, optional stated confidence) from real stored rows only.

Sources: eval_bench items from NON-simulated runs (verdict passed/failed; confidence only when the answer text states
"confidence: x") and collab feedback with an explicit `correctness` judgement (confidence from the roster invocation
output when the feedback targets an agent run or an eval item). Simulated/fallback-model outputs are excluded: they are
never capability evidence."""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..agent_roster.models import RosterInvocation
from ..collab.models import CollabFeedback
from ..eval_bench.models import EvalBenchItem, EvalBenchRun

SCAN_CAP = 20_000
_CONF_RE = re.compile(r"confidence\s*[:=]\s*(\d+(?:\.\d+)?)\s*(%?)", re.IGNORECASE)


@dataclass
class Graded:
    area: str
    source: str  # eval_bench | collab_feedback
    correct: bool
    confidence: float | None


@dataclass
class Collected:
    graded: list[Graded] = field(default_factory=list)
    simulated_excluded: int = 0
    sources: list[str] = field(default_factory=list)


def parse_confidence(value: Any) -> float | None:
    """A stated confidence in [0, 1]; anything else (missing, out of range, non-numeric) is None."""
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value) if 0.0 <= value <= 1.0 else None
    if isinstance(value, str):
        m = _CONF_RE.search(value)
        if m:
            v = float(m.group(1)) / (100.0 if m.group(2) else 1.0)
            return v if 0.0 <= v <= 1.0 else None
    return None


def _uuid(s: str) -> uuid.UUID | None:
    try:
        return uuid.UUID(s)
    except ValueError:
        return None


def collect(db: Session, tenant_id: uuid.UUID) -> Collected:
    out = Collected()
    runs = {r.id: r for r in db.execute(select(EvalBenchRun).where(EvalBenchRun.tenant_id == tenant_id)).scalars()}
    items = list(db.execute(select(EvalBenchItem).where(
        EvalBenchItem.tenant_id == tenant_id, EvalBenchItem.verdict.in_(("passed", "failed")))
        .order_by(EvalBenchItem.created_at.desc()).limit(SCAN_CAP)).scalars())
    by_id = {i.id: i for i in items}
    fb = list(db.execute(select(CollabFeedback).where(
        CollabFeedback.tenant_id == tenant_id, CollabFeedback.correctness.is_not(None))
        .order_by(CollabFeedback.created_at.desc()).limit(SCAN_CAP)).scalars())
    judged_items = {f.target_id for f in fb if f.target_type == "eval_item"}
    if items:
        out.sources.append("eval_bench")
    for it in items:
        run = runs.get(it.run_id)
        if run is None:
            continue
        if run.simulated:
            out.simulated_excluded += 1
            continue
        if str(it.id) in judged_items:  # the human judgement below supersedes the automatic verdict
            continue
        area = str((run.plan.get(it.suite_key) or {}).get("category") or it.suite_key)
        out.graded.append(Graded(area, "eval_bench", it.verdict == "passed", parse_confidence(it.actual)))
    if fb:
        out.sources.append("collab_feedback")
    for f in fb:
        conf: float | None = None
        area = f.target_type
        sim = False
        tid = _uuid(f.target_id)
        if f.target_type == "agent_run" and tid is not None:
            inv = db.execute(select(RosterInvocation).where(
                RosterInvocation.tenant_id == tenant_id, RosterInvocation.run_id == tid)
                .order_by(RosterInvocation.created_at).limit(1)).scalar_one_or_none()
            if inv is not None:
                area, sim = inv.agent_key, inv.simulated
                conf = parse_confidence((inv.output or {}).get("confidence"))
        elif f.target_type == "eval_item" and tid is not None:
            eit = by_id.get(tid) or db.execute(select(EvalBenchItem).where(
                EvalBenchItem.tenant_id == tenant_id, EvalBenchItem.id == tid)).scalar_one_or_none()
            run = runs.get(eit.run_id) if eit is not None else None
            if eit is not None and run is not None:
                sim = run.simulated
                area = str((run.plan.get(eit.suite_key) or {}).get("category") or eit.suite_key)
                conf = parse_confidence(eit.actual)
        if sim:
            out.simulated_excluded += 1
            continue
        out.graded.append(Graded(area, "collab_feedback", bool(f.correctness), conf))
    return out
