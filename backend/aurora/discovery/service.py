"""Discovery lifecycle. One stage per `run_next_stage` call (caller commits), resumable from the stage rows.

Honesty rules enforced here (and tested):
* a `measured_result` finding cannot be stored without evidence rows (ValueError -> stage failure);
* findings are never `verified` by this module (only a human can, in research_lab);
* a project concludes `concluded_with_evidence` only when a stored measured result links to a succeeded run;
* hypotheses are produced by a rule-based template (not an LLM) and labelled `aurora_generated`;
* simulations are models: findings/evidence say so and `simulated_components` lists every stand-in;
* reviewers must differ from the creator and be a human (no self-approval).
"""

from __future__ import annotations

import logging
import re
import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..audit import service as audit
from ..clock import utcnow
from ..collab import service as collab
from ..contracts.common import AuthContext
from ..contracts.discovery import (
    STAGE_ORDER,
    DiscoveryCreate,
    DiscoveryStage,
    DiscoveryStatus,
    GateDecisionIn,
    StageStatus,
)
from ..contracts.experiments import CompleteIn, ExperimentCreate
from ..contracts.research_lab import (
    EvidenceLink,
    HypothesisCreate,
    HypothesisOrigin,
    HypothesisStatusIn,
    NoteCreate,
    ProjectCreate,
    VerificationStatus,
)
from ..contracts.tasks import TaskCreate
from ..errors import AppError, Conflict, Forbidden, NotFound, Unavailable, ValidationFailed
from ..pagination import paginate
from ..research_lab import service as research
from ..tasks import service as tasks
from . import seams
from .models import DiscoveryFinding, DiscoveryProject, DiscoveryReport, DiscoveryStageRow

log = logging.getLogger("aurora.discovery")
TERMINAL = {DiscoveryStatus.concluded_with_evidence.value, DiscoveryStatus.concluded_inconclusive.value,
            DiscoveryStatus.failed.value, DiscoveryStatus.cancelled.value}
GENERATOR = "discovery.rule_based_generator"
FINDING_KINDS = {"published_claim", "aurora_hypothesis", "measured_result", "gap"}
_STOPWORDS = ("what which does with that this from have been into about their there when where whether would could "
              "should than then them they your more most some such only also very much many using used use how why "
              "are and the for not can its our")
_STOP = frozenset(re.split(r"\s+", _STOPWORDS))


def _audit(db: Session, ctx: AuthContext, action: str, rid: Any, outcome: str = "success", **details: Any) -> None:
    audit.record(db, ctx, action, resource_type="discovery", resource_id=str(rid), outcome=outcome, details=details)


# ------------------------------------------------------------------ project CRUD
def get_project(db: Session, ctx: AuthContext, did: uuid.UUID) -> DiscoveryProject:
    p = db.execute(select(DiscoveryProject).where(DiscoveryProject.id == did,
                                                  DiscoveryProject.tenant_id == ctx.tenant_id)).scalar_one_or_none()
    if p is None:
        raise NotFound("Discovery project not found")
    return p


def create_project(db: Session, ctx: AuthContext, body: DiscoveryCreate) -> DiscoveryProject:
    gates = [g.value for g in body.review_gates]
    p = DiscoveryProject(
        tenant_id=ctx.tenant_id, domain=body.domain, question=body.question, status=DiscoveryStatus.queued.value,
        review_gates=gates, source_names=list(body.source_names), max_papers=body.max_papers,
        simulation_scenario_id=body.simulation_scenario_id, experiment_executor=body.experiment_executor,
        experiment_ids=[], simulation_run_ids=[], simulated_components=[], state={}, created_by=ctx.user_id)
    db.add(p)
    db.flush()
    for s in STAGE_ORDER:
        db.add(DiscoveryStageRow(tenant_id=ctx.tenant_id, discovery_id=p.id, stage=s.value,
                                 status=StageStatus.pending.value, summary="", record_refs=[]))
    db.flush()
    _audit(db, ctx, "discovery.project.create", p.id, gates=gates, domain=body.domain[:80])
    return p


