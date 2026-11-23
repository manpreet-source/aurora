"""Observable cognitive functions. Every number comes from stored records or a labelled heuristic; no raw reasoning."""

from __future__ import annotations

import re
import uuid
from collections import defaultdict
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..agent_messages.models import AgentMessageRow, AgentRunRow
from ..audit import service as audit
from ..clock import utcnow
from ..contracts.cognitive import (
    CalibrationOut,
    CapabilityAssessment,
    KnowledgeLimitIn,
    KnowledgeLimitOut,
    RecognisedError,
    ResearchEntryCreate,
    ResearchEntryOut,
    SelfAssessmentOut,
    TraceSummaryIn,
    TraceSummaryOut,
    UncertaintyIn,
    UncertaintyOut,
)
from ..contracts.common import AuthContext
from ..errors import AppError, NotFound, ValidationFailed
from ..eval_bench.models import EvalBenchItem, EvalBenchRun
from ..tasks.models import TasksStep, TasksTask
from ..tools.models import ToolExecution
from . import calibration, records
from .models import CognitiveResearchEntry

# ---------------------------------------------------------------- calibration / self-assessment


def calibration_report(db: Session, ctx: AuthContext, min_samples: int = calibration.DEFAULT_MIN_SAMPLES) -> CalibrationOut:
    col = records.collect(db, ctx.tenant_id)
    pairs = [(g.confidence, g.correct) for g in col.graded if g.confidence is not None]
    bins = calibration.reliability_bins(pairs)
    enough = len(pairs) >= min_samples
    src = {"eval_items": sum(1 for g in col.graded if g.confidence is not None and g.source == "eval_bench"),
           "feedback": sum(1 for g in col.graded if g.confidence is not None and g.source == "collab_feedback")}
    if not pairs:
        note = ("no graded records with a stated confidence yet (agents and eval answers must state a confidence and be "
                "graded by a benchmark or a human before calibration can be measured)")
    elif not enough:
        note = f"only {len(pairs)} graded record(s); ECE and Brier need at least {min_samples}"
    else:
        note = "ECE/Brier over non-simulated graded records with a stated confidence"
    if col.simulated_excluded:
        note += f"; {col.simulated_excluded} simulated-model record(s) excluded"
    return CalibrationOut(n=len(pairs), ece=calibration.ece(bins, len(pairs)) if enough else None,
                          brier=calibration.brier(pairs) if enough else None, bins=bins, min_samples=min_samples,
                          sources=src, note=note)


def self_assessment(db: Session, ctx: AuthContext) -> SelfAssessmentOut:
    col = records.collect(db, ctx.tenant_id)
    groups: dict[tuple[str, str], list[records.Graded]] = defaultdict(list)
    for g in col.graded:
        groups[(g.source, g.area)].append(g)
    out: list[CapabilityAssessment] = []
    for (source, area), gs in sorted(groups.items()):
        acc = sum(1 for g in gs if g.correct) / len(gs)
        confd = [g for g in gs if g.confidence is not None]
        confs = [g.confidence for g in confd if g.confidence is not None]
        avg = (sum(confs) / len(confs)) if confs else None
        # gap compares confidence and accuracy over the SAME (confident) subset
        acc_conf = (sum(1 for g in confd if g.correct) / len(confd)) if confd else None
        out.append(CapabilityAssessment(area=area, evidence_count=len(gs), accuracy=acc, avg_confidence=avg,
                                        calibration_gap=(avg - acc_conf) if avg is not None and acc_conf is not None else None, source=source))
    limits: list[str] = []
    if not out:
        limits.append("no graded evidence exists yet (no non-simulated benchmark items or human correctness feedback)")
    if col.simulated_excluded:
        limits.append(f"{col.simulated_excluded} record(s) from simulated/fallback models were excluded: they are not "
                      "capability evidence")
    if out and not any(a.avg_confidence is not None for a in out):
        limits.append("no record carries a stated confidence, so calibration gaps cannot be computed")
    if out and any(a.evidence_count < calibration.DEFAULT_MIN_SAMPLES for a in out):
        limits.append(f"some areas have fewer than {calibration.DEFAULT_MIN_SAMPLES} graded records: accuracy is noisy")
    return SelfAssessmentOut(generated_at=utcnow(), assessments=out, limits=limits, data_sources=sorted(col.sources),
                             empty=not out)


