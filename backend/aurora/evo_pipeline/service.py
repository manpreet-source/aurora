"""Improvement pipeline service: explicit state machine (`STAGE_TRANSITIONS` + `GATES`), real-failure observations,
baseline comparison, evidence, separation of duties. Nothing here deploys: deployment/monitoring transitions are
reported back by evo_release through the `mark_*` functions below.
"""

from __future__ import annotations

import hashlib
import json
import re
import uuid
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import registry
from ..audit import service as audit
from ..clock import utcnow
from ..contracts.common import AuthContext
from ..contracts.eval_bench import EvalRunCreate, EvalRunOut, RunState
from ..contracts.evo_pipeline import (
    DEPLOYABLE_KINDS,
    GATES,
    STAGE_TRANSITIONS,
    AdvanceIn,
    ApproveIn,
    CandidateKind,
    EvidenceOut,
    ExperimentIn,
    ObservationOut,
    ObservationSource,
    ProposalCreate,
    ProposalOut,
    RejectIn,
    ScanIn,
    ScanOut,
    SecurityReviewIn,
    Stage,
)
from ..contracts.evo_release import FORBIDDEN_TARGET_PREFIXES
from ..contracts.protocols import SERVICE_SANDBOX
from ..contracts.sandbox import SandboxRequest, SandboxRunIn, SandboxRunOut, SandboxRunStatus
from ..contracts.security import ScanVerdict
from ..contracts.tools import ToolStatus
from ..errors import Conflict, Forbidden, NotFound, Unavailable, ValidationFailed
from ..pagination import paginate
from ..security import service as security
from ..tasks import service as tasks_service
from . import evalport
from .models import EvoObservation, EvoProposal, EvoSandboxRun, EvoSecurityReview

APPROVAL_ACTION = "evolution.approve"
MAX_REGRESSION = 0.02  # allowed absolute per-suite score drop (documented gate constant)
NOT_REACHABLE_HERE = frozenset({Stage.rejected, Stage.approval, Stage.deployment, Stage.monitoring, Stage.completed,
                                Stage.rolled_back})
_PROMPT_TARGET = re.compile(r"^agent:[a-z0-9][a-z0-9_.-]{0,60}\.system_prompt$")
_CTRL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")


# ------------------------------------------------------------------ helpers
def _clip(text: str | None, n: int = 400) -> str:
    return _CTRL.sub(" ", (text or "").strip())[:n]