def submit_run(db: Session, ctx: AuthContext, engine: Any, p: DiscoveryProject) -> None:
    out = tasks.submit(db, ctx, TaskCreate(kind="discovery.run", title=f"Discovery: {p.domain}"[:200],
                                           input={"discovery_id": str(p.id)}), engine)
    p.task_id = out.id
    db.flush()
    db.commit()


def project_out(p: DiscoveryProject) -> dict[str, Any]:
    return {"id": p.id, "domain": p.domain, "question": p.question, "status": p.status,
            "current_stage": p.current_stage, "review_gates": list(p.review_gates), "project_id": p.research_project_id,
            "experiment_ids": [uuid.UUID(str(x)) for x in p.experiment_ids],
            "simulation_run_ids": [uuid.UUID(str(x)) for x in p.simulation_run_ids], "report_id": p.report_id,
            "task_id": p.task_id, "conclusion": p.conclusion, "simulated_components": list(p.simulated_components),
            "created_by": p.created_by, "created_at": p.created_at, "finished_at": p.finished_at}


def list_projects(db: Session, ctx: AuthContext, *, limit: int | None, cursor: str | None,
                  status: str | None) -> tuple[list[DiscoveryProject], str | None]:
    stmt = select(DiscoveryProject).where(DiscoveryProject.tenant_id == ctx.tenant_id)
    if status:
        stmt = stmt.where(DiscoveryProject.status == status)
    return paginate(db, stmt, DiscoveryProject, limit=limit, cursor=cursor)


def stage_rows(db: Session, ctx: AuthContext, did: uuid.UUID) -> list[DiscoveryStageRow]:
    get_project(db, ctx, did)
    rows = db.execute(select(DiscoveryStageRow).where(DiscoveryStageRow.discovery_id == did,
                                                      DiscoveryStageRow.tenant_id == ctx.tenant_id)).scalars().all()
    order = {s.value: i for i, s in enumerate(STAGE_ORDER)}
    return sorted(rows, key=lambda r: order[r.stage])


def stage_out(r: DiscoveryStageRow) -> dict[str, Any]:
    return {"stage": r.stage, "status": r.status, "summary": r.summary, "record_refs": list(r.record_refs),
            "started_at": r.started_at, "finished_at": r.finished_at}


def list_findings(db: Session, ctx: AuthContext, did: uuid.UUID) -> list[DiscoveryFinding]:
    get_project(db, ctx, did)
    return list(db.execute(select(DiscoveryFinding).where(
        DiscoveryFinding.discovery_id == did, DiscoveryFinding.tenant_id == ctx.tenant_id)
        .order_by(DiscoveryFinding.created_at, DiscoveryFinding.id)).scalars())


def finding_out(f: DiscoveryFinding) -> dict[str, Any]:
    return {"id": f.id, "discovery_id": f.discovery_id, "statement": f.statement, "kind": f.kind,
            "verification": f.verification, "evidence": list(f.evidence), "created_at": f.created_at}


# ------------------------------------------------------------------ gates / cancel
def decide_gate(db: Session, ctx: AuthContext, engine: Any, did: uuid.UUID, stage: str,
                body: GateDecisionIn) -> DiscoveryProject:
    p = get_project(db, ctx, did)
    try:
        st = DiscoveryStage(stage)
    except ValueError as exc:
        raise ValidationFailed(f"Unknown stage '{stage}'", details={"stages": [s.value for s in STAGE_ORDER]}) from exc
    if ctx.is_service:
        raise Forbidden("Only a human may decide a review gate", details={"reason": "service_context"})
    if ctx.user_id == p.created_by:
        raise Forbidden("The creator of a discovery cannot decide its review gates",
                        details={"reason": "separation_of_duties"})
    row = _row(db, p, st)
    if st.value not in p.review_gates or row.status != StageStatus.awaiting_review.value:
        raise Conflict("Stage is not awaiting review", details={"stage": st.value, "status": row.status})
    row.decided_by, row.decision, row.decision_note = ctx.user_id, body.decision, body.note
    row.finished_at = utcnow()
    if body.decision == "approve":
        row.status = StageStatus.done.value
        p.status = DiscoveryStatus.queued.value
        _audit(db, ctx, "discovery.gate.decide", p.id, stage=st.value, decision="approve")
        db.flush()
        submit_run(db, ctx, engine, p)
    else:
        row.status = StageStatus.rejected.value
        p.status = DiscoveryStatus.concluded_inconclusive.value
        p.conclusion = (f"Rejected at the '{st.value}' review gate by a human reviewer; no discovery is claimed."
                        + (f" Note: {body.note}" if body.note else ""))
        p.finished_at = utcnow()
        _audit(db, ctx, "discovery.gate.decide", p.id, stage=st.value, decision="reject")
    db.flush()
    return p