# ---------------------------------------------------------------- uncertainty (heuristic)

_HEDGES = ("might", "maybe", "perhaps", "possibly", "probably", "likely", "unclear", "not sure", "i think", "i guess",
           "could be", "may be", "uncertain", "approximately", "roughly", "it seems", "appears to", "unsure", "i believe")
_TOKEN = re.compile(r"[a-z0-9]+")


def _tokens(s: str) -> set[str]:
    return set(_TOKEN.findall(s.lower()))


def _jaccard(a: set[str], b: set[str]) -> float:
    return len(a & b) / len(a | b) if (a | b) else 1.0


def _existing_evidence(db: Session, ctx: AuthContext, ids: list[str]) -> int:
    uids: list[uuid.UUID] = []
    for i in ids:
        try:
            uids.append(uuid.UUID(i))
        except ValueError:
            continue
    if not uids:
        return 0
    from ..documents.models import DocumentsChunk, DocumentsDocument
    from ..memory.models import MemoryRecord
    found: set[uuid.UUID] = set()
    for model in (MemoryRecord, DocumentsDocument, DocumentsChunk):
        found |= set(db.execute(select(model.id).where(model.tenant_id == ctx.tenant_id, model.id.in_(uids))).scalars())
    return len(found)


def estimate_uncertainty(db: Session, ctx: AuthContext, body: UncertaintyIn) -> UncertaintyOut:
    """Heuristic only: mean of (1 - sample agreement), (1 - evidence coverage), hedging density. Not a probability."""
    sig: dict[str, float | None] = {"sample_agreement": None, "evidence_coverage": None, "hedging": None}
    parts: list[float] = []
    if body.samples:
        a = _tokens(body.answer)
        agreement = sum(_jaccard(a, _tokens(s)) for s in body.samples) / len(body.samples)
        sig["sample_agreement"] = agreement
        parts.append(1.0 - agreement)
    if body.evidence_ids:
        coverage = _existing_evidence(db, ctx, body.evidence_ids) / len(body.evidence_ids)
        sig["evidence_coverage"] = coverage
        parts.append(1.0 - coverage)
    text = body.answer.lower()
    hedges = sum(text.count(h) for h in _HEDGES)
    sentences = max(1, len(re.findall(r"[.!?]+", body.answer)) or 1)
    hedging = min(1.0, hedges / sentences)
    sig["hedging"] = hedging
    parts.append(hedging)
    unc = sum(parts) / len(parts)
    cal = calibration_report(db, ctx)
    used = [k for k, v in sig.items() if v is not None]
    return UncertaintyOut(
        uncertainty=round(unc, 4), method="heuristic-v1: sample agreement + evidence coverage + hedging", signals=sig,
        calibrated=False, calibration_n=cal.n,
        explanation=("Heuristic score from " + ", ".join(used) + ". It is NOT a calibrated probability: the signals were "
                     f"not fitted against graded outcomes ({cal.n} graded record(s) with stated confidence exist). "
                     "Missing signals (None) were not used."))


# ---------------------------------------------------------------- knowledge limits

_STOP = frozenset("the a an and or of to in on for with is are was were be what how why who when where which that this "  # noqa: SIM905
                  "it as at by from about do does did can could would should me my our your you i we they their".split())
STRONG = 0.5
HIT_FLOOR = 0.05