def proposal_hash(p: EvoProposal) -> str:
    raw = json.dumps({"id": str(p.id), "kind": p.kind, "target": p.target, "change": p.change, "title": p.title},
                     sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(raw.encode()).hexdigest()


def approval_resource(proposal_id: uuid.UUID) -> str:
    return f"evolution_proposal:{proposal_id}"


def approval_context(p: EvoProposal) -> dict[str, Any]:
    """The exact context a security approval must be bound to (see security.fingerprint)."""
    return {"proposal_hash": p.proposal_hash}


def obs_out(o: EvoObservation) -> ObservationOut:
    return ObservationOut(id=o.id, source=ObservationSource(o.source), ref_module=o.ref_module, ref_id=o.ref_id,
                          summary=o.summary, severity=o.severity, proposal_id=o.proposal_id, created_at=o.created_at)


def out(p: EvoProposal) -> ProposalOut:
    return ProposalOut(
        id=p.id, title=p.title, stage=Stage(p.stage), kind=CandidateKind(p.kind), target=p.target, change=p.change,
        diagnosis=p.diagnosis, rationale=p.rationale, observation_ids=[uuid.UUID(x) for x in p.observation_ids],
        baseline_run_id=p.baseline_run_id, candidate_run_id=p.candidate_run_id, sandbox_run_id=p.sandbox_run_id,
        security_review_id=p.security_review_id, approval_id=p.approval_id, release_id=p.release_id,
        deployable=CandidateKind(p.kind) in DEPLOYABLE_KINDS, proposed_by=p.proposed_by, approved_by=p.approved_by,
        rejection_reason=p.rejection_reason, created_at=p.created_at, updated_at=p.updated_at)


def _hist(p: EvoProposal, ctx: AuthContext | None, stage: Stage, note: str | None = None, **extra: Any) -> None:
    entry = {"stage": stage.value, "at": utcnow().isoformat(), "by": str(ctx.user_id) if ctx else None,
             "note": note, **extra}
    p.history = [*p.history, entry]


def _set_stage(p: EvoProposal, ctx: AuthContext | None, to: Stage, note: str | None = None, **extra: Any) -> None:
    if to not in STAGE_TRANSITIONS[Stage(p.stage)]:
        raise Conflict(f"Illegal transition {p.stage} -> {to.value}",
                       details={"allowed": sorted(s.value for s in STAGE_TRANSITIONS[Stage(p.stage)])})
    p.stage = to.value
    _hist(p, ctx, to, note, **extra)


def get(db: Session, ctx: AuthContext, pid: uuid.UUID) -> EvoProposal:
    p = db.execute(select(EvoProposal).where(EvoProposal.id == pid, EvoProposal.tenant_id == ctx.tenant_id)
                   ).scalars().first()
    if p is None:
        raise NotFound("Proposal not found")
    return p


def _audit(db: Session, ctx: AuthContext, action: str, p: EvoProposal, **details: Any) -> None:
    audit.record(db, ctx, action, resource_type="evolution_proposal", resource_id=p.id,
                 details={"stage": p.stage, "kind": p.kind, "target": p.target, **details})


# ------------------------------------------------------------------ observations
def list_observations(db: Session, ctx: AuthContext, *, limit: int | None, cursor: str | None,
                      source: str | None) -> tuple[list[EvoObservation], str | None]:
    stmt = select(EvoObservation).where(EvoObservation.tenant_id == ctx.tenant_id)
    if source:
        if source not in {s.value for s in ObservationSource}:
            raise ValidationFailed("Unknown source filter", details={"field": "source"})
        stmt = stmt.where(EvoObservation.source == source)
    return paginate(db, stmt, EvoObservation, limit=limit, cursor=cursor)


def _candidates_from_tasks(db: Session, ctx: AuthContext, cutoff: Any) -> list[tuple[str, str, str, str, str]]:
    found: list[tuple[str, str, str, str, str]] = []
    cursor: str | None = None
    for _ in range(5):
        rows, cursor = tasks_service.list_tasks(db, ctx, limit=200, cursor=cursor, status="failed", kind=None, q=None)
        for t in rows:
            if t.updated_at < cutoff:
                continue
            src = ObservationSource.agent_failure if t.kind.startswith("agent") else ObservationSource.failed_task
            sev = "high" if t.attempt > 1 else "medium"
            found.append((src.value, "tasks", str(t.id), f"Task '{_clip(t.title, 120)}' ({t.kind}) failed: "
                          f"{_clip(t.error) or 'no error recorded'}", sev))
        if cursor is None:
            break
    return found


def _candidates_from_tools(db: Session, ctx: AuthContext, cutoff: Any) -> list[tuple[str, str, str, str, str]]:
    gw = registry.get_service("tool_gateway")
    lister = getattr(gw, "list_executions", None)
    if lister is None:
        return []
    found: list[tuple[str, str, str, str, str]] = []
    for status in (ToolStatus.failed, ToolStatus.timeout):
        cursor: str | None = None
        for _ in range(5):
            page = lister(db, limit=200, cursor=cursor, tool=None, status=status, agent_key=None, run_id=None, ctx=ctx)
            for e in page.items:
                if e.created_at >= cutoff:
                    found.append((ObservationSource.tool_failure.value, "tools", str(e.id),
                                  f"Tool '{e.tool}' {e.status.value}: {_clip(e.error) or 'no error recorded'}"
                                  f"{' (agent ' + e.agent_key + ')' if e.agent_key else ''}",
                                  "medium" if status == ToolStatus.failed else "low"))
            cursor = page.next_cursor
            if cursor is None:
                break
    return found


def _candidates_from_evals(db: Session, ctx: AuthContext, cutoff: Any,
                           min_score: float) -> list[tuple[str, str, str, str, str]]:
    port = evalport.resolve()
    if port is None:
        return []
    found: list[tuple[str, str, str, str, str]] = []
    for r in port.list_runs(db, ctx, limit=200):
        # Simulated (deterministic fallback) scores are not capability evidence; pipeline experiment runs are skipped
        # so the pipeline never feeds on its own measurements.
        if r.state != RunState.completed or r.simulated or r.created_at < cutoff or r.label.startswith("evo:"):
            continue
        if r.overall is not None and r.overall < min_score:
            sev = "high" if r.overall < min_score / 2 else "medium"
            found.append((ObservationSource.low_eval_score.value, "eval_bench", str(r.id),
                          f"Eval run '{_clip(r.label, 80)}' overall score {r.overall:.3f} is below {min_score:.2f}",
                          sev))
    return found


def scan(db: Session, ctx: AuthContext, body: ScanIn) -> ScanOut:
    cutoff = utcnow() - timedelta(hours=body.since_hours)
    cands = [*_candidates_from_tasks(db, ctx, cutoff), *_candidates_from_tools(db, ctx, cutoff),
             *_candidates_from_evals(db, ctx, cutoff, body.min_eval_score)]
    created: list[EvoObservation] = []
    skipped = 0
    for src, mod, ref, summary, sev in cands:
        exists = db.execute(select(EvoObservation.id).where(
            EvoObservation.tenant_id == ctx.tenant_id, EvoObservation.source == src,
            EvoObservation.ref_module == mod, EvoObservation.ref_id == ref)).first()
        if exists:
            skipped += 1
            continue
        o = EvoObservation(tenant_id=ctx.tenant_id, source=src, ref_module=mod, ref_id=ref, summary=summary,
                           severity=sev)
        db.add(o)
        created.append(o)
    db.flush()
    audit.record(db, ctx, "evolution.observations.scan", resource_type="evolution_observation",
                 details={"created": len(created), "skipped_existing": skipped, "since_hours": body.since_hours})
    return ScanOut(created=len(created), skipped_existing=skipped, observations=[obs_out(o) for o in created])


# ------------------------------------------------------------------ proposals
def _validate_target(kind: CandidateKind, target: str, change: dict[str, Any]) -> None:
    low = target.strip().lower()
    keys = [str(k).lower() for k in change]
    for v in [low, *keys]:
        if any(v.startswith(p) for p in FORBIDDEN_TARGET_PREFIXES):
            raise ValidationFailed("Target is forbidden: security/permission/approval/audit mechanisms can never be "
                                   "an improvement target", details={"field": "target"})
    err: str | None = None
    if kind == CandidateKind.prompt:
        text = change.get("system_prompt", change.get("prompt"))
        if not _PROMPT_TARGET.match(target):
            err = "prompt target must look like agent:<key>.system_prompt"
        elif not isinstance(text, str) or not text.strip() or len(text) > 20_000:
            err = "prompt change needs a non-empty 'system_prompt' string (<= 20000 chars)"
    elif kind == CandidateKind.routing:
        if not target.startswith("routing."):
            err = "routing target must start with 'routing.'"
    elif kind == CandidateKind.config:
        if not target.startswith("gateway."):
            err = "config target must start with 'gateway.'"
    elif not isinstance(change.get("code"), str) or not change["code"].strip():
        err = "code candidates need change.code (string); they can only run in the sandbox"
    if kind != CandidateKind.code and not change:
        err = err or "change must not be empty"
    if err:
        raise ValidationFailed(err, details={"field": "change"})


def create_proposal(db: Session, ctx: AuthContext, body: ProposalCreate) -> ProposalOut:
    _validate_target(body.kind, body.target, body.change)
    ids = list(dict.fromkeys(body.observation_ids))
    obs = list(db.execute(select(EvoObservation).where(EvoObservation.tenant_id == ctx.tenant_id,
                                                       EvoObservation.id.in_(ids))).scalars())
    if len(obs) != len(ids):
        raise ValidationFailed("Unknown observation id(s): a proposal needs real observations",
                               details={"field": "observation_ids"})
    scan_out = security.scan_text(db, ctx, json.dumps(body.change, default=str) + "\n" + body.diagnosis,
                                  source="evolution.proposal")
    if scan_out.verdict == ScanVerdict.blocked:
        raise ValidationFailed("Candidate or diagnosis blocked by the injection scanner",
                               details={"rules": sorted({f.rule for f in scan_out.findings})})
    p = EvoProposal(tenant_id=ctx.tenant_id, title=body.title, stage=Stage.proposal.value, kind=body.kind.value,
                    target=body.target, change=body.change, diagnosis=body.diagnosis, rationale=body.rationale,
                    observation_ids=[str(i) for i in ids], proposal_hash="", history=[], proposed_by=ctx.user_id)
    db.add(p)
    db.flush()
    p.proposal_hash = proposal_hash(p)
    _hist(p, ctx, Stage.observation, GATES[Stage.diagnosis], observations=len(ids))
    _hist(p, ctx, Stage.diagnosis, GATES[Stage.proposal])
    _hist(p, ctx, Stage.proposal, "created", proposal_hash=p.proposal_hash, scan=scan_out.verdict.value)
    for o in obs:
        if o.proposal_id is None:
            o.proposal_id = p.id
    db.flush()
    _audit(db, ctx, "evolution.proposal.create", p, observations=len(ids))
    registry.emit("evolution.proposal_created", {"tenant_id": str(ctx.tenant_id), "proposal_id": str(p.id)})
    return out(p)


def list_proposals(db: Session, ctx: AuthContext, *, limit: int | None, cursor: str | None, stage: str | None,
                   kind: str | None) -> tuple[list[EvoProposal], str | None]:
    stmt = select(EvoProposal).where(EvoProposal.tenant_id == ctx.tenant_id)
    if stage:
        if stage not in {s.value for s in Stage}:
            raise ValidationFailed("Unknown stage filter", details={"field": "stage"})
        stmt = stmt.where(EvoProposal.stage == stage)
    if kind:
        if kind not in {k.value for k in CandidateKind}:
            raise ValidationFailed("Unknown kind filter", details={"field": "kind"})
        stmt = stmt.where(EvoProposal.kind == kind)
    return paginate(db, stmt, EvoProposal, limit=limit, cursor=cursor)


# ------------------------------------------------------------------ gates
def _snapshot(run: EvalRunOut) -> dict[str, Any]:
    return run.model_dump(mode="json")


def _run_or_fail(db: Session, ctx: AuthContext, run_id: uuid.UUID, what: str) -> EvalRunOut:
    run = evalport.require().get_run(db, ctx, run_id)
    if run is None:
        raise ValidationFailed(f"{what} eval run not found", details={"field": what})
    return run


def regression_gate(db: Session, ctx: AuthContext, baseline: uuid.UUID, candidate: uuid.UUID) -> dict[str, Any]:
    """Real comparison of two completed eval runs (eval_bench compare). Never passes on missing data."""
    port = evalport.require()
    b, c = port.get_run(db, ctx, baseline), port.get_run(db, ctx, candidate)
    reasons: list[str] = []
    if b is None or c is None:
        reasons.append("baseline or candidate eval run not found")
    else:
        for name, r in (("baseline", b), ("candidate", c)):
            if r.state != RunState.completed:
                reasons.append(f"{name} run is {r.state.value}, not completed")
    deltas: list[dict[str, Any]] = []
    comparable = False
    if not reasons:
        cmp = port.compare(db, ctx, baseline, candidate)
        comparable = cmp.comparable
        deltas = [d.model_dump(mode="json") for d in cmp.deltas]
        reasons.extend(cmp.notes)
        if not comparable:
            reasons.append("runs are not comparable (suite versions/seeds differ)")
        measured = [d for d in cmp.deltas if d.delta is not None]
        if not measured:
            reasons.append("no suite was executed in both runs: nothing to compare")
        bad = [d for d in measured if d.delta is not None and d.delta < -MAX_REGRESSION]
        reasons.extend(f"suite {d.suite_key} regressed by {-d.delta:.3f} (> {MAX_REGRESSION})"
                       for d in bad if d.delta is not None)
        passed = comparable and bool(measured) and not bad
    else:
        passed = False
    simulated = bool(b and c and (b.simulated or c.simulated))
    if simulated:
        reasons.append("WARNING: at least one run was answered by a simulated/fallback model; scores are not "
                       "capability evidence")
    measured_any = any(d["delta"] is not None for d in deltas)
    verdict = "pass" if passed else ("fail" if measured_any and comparable else "inconclusive")
    return {"passed": passed, "verdict": verdict, "max_regression": MAX_REGRESSION, "deltas": deltas,
            "reasons": reasons, "simulated": simulated, "baseline_run_id": str(baseline),
            "candidate_run_id": str(candidate), "evaluated_at": utcnow().isoformat()}


def _sandbox_ok(db: Session, ctx: AuthContext, p: EvoProposal) -> EvoSandboxRun:
    if p.sandbox_run_id is None:
        raise Conflict("Gate not met: " + GATES[Stage.benchmark])
    run = db.execute(select(EvoSandboxRun).where(EvoSandboxRun.id == p.sandbox_run_id,
                                                 EvoSandboxRun.tenant_id == ctx.tenant_id)).scalars().first()
    if run is None:
        raise Conflict("Sandbox run record missing")
    return run


def advance(db: Session, ctx: AuthContext, pid: uuid.UUID, body: AdvanceIn) -> ProposalOut:
    p = get(db, ctx, pid)
    cur, to = Stage(p.stage), body.to_stage
    if to in NOT_REACHABLE_HERE:
        raise Conflict(f"Stage '{to.value}' is not reachable via advance "
                       "(approval: /approve, rejection: /reject, deployment/monitoring: evo_release)",
                       details={"stage": to.value})
    if to not in STAGE_TRANSITIONS[cur]:
        raise Conflict(f"Illegal transition {cur.value} -> {to.value}",
                       details={"allowed": sorted(s.value for s in STAGE_TRANSITIONS[cur])})
    is_code = p.kind == CandidateKind.code.value
    if body.baseline_run_id and not is_code and p.baseline_run_id is None:
        p.baseline_snapshot = _snapshot(_run_or_fail(db, ctx, body.baseline_run_id, "baseline_run_id"))
        p.baseline_run_id = body.baseline_run_id
    if body.candidate_run_id and not is_code and p.candidate_run_id is None:
        p.candidate_snapshot = _snapshot(_run_or_fail(db, ctx, body.candidate_run_id, "candidate_run_id"))
        p.candidate_run_id = body.candidate_run_id
    if body.sandbox_run_id and is_code and p.sandbox_run_id is None:
        found = db.execute(select(EvoSandboxRun.id).where(
            EvoSandboxRun.id == body.sandbox_run_id, EvoSandboxRun.proposal_id == p.id,
            EvoSandboxRun.tenant_id == ctx.tenant_id)).first()
        if found is None:
            raise ValidationFailed("sandbox_run_id is not a sandbox run of this proposal")
        p.sandbox_run_id = body.sandbox_run_id
    extra: dict[str, Any] = {}
    if to == Stage.experiment and not is_code and p.baseline_run_id is None:
        raise Conflict("Gate not met: " + GATES[Stage.experiment])
    if to == Stage.benchmark:
        if is_code:
            _sandbox_ok(db, ctx, p)
        elif p.candidate_run_id is None:
            raise Conflict("Gate not met: " + GATES[Stage.benchmark])
    if to == Stage.security_review:
        if is_code:
            run = _sandbox_ok(db, ctx, p)
            if run.status != SandboxRunStatus.succeeded.value:
                raise Conflict(f"Gate not met: sandbox run is '{run.status}', not succeeded")
            extra["sandbox_status"] = run.status
        else:
            if p.baseline_run_id is None or p.candidate_run_id is None:
                raise Conflict("Gate not met: " + GATES[Stage.security_review])
            gate = regression_gate(db, ctx, p.baseline_run_id, p.candidate_run_id)
            p.comparison = gate
            if not gate["passed"]:
                _audit(db, ctx, "evolution.proposal.gate_failed", p, verdict=gate["verdict"])
                db.commit()  # keep the recorded gate result visible in evidence
                raise Conflict("Regression gate did not pass", details={"verdict": gate["verdict"],
                                                                         "reasons": gate["reasons"]})
            extra["gate"] = gate["verdict"]
    _set_stage(p, ctx, to, body.note, **extra)
    db.flush()
    _audit(db, ctx, "evolution.proposal.advance", p, to=to.value)
    return out(p)


def run_experiment(db: Session, ctx: AuthContext, pid: uuid.UUID, body: ExperimentIn) -> ProposalOut:
    p = get(db, ctx, pid)
    if p.kind == CandidateKind.code.value:
        raise Conflict("Code candidates cannot run eval experiments; use /sandbox")
    if Stage(p.stage) not in (Stage.proposal, Stage.experiment):
        raise Conflict(f"Experiments can only start from proposal/experiment, not '{p.stage}'")
    if p.candidate_run_id is not None:
        raise Conflict("Experiment already recorded for this proposal")
    port = evalport.require()
    if not port.supports_candidate_override():
        raise Unavailable("eval_bench cannot evaluate a candidate override yet; run the benchmarks manually and "
                          "record run ids via /advance", code="unavailable")
    base = EvalRunCreate(suite_keys=body.suite_keys, limit_items=body.limit_items, label=f"evo:{p.id}:baseline")
    cand = EvalRunCreate(suite_keys=body.suite_keys, limit_items=body.limit_items, label=f"evo:{p.id}:candidate")
    if p.baseline_run_id is None:
        b = port.start_run(db, ctx, base)
        p.baseline_run_id, p.baseline_snapshot = b.id, _snapshot(b)
    c = port.start_run(db, ctx, cand, candidate={"kind": p.kind, "target": p.target, "change": p.change})
    p.candidate_run_id, p.candidate_snapshot = c.id, _snapshot(c)
    if p.stage == Stage.proposal.value:
        _set_stage(p, ctx, Stage.experiment, GATES[Stage.experiment])
    _hist(p, ctx, Stage.experiment, "experiment started", baseline=str(p.baseline_run_id),
          candidate=str(p.candidate_run_id))
    db.flush()
    _audit(db, ctx, "evolution.proposal.experiment", p, suites=body.suite_keys)
    return out(p)


def run_sandbox(db: Session, ctx: AuthContext, pid: uuid.UUID, body: SandboxRunIn) -> SandboxRunOut:
    p = get(db, ctx, pid)
    if p.kind != CandidateKind.code.value:
        raise Conflict("Only code candidates run in the sandbox")
    if Stage(p.stage) not in (Stage.proposal, Stage.experiment, Stage.benchmark):
        raise Conflict(f"Sandbox runs are not allowed from stage '{p.stage}'")
    if body.code.strip() != str(p.change.get("code", "")).strip():
        raise Conflict("Submitted code differs from the proposal's candidate code (approval binds the exact code)")
    sb = registry.get_service(SERVICE_SANDBOX)
    if sb is None:
        raise Unavailable("Sandbox module is not available; the code candidate was NOT executed", code="unavailable")
    code = str(p.change["code"])  # always run the exact candidate recorded in the proposal
    req = SandboxRequest(language=body.language, code=code, tests=body.tests, files=body.files,
                         backend=body.backend, isolation=body.isolation, timeout_seconds=body.timeout_seconds,
                         memory_mb=body.memory_mb, static_analysis=body.static_analysis, purpose="evolution")
    res = sb.run(db, ctx, req, approval_id=body.approval_id)
    sha = hashlib.sha256(code.encode()).hexdigest()
    rec = EvoSandboxRun(tenant_id=ctx.tenant_id, proposal_id=p.id, status=res.status.value, code_sha256=sha,
                        result=res.model_dump(mode="json"), created_by=ctx.user_id, finished_at=utcnow())
    db.add(rec)
    db.flush()
    p.sandbox_run_id = rec.id
    _hist(p, ctx, Stage(p.stage), "sandbox run", sandbox_run=str(rec.id), status=rec.status)
    _audit(db, ctx, "evolution.proposal.sandbox", p, sandbox_run=str(rec.id), status=rec.status, code_sha256=sha)
    data = res.model_dump()
    data.update(id=rec.id, purpose="evolution", code_sha256=sha, created_by=ctx.user_id, created_at=rec.created_at,
                finished_at=rec.finished_at)
    return SandboxRunOut(**data)


# ------------------------------------------------------------------ review / approval / rejection
def record_review(db: Session, ctx: AuthContext, pid: uuid.UUID, body: SecurityReviewIn) -> ProposalOut:
    p = get(db, ctx, pid)
    if Stage(p.stage) != Stage.security_review:
        raise Conflict(f"Security review can only be recorded at stage security_review, not '{p.stage}'")
    if ctx.user_id == p.proposed_by:
        raise Forbidden("Reviewer must differ from the proposer", code="forbidden")
    scan_out = security.scan_text(db, ctx, json.dumps(p.change, default=str), source="evolution.review",
                                  resource_ref=str(p.id))
    auto = [{"rule": f.rule, "verdict": scan_out.verdict.value} for f in scan_out.findings]
    if body.verdict == "pass" and scan_out.verdict == ScanVerdict.blocked:
        raise Conflict("Cannot record a passing review: the injection scanner blocked this candidate",
                       details={"auto_findings": auto})
    rev = EvoSecurityReview(tenant_id=ctx.tenant_id, proposal_id=p.id, reviewer_id=ctx.user_id, verdict=body.verdict,
                            findings=list(body.findings), auto_findings=auto, notes=body.notes,
                            proposal_hash=p.proposal_hash)
    db.add(rev)
    db.flush()
    p.security_review_id = rev.id
    _hist(p, ctx, Stage.security_review, f"security review: {body.verdict}", review=str(rev.id))
    _audit(db, ctx, "evolution.proposal.security_review", p, verdict=body.verdict, findings=len(body.findings))
    return out(p)


def approve(db: Session, ctx: AuthContext, pid: uuid.UUID, body: ApproveIn) -> ProposalOut:
    p = get(db, ctx, pid)
    if Stage(p.stage) != Stage.security_review:
        raise Conflict(f"Approval requires stage security_review, not '{p.stage}'")
    if ctx.user_id == p.proposed_by:
        raise Forbidden("The proposer can never approve their own proposal", code="forbidden")
    rev = db.execute(select(EvoSecurityReview).where(EvoSecurityReview.id == p.security_review_id,
                                                     EvoSecurityReview.tenant_id == ctx.tenant_id)
                     ).scalars().first() if p.security_review_id else None
    if rev is None or rev.verdict != "pass" or rev.proposal_hash != p.proposal_hash:
        raise Conflict("Gate not met: " + GATES[Stage.approval])
    a = security.get_approval(db, ctx, body.approval_id)
    now = utcnow()
    if a.status != "approved" or a.expires_at <= now or a.decided_by is None:
        raise Conflict(f"Approval is '{a.status}' (needs a decided, unexpired, unconsumed approval)")
    requester = ctx.model_copy(update={"user_id": a.requested_by})
    bound = security.fingerprint(requester, APPROVAL_ACTION, approval_resource(p.id), approval_context(p))
    if a.action != APPROVAL_ACTION or a.resource != approval_resource(p.id) or a.fingerprint != bound:
        raise Forbidden("Approval is not bound to this exact proposal", code="forbidden")
    if a.decided_by == p.proposed_by:
        raise Forbidden("The proposer cannot be the decider of the bound approval", code="forbidden")
    p.approval_id, p.approved_by = a.id, a.decided_by
    _set_stage(p, ctx, Stage.approval, body.note, approval_id=str(a.id), decided_by=str(a.decided_by))
    db.flush()
    _audit(db, ctx, "evolution.proposal.approve", p, approval_id=str(a.id), deployable=p.kind != "code")
    return out(p)


def reject(db: Session, ctx: AuthContext, pid: uuid.UUID, body: RejectIn) -> ProposalOut:
    p = get(db, ctx, pid)
    p.rejection_reason = body.reason
    _set_stage(p, ctx, Stage.rejected, body.reason)
    db.flush()
    _audit(db, ctx, "evolution.proposal.reject", p)
    return out(p)


# ------------------------------------------------------------------ evidence
def evidence(db: Session, ctx: AuthContext, pid: uuid.UUID) -> EvidenceOut:
    p = get(db, ctx, pid)
    ids = [uuid.UUID(x) for x in p.observation_ids]
    obs = db.execute(select(EvoObservation).where(EvoObservation.tenant_id == ctx.tenant_id,
                                                  EvoObservation.id.in_(ids))).scalars()
    rev = db.execute(select(EvoSecurityReview).where(EvoSecurityReview.id == p.security_review_id,
                                                     EvoSecurityReview.tenant_id == ctx.tenant_id)
                     ).scalars().first() if p.security_review_id else None
    sb = db.execute(select(EvoSandboxRun).where(EvoSandboxRun.id == p.sandbox_run_id,
                                                EvoSandboxRun.tenant_id == ctx.tenant_id)
                    ).scalars().first() if p.sandbox_run_id else None
    return EvidenceOut(
        proposal_id=p.id, observations=[obs_out(o) for o in obs], baseline=p.baseline_snapshot,
        candidate=p.candidate_snapshot, comparison=p.comparison,
        security_review=None if rev is None else {
            "id": str(rev.id), "reviewer_id": str(rev.reviewer_id), "verdict": rev.verdict, "findings": rev.findings,
            "auto_findings": rev.auto_findings, "notes": rev.notes, "proposal_hash": rev.proposal_hash,
            "stale": rev.proposal_hash != p.proposal_hash, "at": rev.created_at.isoformat()},
        sandbox=None if sb is None else {"id": str(sb.id), "status": sb.status, "code_sha256": sb.code_sha256,
                                         "result": sb.result},
        stage_history=list(p.history))


# ------------------------------------------------------------------ hooks for evo_release (later module)
@dataclass(frozen=True)
class ApprovedCandidate:
    proposal_id: uuid.UUID
    kind: str
    target: str
    change: dict[str, Any]
    proposal_hash: str
    approval_id: uuid.UUID
    proposed_by: uuid.UUID
    deployable: bool
    stage: str


def get_approved_candidate(db: Session, ctx: AuthContext, pid: uuid.UUID) -> ApprovedCandidate:
    """For evo_release: refuses anything not APPROVED, code candidates, or without a bound approval id."""
    p = get(db, ctx, pid)
    if Stage(p.stage) != Stage.approval or p.approval_id is None:
        raise Conflict(f"Proposal is at stage '{p.stage}', not approved")
    if CandidateKind(p.kind) not in DEPLOYABLE_KINDS:
        raise Conflict("Code candidates are sandbox-only and can never be deployed")
    if proposal_hash(p) != p.proposal_hash:
        raise Conflict("Proposal content changed after approval")
    return ApprovedCandidate(p.id, p.kind, p.target, dict(p.change), p.proposal_hash, p.approval_id, p.proposed_by,
                             True, p.stage)


def _mark(db: Session, ctx: AuthContext, pid: uuid.UUID, to: Stage, note: str, release_id: uuid.UUID | None) -> None:
    p = get(db, ctx, pid)
    if CandidateKind(p.kind) not in DEPLOYABLE_KINDS:
        raise Conflict("Code candidates are sandbox-only and can never be deployed")
    _set_stage(p, ctx, to, note, release_id=str(release_id) if release_id else None)
    if release_id is not None:
        p.release_id = release_id
    db.flush()
    _audit(db, ctx, f"evolution.proposal.{to.value}", p, release_id=str(release_id) if release_id else None)


def mark_deployed(db: Session, ctx: AuthContext, pid: uuid.UUID, release_id: uuid.UUID) -> None:
    _mark(db, ctx, pid, Stage.deployment, "release started", release_id)


def mark_monitoring(db: Session, ctx: AuthContext, pid: uuid.UUID) -> None:
    _mark(db, ctx, pid, Stage.monitoring, "release active", None)


def mark_completed(db: Session, ctx: AuthContext, pid: uuid.UUID) -> None:
    _mark(db, ctx, pid, Stage.completed, "monitoring finished", None)


def mark_rolled_back(db: Session, ctx: AuthContext, pid: uuid.UUID, reason: str = "rolled back") -> None:
    _mark(db, ctx, pid, Stage.rolled_back, reason, None)