def cancel_project(db: Session, ctx: AuthContext, engine: Any, did: uuid.UUID) -> DiscoveryProject:
    p = get_project(db, ctx, did)
    if p.status in TERMINAL:
        raise Conflict(f"Discovery is already {p.status}", details={"status": p.status})
    p.status = DiscoveryStatus.cancelled.value
    p.finished_at = utcnow()
    if p.task_id is not None and engine is not None:
        try:
            tasks.cancel(db, ctx, p.task_id, engine)
        except AppError:  # task already finished (e.g. parked at a gate)
            log.debug("discovery task not cancellable", exc_info=True)
    db.flush()
    _audit(db, ctx, "discovery.project.cancel", p.id)
    return p


# ------------------------------------------------------------------ orchestration
def _row(db: Session, p: DiscoveryProject, stage: DiscoveryStage) -> DiscoveryStageRow:
    r = db.execute(select(DiscoveryStageRow).where(DiscoveryStageRow.discovery_id == p.id,
                                                   DiscoveryStageRow.stage == stage.value,
                                                   DiscoveryStageRow.tenant_id == p.tenant_id)).scalar_one_or_none()
    if r is None:
        r = DiscoveryStageRow(tenant_id=p.tenant_id, discovery_id=p.id, stage=stage.value,
                              status=StageStatus.pending.value, summary="", record_refs=[])
        db.add(r)
        db.flush()
    return r


def add_finding(db: Session, p: DiscoveryProject, statement: str, kind: str, verification: str,
                evidence: list[dict[str, Any]] | None = None) -> DiscoveryFinding:
    ev = list(evidence or [])
    if kind not in FINDING_KINDS:
        raise ValueError(f"unknown finding kind {kind}")
    if kind == "measured_result" and not ev:
        raise ValueError("a measured_result finding requires at least one evidence row")
    if verification == VerificationStatus.verified.value:
        raise ValueError("discovery never marks findings verified (human verification happens in research_lab)")
    f = DiscoveryFinding(tenant_id=p.tenant_id, discovery_id=p.id, statement=statement[:4000], kind=kind,
                         verification=verification, evidence=ev)
    db.add(f)
    db.flush()
    return f


def _st(p: DiscoveryProject) -> dict[str, Any]:
    return dict(p.state or {})


def _terms(text: str) -> list[str]:
    seen: dict[str, None] = {}
    for w in re.findall(r"[a-z0-9][a-z0-9\-]{3,}", text.lower()):
        if w not in _STOP:
            seen.setdefault(w, None)
    return list(seen)


def _add_component(p: DiscoveryProject, label: str) -> None:
    if label not in p.simulated_components:
        p.simulated_components = [*p.simulated_components, label]


def _numeric(d: Any) -> dict[str, float]:
    if not isinstance(d, dict):
        return {}
    out: dict[str, float] = {}
    for k, v in d.items():
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            out[str(k)] = float(v)
        elif isinstance(v, dict) and k != "series":  # nested scalar summaries, e.g. {"summary": {...}}; series stay out
            out.update(_numeric(v))
    return out


def _attr(o: Any, name: str, default: Any = None) -> Any:
    return o.get(name, default) if isinstance(o, dict) else getattr(o, name, default)