def knowledge_limits(db: Session, ctx: AuthContext, body: KnowledgeLimitIn) -> KnowledgeLimitOut:
    from ..contracts.documents import DocSearchIn
    from ..contracts.memory import SearchIn
    from ..documents import service as docs
    from ..memory import service as memory
    gaps: list[str] = []
    sources: list[dict[str, Any]] = []
    texts: list[str] = []
    scores: list[float] = []
    mem_hits = doc_hits = 0
    available = 0
    try:
        for h in memory.search(db, ctx, SearchIn(query=body.query, k=8)):
            if h.score > HIT_FLOOR:
                mem_hits += 1
                scores.append(h.score)
                texts.append(h.record.content)
                sources.append({"type": "memory", "id": str(h.record.id), "score": h.score,
                                "verification": h.record.verification.value})
        available = 1
    except AppError as e:
        gaps.append(f"memory retrieval unavailable: {e.message}")
    try:
        for d in docs.search(db, ctx, DocSearchIn(query=body.query, k=8)):
            if d.score > HIT_FLOOR:
                doc_hits += 1
                scores.append(d.score)
                texts.append(d.chunk.text)
                sources.append({"type": "document", "id": str(d.citation.document_id), "title": d.citation.title,
                                "score": d.score})
        available += 1
    except AppError as e:
        gaps.append(f"document retrieval unavailable: {e.message}")
    sources.sort(key=lambda s: -float(s["score"]))
    best = max(scores) if scores else None
    if available == 0:
        verdict = "unknown"
    elif best is None:
        verdict = "not_covered"
    elif best >= STRONG and sum(1 for s in scores if s >= STRONG) >= 1:
        verdict = "covered"
    else:
        verdict = "partial"
    covered = set().union(*(_tokens(t) for t in texts)) if texts else set()
    missing = sorted(t for t in _tokens(body.query) if t not in _STOP and len(t) > 3 and t not in covered)
    if missing and verdict != "unknown":
        gaps.append("query terms absent from every retrieved source: " + ", ".join(missing))
    expl = {"covered": "At least one strong retrieval hit exists. This measures retrieval overlap, not correctness.",
            "partial": "Only weak retrieval hits exist; the knowledge base may not fully answer this.",
            "not_covered": "No memory or document hits for this query.",
            "unknown": "No retrieval backend was available, so coverage could not be assessed."}[verdict]
    return KnowledgeLimitOut(query=body.query, memory_hits=mem_hits, document_hits=doc_hits, best_score=best,
                             top_sources=sources[:5], verdict=verdict, gaps=gaps, explanation=expl)


# ---------------------------------------------------------------- trace summaries (never raw reasoning)

def trace_summary(db: Session, ctx: AuthContext, body: TraceSummaryIn) -> TraceSummaryOut:
    if (body.run_id is None) == (body.task_id is None):
        raise ValidationFailed("Provide exactly one of run_id or task_id")
    if body.run_id is not None:
        run = db.execute(select(AgentRunRow).where(AgentRunRow.id == body.run_id,
                                                   AgentRunRow.tenant_id == ctx.tenant_id)).scalar_one_or_none()
        if run is None:
            raise NotFound("Agent run not found")
        msgs = list(db.execute(select(AgentMessageRow).where(
            AgentMessageRow.run_id == run.id, AgentMessageRow.tenant_id == ctx.tenant_id)
            .order_by(AgentMessageRow.seq)).scalars())
        steps = [{"index": i, "actor": f"{m.sender}->{m.recipient}", "action": m.type,
                  "outcome": str(m.payload.get("status") or m.scan_verdict or "recorded")}
                 for i, m in enumerate(msgs)]
        summary = (f"Agent run {run.status}: entry agent '{run.entry_agent}', {len(msgs)} message(s), "
                   f"{run.tool_calls} tool call(s), {run.failures} failure(s), max delegation depth {run.max_depth_seen}."
                   + (" Simulated model." if run.simulated else ""))
        return TraceSummaryOut(source="agent_run", ref_id=run.id, steps=steps, summary=summary)
    task = db.execute(select(TasksTask).where(TasksTask.id == body.task_id,
                                              TasksTask.tenant_id == ctx.tenant_id)).scalar_one_or_none()
    if task is None:
        raise NotFound("Task not found")
    rows = list(db.execute(select(TasksStep).where(TasksStep.task_id == task.id, TasksStep.tenant_id == ctx.tenant_id)
                           .order_by(TasksStep.index)).scalars())
    steps = [{"index": s.index, "actor": "task_engine", "action": s.name, "outcome": s.status} for s in rows]
    summary = f"Task '{task.kind}' {task.status} after {len(rows)} recorded step(s), attempt {task.attempt}."
    return TraceSummaryOut(source="task", ref_id=task.id, steps=steps, summary=summary)


# ---------------------------------------------------------------- error recognition

_CATS = (("timeout", ("timeout", "timed out", "deadline")), ("permission_denied", ("denied", "forbidden", "permission")),
         ("blocked_by_policy", ("blocked", "policy", "ssrf", "approval")), ("unavailable", ("unavailable", "not loaded",
                                                                                              "connection")),
         ("validation", ("validation", "invalid", "schema")))