def run_next_stage(db: Session, ctx: AuthContext, did: uuid.UUID, *, task_id: uuid.UUID | None = None) -> str:
    """Run the next pending stage. Returns "continue" or "stop" (gate, terminal, failure). Caller commits."""
    p = get_project(db, ctx, did)
    db.refresh(p)
    if p.status in TERMINAL or p.status == DiscoveryStatus.waiting_review.value:
        return "stop"
    rows = {r.stage: r for r in stage_rows(db, ctx, did)}
    nxt = next((s for s in STAGE_ORDER if rows[s.value].status not in (StageStatus.done.value, StageStatus.skipped.value)),
               None)
    if nxt is None:
        _conclude(db, ctx, p)
        return "stop"
    row = rows[nxt.value]
    if row.status == StageStatus.awaiting_review.value:
        p.status = DiscoveryStatus.waiting_review.value
        return "stop"
    p.status, p.current_stage = DiscoveryStatus.running.value, nxt.value
    if task_id is not None:
        p.task_id = task_id
    row.status, row.started_at = StageStatus.running.value, utcnow()
    db.flush()
    try:
        status, summary, refs = _STAGES[nxt](db, ctx, p)
    except Unavailable as exc:
        status, summary, refs = StageStatus.skipped, f"unavailable: {exc.message if hasattr(exc, 'message') else exc}", []
    except Exception as exc:  # noqa: BLE001
        log.warning("discovery stage %s failed", nxt.value, exc_info=True)
        row.status, row.summary, row.finished_at = StageStatus.failed.value, f"{type(exc).__name__}: {exc}"[:1000], utcnow()
        p.status, p.finished_at = DiscoveryStatus.failed.value, utcnow()
        p.conclusion = f"Failed at stage '{nxt.value}'; no discovery is claimed."
        _audit(db, ctx, "discovery.stage.complete", p.id, outcome="failure", stage=nxt.value)
        return "stop"
    row.summary, row.record_refs, row.status = summary[:4000], refs, status.value
    row.finished_at = utcnow()
    _audit(db, ctx, "discovery.stage.complete", p.id, stage=nxt.value, status=status.value)
    if nxt.value in p.review_gates and status == StageStatus.done:
        row.status, row.finished_at = StageStatus.awaiting_review.value, None
        p.status = DiscoveryStatus.waiting_review.value
        try:
            item = collab.enqueue_review(db, ctx, kind="discovery_gate", title=f"Discovery gate: {nxt.value}"[:300],
                                         summary=summary[:3000], ref_module="discovery", ref_id=f"{p.id}:{nxt.value}",
                                         evidence=[{"ref": r} for r in refs[:20]])
            row.review_item_id = item.id
        except Exception:  # noqa: BLE001 - the gate itself still blocks; only the queue entry is missing
            log.warning("collab review queue unavailable for discovery gate", exc_info=True)
        return "stop"
    p.status = DiscoveryStatus.running.value
    return "continue"


def _conclude(db: Session, ctx: AuthContext, p: DiscoveryProject) -> None:
    ok = _has_evidence(db, p)
    p.status = (DiscoveryStatus.concluded_with_evidence if ok else DiscoveryStatus.concluded_inconclusive).value
    p.finished_at = utcnow()
    _audit(db, ctx, "discovery.project.conclude", p.id, status=p.status)


def _has_evidence(db: Session, p: DiscoveryProject) -> bool:
    good = {str(r["id"]) for r in _st(p).get("runs", []) if r.get("state") == "succeeded" and r.get("results")}
    for f in db.execute(select(DiscoveryFinding).where(DiscoveryFinding.discovery_id == p.id,
                                                       DiscoveryFinding.kind == "measured_result")).scalars():
        if any(str(e.get("ref")) in good for e in f.evidence):
            return True
    return False


# ------------------------------------------------------------------ stages
Result = tuple[StageStatus, str, list[str]]


def _s_domain(db: Session, ctx: AuthContext, p: DiscoveryProject) -> Result:
    rp = research.create_project(db, ctx, ProjectCreate(
        title=f"Discovery: {p.domain}"[:200], objective=p.question[:4000], domain=p.domain[:120],
        methodology="Discovery lifecycle: literature -> gaps -> hypotheses -> experiment/simulation -> report"))
    p.research_project_id = rp.id
    _add_component(p, "hypothesis generator: rule-based template (not an LLM)")
    return StageStatus.done, f"Domain '{p.domain}' scoped; research project created.", [f"research_project:{rp.id}"]


def _s_question(db: Session, ctx: AuthContext, p: DiscoveryProject) -> Result:
    terms = _terms(p.question)
    st = _st(p)
    st["terms"] = terms
    p.state = st
    return StageStatus.done, f"Question recorded; {len(terms)} key terms extracted: {', '.join(terms[:12])}", []


def _s_literature(db: Session, ctx: AuthContext, p: DiscoveryProject) -> Result:
    assert p.research_project_id is not None  # nosec B101 - internal invariant / type narrowing, not a security control
    srcs = seams.sources(list(p.source_names))
    if not srcs:
        return StageStatus.done, "unavailable: no literature source adapter is registered; zero papers retrieved.", []
    seen: set[tuple[str, str]] = set()
    refs: list[str] = []
    notes: list[str] = []
    paper_ids: list[str] = []
    for name, s in srcs.items():
        if len(paper_ids) >= p.max_papers:
            break
        res = s.search(p.question, limit=p.max_papers)
        notes.append(f"{name}: {getattr(res.status, 'value', res.status)}")
        for rec in res.records:
            key = (rec.source.value, rec.external_id)
            if key in seen or len(paper_ids) >= p.max_papers:
                continue
            seen.add(key)
            paper = research._from_record(p.research_project_id, ctx, rec)
            db.add(paper)
            db.flush()
            audit.record(db, ctx, "research.paper.import", resource_type="research_paper", resource_id=paper.id,
                         details={"project_id": str(p.research_project_id), "source": rec.source.value,
                                  "external_id": rec.external_id, "via": "discovery"})
            paper_ids.append(str(paper.id))
            refs.append(f"paper:{paper.id}")
    st = _st(p)
    st["paper_ids"] = paper_ids
    p.state = st
    return StageStatus.done, f"{len(paper_ids)} papers stored (sources: {'; '.join(notes)}).", refs


def _papers(db: Session, ctx: AuthContext, p: DiscoveryProject) -> list[Any]:
    if p.research_project_id is None:
        return []
    rows, _ = research.list_papers(db, ctx, p.research_project_id, limit=200, cursor=None)
    return [r for r in rows if str(r.id) in _st(p).get("paper_ids", [])]


def _s_findings(db: Session, ctx: AuthContext, p: DiscoveryProject) -> Result:
    refs: list[str] = []
    for paper in _papers(db, ctx, p):
        first = (paper.abstract or "").strip().split(". ")[0][:400]
        add_finding(db, p, f"Published claim (not verified by AURORA): {paper.title}" + (f" - {first}" if first else ""),
                    "published_claim", VerificationStatus.published.value,
                    [{"kind": "paper", "ref": str(paper.id), "description": paper.title[:200]}])
        refs.append(f"paper:{paper.id}")
    return StageStatus.done, f"{len(refs)} published claims recorded, each linked to its paper.", refs


def _s_gaps(db: Session, ctx: AuthContext, p: DiscoveryProject) -> Result:
    papers = _papers(db, ctx, p)
    corpus = " ".join(f"{x.title} {x.abstract}" for x in papers).lower()
    terms = _st(p).get("terms", [])
    gaps = [t for t in terms if t not in corpus] if papers else list(terms)
    ev = [{"kind": "paper", "ref": str(x.id), "description": "checked for term coverage"} for x in papers]
    if not papers:
        add_finding(db, p, "Literature coverage could not be assessed: no papers were retrieved.", "gap",
                    VerificationStatus.unresolved.value, [])
    for t in gaps if papers else []:
        add_finding(db, p, f"No retrieved paper mentions '{t}' (term-coverage check over {len(papers)} papers).", "gap",
                    VerificationStatus.unresolved.value, ev)
    st = _st(p)
    st["gaps"] = gaps
    p.state = st
    return StageStatus.done, f"{len(gaps)} uncovered question terms identified.", []