def _category(text: str, default: str) -> str:
    low = text.lower()
    for cat, keys in _CATS:
        if any(k in low for k in keys):
            return cat
    return default


def recognised_errors(db: Session, ctx: AuthContext, limit: int = 50) -> list[RecognisedError]:
    t = ctx.tenant_id
    out: list[RecognisedError] = []
    for r in db.execute(select(TasksTask).where(TasksTask.tenant_id == t, TasksTask.status == "failed")
                        .order_by(TasksTask.created_at.desc()).limit(limit)).scalars():
        d = (r.error or f"task {r.kind} failed")[:300]
        out.append(RecognisedError(id=f"task:{r.id}", source="task", ref_id=str(r.id), category=_category(d, "task_failure"),
                                   description=d, occurred_at=r.finished_at or r.created_at))
    bad = ("failed", "denied", "timeout", "blocked")
    for x in db.execute(select(ToolExecution).where(ToolExecution.tenant_id == t, ToolExecution.status.in_(bad))
                        .order_by(ToolExecution.created_at.desc()).limit(limit)).scalars():
        d = f"tool '{x.tool}' {x.status}" + (f": {x.error[:250]}" if x.error else "")
        out.append(RecognisedError(id=f"tool_execution:{x.id}", source="tool_execution", ref_id=str(x.id),
                                   category=_category(f"{x.status} {x.error or ''}", "tool_failure"), description=d,
                                   occurred_at=x.created_at))
    for a in db.execute(select(AgentRunRow).where(AgentRunRow.tenant_id == t, AgentRunRow.status.in_(("failed", "limit_exceeded")))
                        .order_by(AgentRunRow.created_at.desc()).limit(limit)).scalars():
        d = (a.error or f"agent run {a.status}")[:300]
        out.append(RecognisedError(id=f"agent_run:{a.id}", source="agent_run", ref_id=str(a.id),
                                   category="limit_exceeded" if a.status == "limit_exceeded" else _category(d, "agent_failure"),
                                   description=d, occurred_at=a.finished_at or a.created_at))
    runs = {r.id: r for r in db.execute(select(EvalBenchRun).where(EvalBenchRun.tenant_id == t)).scalars()}
    for i in db.execute(select(EvalBenchItem).where(EvalBenchItem.tenant_id == t, EvalBenchItem.verdict.in_(("failed", "error")))
                        .order_by(EvalBenchItem.created_at.desc()).limit(limit * 4)).scalars():
        run = runs.get(i.run_id)
        if run is None or run.simulated:  # simulated-model failures say nothing about real capability
            continue
        cat = "evaluation_error" if i.verdict == "error" else "incorrect_answer"
        out.append(RecognisedError(id=f"eval_item:{i.id}", source="eval_item", ref_id=str(i.id), category=cat,
                                   description=f"{i.suite_key}/{i.item_id}: {(i.detail or i.verdict)[:250]}",
                                   occurred_at=i.created_at))
    out.sort(key=lambda e: e.occurred_at, reverse=True)
    return out[:limit]


# ---------------------------------------------------------------- research registry

def entry_out(e: CognitiveResearchEntry) -> ResearchEntryOut:
    return ResearchEntryOut(id=e.id, title=e.title, area=e.area, summary=e.summary, references=list(e.references or []),
                            created_by=e.created_by, created_at=e.created_at)


def list_entries(db: Session, ctx: AuthContext, limit: int = 100) -> list[ResearchEntryOut]:
    rows = db.execute(select(CognitiveResearchEntry).where(CognitiveResearchEntry.tenant_id == ctx.tenant_id)
                      .order_by(CognitiveResearchEntry.created_at.desc(), CognitiveResearchEntry.id)
                      .limit(limit)).scalars()
    return [entry_out(e) for e in rows]


def create_entry(db: Session, ctx: AuthContext, body: ResearchEntryCreate) -> ResearchEntryOut:
    e = CognitiveResearchEntry(tenant_id=ctx.tenant_id, title=body.title, area=body.area, summary=body.summary,
                               references=body.references, created_by=ctx.user_id)
    db.add(e)
    db.flush()
    audit.record(db, ctx, "cognitive.registry.create", resource_type="cognitive_research_entry", resource_id=e.id,
                 details={"area": body.area, "title": body.title[:200]})
    db.flush()
    return entry_out(e)