def _s_hypotheses(db: Session, ctx: AuthContext, p: DiscoveryProject) -> Result:
    assert p.research_project_id is not None  # nosec B101 - internal invariant / type narrowing, not a security control
    gaps = _st(p).get("gaps", [])
    stmts = [f"Untested: '{g}' affects the outcome asked in: {p.question}"[:1900] for g in gaps[:3]]
    if not stmts:
        stmts = [f"Untested: the effect asked about is measurable in a controlled experiment: {p.question}"[:1900]]
    ids: list[str] = []
    refs: list[str] = []
    for s in stmts:
        h = research.add_hypothesis(db, ctx, p.research_project_id, HypothesisCreate(
            statement=s, origin=HypothesisOrigin.aurora_generated, generated_by_agent=GENERATOR,
            rationale="Rule-based template over uncovered question terms; a proposal, not a finding."))
        add_finding(db, p, s, "aurora_hypothesis", VerificationStatus.hypothesis.value, [])
        ids.append(str(h.id))
        refs.append(f"research_hypothesis:{h.id}")
    st = _st(p)
    st["hypothesis_ids"] = ids
    p.state = st
    return StageStatus.done, f"{len(ids)} aurora_generated hypotheses (untested, no evidence).", refs


def _executor(p: DiscoveryProject) -> str:
    return p.experiment_executor or ("simulation" if p.simulation_scenario_id else "manual")


def _s_design(db: Session, ctx: AuthContext, p: DiscoveryProject) -> Result:
    backend = seams.experiments()
    hyp = (_st(p).get("hypothesis_ids") or [None])[0]
    if backend is None:
        raise Unavailable("experiments module is not available; no experiment designed")
    hyps = research.list_hypotheses(db, ctx, p.research_project_id, status=None, origin=None) if p.research_project_id else []
    text = next((h.statement for h in hyps if str(h.id) == hyp), p.question)
    exp = backend.create(db, ctx, ExperimentCreate(
        title=f"Discovery: {p.domain}"[:200], question=p.question[:2000], hypothesis=text[:2000],
        references=_st(p).get("paper_ids", [])[:50],
        baseline="Baseline = reference value recorded by the executor (none assumed).",
        config={"discovery_id": str(p.id),
                **({"scenario_id": str(p.simulation_scenario_id)} if p.simulation_scenario_id else {})},
        executor=_executor(p), project_id=p.research_project_id))
    p.experiment_ids = [*p.experiment_ids, str(_attr(exp, "id"))]
    note = " Executor is 'manual': results must be entered by a human; none will be produced automatically." \
        if _executor(p) == "manual" else ""
    return StageStatus.done, f"Experiment registered with executor '{_executor(p)}'.{note}", \
        [f"experiment:{_attr(exp, 'id')}"]


def _s_execute(db: Session, ctx: AuthContext, p: DiscoveryProject) -> Result:
    runs: list[dict[str, Any]] = []
    refs: list[str] = []
    notes: list[str] = []
    backend = seams.experiments()
    if p.experiment_ids and backend is not None and _executor(p) != "manual":
        run = backend.run(db, ctx, uuid.UUID(str(p.experiment_ids[-1])), 0)
        state = str(getattr(_attr(run, "state"), "value", _attr(run, "state")))
        sim = bool(_attr(run, "simulated", False))
        runs.append({"id": str(_attr(run, "id")), "kind": "experiment_run", "state": state,
                     "results": _numeric(_attr(run, "results", {})), "simulated": sim, "error": _attr(run, "error")})
        refs.append(f"experiment_run:{_attr(run, 'id')}")
        notes.append(f"experiment run {state}")
        if sim:
            _add_component(p, "experiment executor output is simulated")
    elif p.experiment_ids:
        notes.append("no experiment run: manual executor or experiments backend unavailable")
    if p.simulation_scenario_id:
        engine = seams.simulation()
        if engine is None:
            notes.append("simulation engine unavailable; no simulation run")
        else:
            sr = engine.run_scenario(db, ctx, p.simulation_scenario_id, seed=0)
            sstate = str(getattr(_attr(sr, "state"), "value", _attr(sr, "state")))
            runs.append({"id": str(_attr(sr, "id")), "kind": "simulation_run", "state": sstate,
                         "results": _numeric(_attr(sr, "summary", {})), "simulated": True, "error": _attr(sr, "error")})
            p.simulation_run_ids = [*p.simulation_run_ids, str(_attr(sr, "id"))]
            refs.append(f"simulation_run:{_attr(sr, 'id')}")
            notes.append(f"simulation run {sstate} (a model, not reality)")
            _add_component(p, "simulation")
    st = _st(p)
    st["runs"] = runs
    p.state = st
    if not runs:
        return StageStatus.skipped, "; ".join(notes) or "nothing to execute", []
    return StageStatus.done, "; ".join(notes), refs


def _good_runs(p: DiscoveryProject) -> list[dict[str, Any]]:
    return [r for r in _st(p).get("runs", []) if r.get("state") == "succeeded" and r.get("results")]


def _s_evaluate(db: Session, ctx: AuthContext, p: DiscoveryProject) -> Result:
    refs: list[str] = []
    for r in _good_runs(p):
        label = "Simulation (model output, not reality)" if r["kind"] == "simulation_run" else "Experiment"
        vals = ", ".join(f"{k}={v:.6g}" for k, v in sorted(r["results"].items())[:12])
        add_finding(db, p, f"{label} measured: {vals}", "measured_result", VerificationStatus.experimental.value,
                    [{"kind": r["kind"], "ref": r["id"], "simulated": bool(r["simulated"]),
                      "description": "recorded run results"}])
        refs.append(f"{r['kind']}:{r['id']}")
    hyps = _st(p).get("hypothesis_ids", [])
    if refs and hyps:
        r0 = _good_runs(p)[0]
        try:
            research.set_status(db, ctx, uuid.UUID(hyps[0]), HypothesisStatusIn(
                status=VerificationStatus.experimental, note="preliminary measured result recorded",
                evidence=[EvidenceLink(kind="simulation" if r0["kind"] == "simulation_run" else "experiment",
                                       ref=r0["id"], description="run results")]))
        except AppError:
            log.debug("hypothesis status not updated", exc_info=True)
    if not refs:
        return StageStatus.done, "No succeeded run with measured values: nothing evaluated, no result claimed.", []
    return StageStatus.done, f"{len(refs)} measured results recorded with run evidence.", refs


def _s_baseline(db: Session, ctx: AuthContext, p: DiscoveryProject) -> Result:
    refs: list[str] = []
    for r in _good_runs(p):
        res = r["results"]
        deltas = {k[len("baseline_"):]: res[k[len("baseline_"):]] - v for k, v in res.items()
                  if k.startswith("baseline_") and k[len("baseline_"):] in res}
        if deltas:
            txt = ", ".join(f"{k}: {d:+.6g}" for k, d in sorted(deltas.items()))
            add_finding(db, p, f"Difference vs the executor-recorded baseline ({txt}); not independently verified.",
                        "measured_result", VerificationStatus.experimental.value,
                        [{"kind": r["kind"], "ref": r["id"], "simulated": bool(r["simulated"]),
                          "description": "values and baseline_* values from the same run"}])
            refs.append(f"{r['kind']}:{r['id']}")
    if not refs:
        return StageStatus.done, "No baseline measurement was recorded by the executor; no improvement is claimed.", []
    return StageStatus.done, f"Baseline comparison recorded for {len(refs)} run(s).", refs


def _s_report(db: Session, ctx: AuthContext, p: DiscoveryProject) -> Result:
    findings = list_findings(db, ctx, p.id)
    evid = _has_evidence(db, p)
    verdict = "concluded_with_evidence" if evid else "concluded_inconclusive"
    lines = [f"# Discovery report: {p.domain}", "", f"Question: {p.question}", "",
             f"Verdict: **{verdict}**" + ("" if evid else " (no measured result with run evidence was recorded)"), ""]
    if p.simulated_components:
        lines += ["Simulated/stand-in components: " + "; ".join(p.simulated_components), ""]
    cites: list[str] = []
    for title, kind in (("Published claims (not verified by AURORA)", "published_claim"),
                        ("Gaps", "gap"), ("Hypotheses (aurora_generated, untested)", "aurora_hypothesis"),
                        ("Measured results", "measured_result")):
        items = [f for f in findings if f.kind == kind]
        lines.append(f"## {title}")
        lines += [f"- {f.statement} [{f.verification}]" for f in items] or ["- none"]
        lines.append("")
        for f in items:
            cites += [f"{e.get('kind')}:{e.get('ref')}" for e in f.evidence]
    lines += ["## Limitations", "Findings are preliminary and unverified; simulations are models; hypotheses come from "
              "a rule-based template. Verification requires independent replication or expert review."]
    rep = DiscoveryReport(tenant_id=p.tenant_id, discovery_id=p.id, body="\n".join(lines),
                          citations=sorted(set(cites)), verdict=verdict)
    db.add(rep)
    db.flush()
    p.report_id = rep.id
    return StageStatus.done, f"Report assembled from stored records; verdict {verdict}.", [f"discovery_report:{rep.id}"]


def _s_store(db: Session, ctx: AuthContext, p: DiscoveryProject) -> Result:
    evid = _has_evidence(db, p)
    p.conclusion = ("Measured result(s) recorded with run evidence; preliminary and not independently verified."
                    if evid else "Inconclusive: no measured result with recorded run evidence. No discovery is claimed.")
    refs: list[str] = []
    note_txt = f"Discovery conclusion: {p.conclusion}"
    if p.research_project_id is not None:
        n = research.add_note(db, ctx, p.research_project_id, NoteCreate(body=note_txt[:19000]))
        refs.append(f"research_note:{n.id}")
    extra = ""
    backend = seams.experiments()
    if evid and backend is not None and p.experiment_ids:
        run_ids = [uuid.UUID(r["id"]) for r in _good_runs(p) if r["kind"] == "experiment_run"]
        if run_ids:
            try:
                backend.complete(db, ctx, uuid.UUID(str(p.experiment_ids[-1])), CompleteIn(
                    conclusion=p.conclusion, limitations="Single seed; preliminary; not independently verified.",
                    based_on_run_ids=run_ids))
                refs.append(f"experiment:{p.experiment_ids[-1]}")
            except AppError as exc:
                extra = f" Experiment not completed: {exc}"
    return StageStatus.done, f"Conclusion stored in research project.{extra}", refs


def _s_follow_up(db: Session, ctx: AuthContext, p: DiscoveryProject) -> Result:
    ups = [f"Find or collect literature on '{g}'." for g in _st(p).get("gaps", [])[:5]]
    ups.append("Replicate with different seeds and an independent executor before treating any result as verified.")
    refs: list[str] = []
    if p.research_project_id is not None:
        n = research.add_note(db, ctx, p.research_project_id, NoteCreate(body="Follow-up questions:\n- " + "\n- ".join(ups)))
        refs.append(f"research_note:{n.id}")
    st = _st(p)
    st["follow_ups"] = ups
    p.state = st
    return StageStatus.done, f"{len(ups)} follow-up items recorded.", refs


_STAGES = {
    DiscoveryStage.domain: _s_domain, DiscoveryStage.question: _s_question, DiscoveryStage.literature: _s_literature,
    DiscoveryStage.findings: _s_findings, DiscoveryStage.gaps: _s_gaps, DiscoveryStage.hypotheses: _s_hypotheses,
    DiscoveryStage.design: _s_design, DiscoveryStage.execute: _s_execute, DiscoveryStage.evaluate: _s_evaluate,
    DiscoveryStage.baseline: _s_baseline, DiscoveryStage.report: _s_report, DiscoveryStage.store: _s_store,
    DiscoveryStage.follow_up: _s_follow_up,
}
