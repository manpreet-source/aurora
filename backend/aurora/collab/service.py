"""collab service: the five collaboration modes, enforced through security policy + bound single-use approvals.

Rules (docs/CONTRACT.md collab):
* the model/proposer is never the authority: approver != proposer, always;
* a requested mode can only be equal or stricter than the configured one (it can never loosen it);
* mode 4 (execute_low_risk) auto-approves ONLY when the security decision is `allow` at risk `low`; otherwise it is
  downgraded to mode 5 (`effective_mode`);
* modes 1/2 never execute; execution needs a registered executor, else 503 `unavailable` (nothing is faked);
* expert input enters memory as unverified + tagged/labelled `expert_attested` (self-declared credentials, not verified).
"""

from __future__ import annotations

import logging
import re
import uuid
from collections.abc import Callable
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from .. import registry
from ..audit import service as audit
from ..clock import utcnow
from ..contracts.collab import (
    CollabMode,
    CollabSettingsIn,
    CollabSettingsOut,
    ExpertInputIn,
    ExpertInputOut,
    FeedbackIn,
    FeedbackOut,
    ModeOut,
    ProposalCreate,
    ProposalDecisionIn,
    ProposalOut,
    ProposalStatus,
    ReviewItemOut,
    ReviewKind,
    ReviewResolveIn,
    ReviewStatus,
)
from ..contracts.common import AuthContext, RiskLevel
from ..contracts.memory import MemoryCreate, RecordKind, RecordStatus, SourceRef, Verification
from ..contracts.protocols import SERVICE_TOOL_GATEWAY
from ..contracts.security import ApprovalStatus, Decision
from ..errors import (
    AppError,
    ApprovalRequired,
    Conflict,
    Forbidden,
    NotFound,
    PolicyDenied,
    SystemStopped,
    Unavailable,
    ValidationFailed,
)
from ..ids import new_id
from ..memory import service as memory
from ..pagination import paginate
from ..security import service as security
from .models import CollabExpertInput, CollabFeedback, CollabProposal, CollabReviewItem, CollabSettings

log = logging.getLogger("aurora.collab")

EXECUTOR_PLUGIN_KIND = "collab_executor"  # plugin name == exact security action; impl(db, ctx, payload) -> dict
FEEDBACK_TARGETS = frozenset({"message", "agent_run", "proposal", "research_hypothesis", "eval_item", "tool_execution"})
_ACTION_RE = re.compile(r"^[a-z0-9_][a-z0-9_.:\-]{0,159}$")
_DOMAIN_RE = re.compile(r"^[a-z0-9_.\-]{1,60}$")
OPEN_STATUSES = (ProposalStatus.suggested, ProposalStatus.in_review, ProposalStatus.approval_pending)

MODES: tuple[ModeOut, ...] = (
    ModeOut(mode=CollabMode.suggest, label="AI suggests, human decides",
            description="The AI proposes; a human decides and acts. The AI never executes anything in this mode.",
            ai_may_execute=False, approval_required=False),
    ModeOut(mode=CollabMode.research_review, label="AI researches, human reviews",
            description="Findings stay untrusted until a human reviews them. Nothing is executed.",
            ai_may_execute=False, approval_required=False),
    ModeOut(mode=CollabMode.collaborate, label="Collaborate",
            description="Human and AI iterate on the same artifact; every AI change is a proposal a human decides.",
            ai_may_execute=True, approval_required=True),
    ModeOut(mode=CollabMode.execute_low_risk, label="AI executes approved low-risk actions",
            description="Only when the security policy decision is `allow` at LOW risk; anything else is downgraded to "
                        "mode 5. Settings can never loosen the security policy.",
            ai_may_execute=True, approval_required=False, max_risk_for_auto=RiskLevel.low),
    ModeOut(mode=CollabMode.propose_high_impact, label="AI proposes high-impact actions",
            description="Execution needs an explicit human approval bound to the exact action, each time.",
            ai_may_execute=True, approval_required=True),
)
# execution capability: a requested mode may never rank above the configured one
_RANK = {CollabMode.suggest: 0, CollabMode.research_review: 0, CollabMode.collaborate: 1,
         CollabMode.propose_high_impact: 1, CollabMode.execute_low_risk: 2}


def _audit(db: Session, ctx: AuthContext, action: str, rid: Any, outcome: str = "success", **details: Any) -> None:
    audit.record(db, ctx, action, resource_type=action.split(".")[1], resource_id=str(rid) if rid else None,
                 outcome=outcome, details=details)


# ------------------------------------------------------------------ settings

def get_settings(db: Session, ctx: AuthContext) -> CollabSettingsOut:
    row = db.execute(select(CollabSettings).where(CollabSettings.tenant_id == ctx.tenant_id)).scalar_one_or_none()
    if row is None:
        return CollabSettingsOut(default_mode=CollabMode.suggest, per_domain={})
    return CollabSettingsOut(default_mode=CollabMode(row.default_mode),
                             per_domain={k: CollabMode(v) for k, v in row.per_domain.items()})


def update_settings(db: Session, ctx: AuthContext, body: CollabSettingsIn) -> CollabSettingsOut:
    security.require_allowed(db, ctx, "collab.settings.update")
    if body.per_domain is not None:
        for k in body.per_domain:
            if not _DOMAIN_RE.match(k):
                raise ValidationFailed("Invalid domain key", details={"domain": k})
    row = db.execute(select(CollabSettings).where(CollabSettings.tenant_id == ctx.tenant_id)).scalar_one_or_none()
    if row is None:
        row = CollabSettings(tenant_id=ctx.tenant_id, default_mode=CollabMode.suggest.value, per_domain={})
        db.add(row)
    if body.default_mode is not None:
        row.default_mode = body.default_mode.value
    if body.per_domain is not None:
        row.per_domain = {k: v.value for k, v in body.per_domain.items()}
    row.updated_by = ctx.user_id
    db.flush()
    _audit(db, ctx, "collab.settings.update", row.id, default_mode=row.default_mode, per_domain=row.per_domain)
    return get_settings(db, ctx)


# ------------------------------------------------------------------ proposals

def proposal_out(p: CollabProposal) -> ProposalOut:
    return ProposalOut(
        id=p.id, mode=CollabMode(p.mode), effective_mode=CollabMode(p.effective_mode), domain=p.domain, title=p.title,
        summary=p.summary, action=p.action, payload=p.payload, risk_level=RiskLevel(p.risk_level),
        status=ProposalStatus(p.status), approval_id=p.approval_id, proposed_by=p.proposed_by,
        proposed_by_agent=p.proposed_by_agent, decided_by=p.decided_by, decision_note=p.decision_note,
        result=p.result, created_at=p.created_at, decided_at=p.decided_at)


def _get(db: Session, ctx: AuthContext, pid: uuid.UUID) -> CollabProposal:
    p = db.execute(select(CollabProposal).where(CollabProposal.id == pid,
                                                CollabProposal.tenant_id == ctx.tenant_id)).scalar_one_or_none()
    if p is None:
        raise NotFound("Proposal not found")
    return p


def get_proposal(db: Session, ctx: AuthContext, pid: uuid.UUID) -> ProposalOut:
    return proposal_out(_get(db, ctx, pid))


def list_proposals(db: Session, ctx: AuthContext, *, limit: int | None, cursor: str | None,
                   status: str | None = None, mode: str | None = None,
                   domain: str | None = None) -> tuple[list[ProposalOut], str | None]:
    stmt = select(CollabProposal).where(CollabProposal.tenant_id == ctx.tenant_id)
    if status:
        stmt = stmt.where(CollabProposal.status == status)
    if mode:
        stmt = stmt.where(CollabProposal.mode == mode)
    if domain:
        stmt = stmt.where(CollabProposal.domain == domain)
    rows, nxt = paginate(db, stmt, CollabProposal, limit=limit, cursor=cursor)
    return [proposal_out(r) for r in rows], nxt


def _resource(pid: uuid.UUID) -> str:
    return f"collab_proposal:{pid}"


def _as_proposer(ctx: AuthContext, p: CollabProposal) -> AuthContext:
    """Approvals are bound to the proposer; a reviewer who modifies a payload re-requests on the proposer's behalf."""
    return ctx.model_copy(update={"user_id": p.proposed_by})


def _discard_approval(db: Session, ctx: AuthContext, approval_id: uuid.UUID | None, note: str) -> None:
    if approval_id is None:
        return
    a = security.get_approval(db, ctx, approval_id)
    if a.status == ApprovalStatus.pending.value:
        security.decide_approval(db, ctx, approval_id, "reject", note)


def _route(db: Session, ctx: AuthContext, p: CollabProposal) -> None:
    """Set status/effective_mode/risk/approval of `p` from mode + security decision (ctx must be the proposer's)."""
    p.approval_id = None
    mode = CollabMode(p.effective_mode)
    open_status = ProposalStatus.suggested if mode == CollabMode.suggest else ProposalStatus.in_review
    if p.action is None:
        p.risk_level = RiskLevel.low.value
        if mode == CollabMode.execute_low_risk:
            p.effective_mode = CollabMode.propose_high_impact.value  # nothing to auto-execute
        p.status = open_status.value if mode != CollabMode.execute_low_risk else ProposalStatus.in_review.value
        return
    d = security.evaluate(db, ctx, p.action, _resource(p.id), p.payload)
    p.risk_level = d.risk_level.value
    if mode in (CollabMode.suggest, CollabMode.research_review):
        _discard_approval(db, ctx, d.approval_id, "collab mode never executes; approval not needed")
        if d.decision == Decision.deny:
            p.status, p.decision_note = ProposalStatus.rejected.value, _denied_note(d.reasons)
        else:
            p.status = open_status.value
        return
    if d.decision == Decision.deny:
        p.status, p.decision_note, p.decided_at = ProposalStatus.rejected.value, _denied_note(d.reasons), utcnow()
        return
    if mode == CollabMode.execute_low_risk:
        if d.decision == Decision.allow and d.risk_level == RiskLevel.low and d.approval_id is None:
            p.status = ProposalStatus.approved.value
            p.decision_note = "auto-approved: security policy decision is allow at low risk"
            p.decided_at = utcnow()
            return
        p.effective_mode = CollabMode.propose_high_impact.value  # downgraded: needs explicit human approval
    if d.decision == Decision.require_approval:
        p.approval_id, p.status = d.approval_id, ProposalStatus.approval_pending.value
    else:
        p.status = ProposalStatus.in_review.value


def _denied_note(reasons: list[str]) -> str:
    return "denied by security policy: " + "; ".join(reasons)[:500]


def create_proposal(db: Session, ctx: AuthContext, body: ProposalCreate) -> ProposalOut:
    security.require_allowed(db, ctx, "collab.proposal.create")
    if body.action is not None and not _ACTION_RE.match(body.action):
        raise ValidationFailed("Malformed action name", details={"field": "action"})
    cfg = get_settings(db, ctx)
    configured = cfg.per_domain.get(body.domain, cfg.default_mode)
    requested = body.mode or configured
    effective = configured if _RANK[requested] > _RANK[configured] else requested  # never loosen
    p = CollabProposal(id=new_id(), tenant_id=ctx.tenant_id, mode=requested.value, effective_mode=effective.value,
                       domain=body.domain, title=body.title, summary=body.summary, action=body.action,
                       payload=body.payload, risk_level=RiskLevel.low.value, status=ProposalStatus.in_review.value,
                       proposed_by=ctx.user_id, proposed_by_agent=body.proposed_by_agent)
    _route(db, ctx, p)
    db.add(p)
    db.flush()
    _audit(db, ctx, "collab.proposal.create", p.id, mode=p.mode, effective_mode=p.effective_mode, target_action=p.action,
           status=p.status, risk=p.risk_level, payload_keys=sorted(p.payload)[:20], downgraded=requested != effective)
    return proposal_out(p)


def decide_proposal(db: Session, ctx: AuthContext, pid: uuid.UUID, body: ProposalDecisionIn) -> ProposalOut:
    p = _get(db, ctx, pid)
    if p.status not in {s.value for s in OPEN_STATUSES}:
        raise Conflict(f"Proposal is {p.status}", details={"status": p.status})
    if p.proposed_by == ctx.user_id:
        _audit(db, ctx, "collab.proposal.decide", p.id, outcome="denied", reason="self_approval")
        db.commit()
        raise Forbidden("The proposer cannot decide their own proposal")
    if (body.decision == "modify") != (body.modified_payload is not None):
        raise ValidationFailed("modified_payload is required with, and only allowed for, `modify`")
    now = utcnow()
    if p.approval_id is not None:
        a = security.get_approval(db, ctx, p.approval_id)
        if a.status == ApprovalStatus.expired.value:
            p.status, p.decision_note, p.decided_at = ProposalStatus.expired.value, "bound approval expired", now
            _audit(db, ctx, "collab.proposal.decide", p.id, outcome="failure", reason="approval_expired")
            return proposal_out(p)
    if body.decision == "approve":
        if p.approval_id is not None:
            security.decide_approval(db, ctx, p.approval_id, "approve", body.note)
        p.status = ProposalStatus.approved.value
    elif body.decision == "reject":
        _discard_approval(db, ctx, p.approval_id, body.note or "rejected by reviewer")
        p.status = ProposalStatus.rejected.value
    else:  # modify: new payload => new hash => the old approval is voided and a fresh one is requested
        _discard_approval(db, ctx, p.approval_id, "superseded by a modified payload")
        p.payload = body.modified_payload or {}
        _route(db, _as_proposer(ctx, p), p)
        if p.status == ProposalStatus.rejected.value:
            p.decided_at = now
    p.decided_by, p.decision_note = ctx.user_id, body.note or p.decision_note
    if body.decision != "modify":
        p.decided_at = now
    db.flush()
    _audit(db, ctx, "collab.proposal.decide", p.id, decision=body.decision, status=p.status,
           approval_id=str(p.approval_id) if p.approval_id else None)
    return proposal_out(p)


def _resolve_executor(action: str) -> Callable[[Session, AuthContext, dict[str, Any]], dict[str, Any]] | None:
    fn = registry.get_plugin(EXECUTOR_PLUGIN_KIND, action)
    if fn is not None:
        return fn  # type: ignore[no-any-return]
    if action.startswith("tool.invoke."):
        gw = registry.get_service(SERVICE_TOOL_GATEWAY)
        if gw is None:
            return None
        tool = action.removeprefix("tool.invoke.")

        def run(db: Session, ctx: AuthContext, payload: dict[str, Any]) -> dict[str, Any]:
            res = gw.execute(db, ctx, tool, dict(payload.get("args", {})))
            return {"tool_status": str(res.status), "output": res.output, "error": res.error, "untrusted": True}
        return run
    return None


def execute_proposal(db: Session, ctx: AuthContext, pid: uuid.UUID) -> ProposalOut:
    p = _get(db, ctx, pid)
    mode = CollabMode(p.effective_mode)
    if mode in (CollabMode.suggest, CollabMode.research_review):
        raise Conflict(f"Mode {mode.value} never lets the AI execute; a human acts on the decision",
                       details={"effective_mode": mode.value})
    if p.status != ProposalStatus.approved.value:
        raise Conflict(f"Only approved proposals can be executed (status: {p.status})", details={"status": p.status})
    if p.action is None:
        raise Conflict("Proposal has no action to execute")
    if p.proposed_by != ctx.user_id:
        raise Forbidden("Only the proposer's session may execute (approvals are bound to the requester)")
    executor = _resolve_executor(p.action)
    if executor is None:
        raise Unavailable("No executor is registered for this action; nothing was executed",
                          details={"action": p.action})
    # Re-checks policy/STOP and spends the exact-bound single-use approval (raises ApprovalRequired/PolicyDenied).
    d = security.require_allowed(db, ctx, p.action, _resource(p.id), p.payload)
    if mode == CollabMode.execute_low_risk and d.risk_level != RiskLevel.low:
        raise Conflict("Risk is no longer low; mode 4 cannot execute this", details={"risk_level": d.risk_level.value})
    res = db.execute(update(CollabProposal).where(
        CollabProposal.id == p.id, CollabProposal.tenant_id == ctx.tenant_id,
        CollabProposal.status == ProposalStatus.approved.value).values(status=ProposalStatus.executed.value))
    if res.rowcount != 1:  # type: ignore[attr-defined]
        raise Conflict("Proposal was already executed")
    db.expire_all()
    p = _get(db, ctx, pid)
    try:
        out = executor(db, ctx, p.payload)
        p.result = {"executed": True, "output": out}
    except (ApprovalRequired, SystemStopped, PolicyDenied):
        raise
    except Exception as exc:  # noqa: BLE001 - executor failure is recorded, never swallowed silently
        log.warning("collab executor failed for %s: %s", p.action, type(exc).__name__)
        p.status = ProposalStatus.failed.value
        p.result = {"executed": False, "error": type(exc).__name__ if not isinstance(exc, AppError) else exc.message}
    db.flush()
    _audit(db, ctx, "collab.proposal.execute", p.id, outcome="success" if p.status == "executed" else "failure",
           target_action=p.action, status=p.status)
    return proposal_out(p)


# ------------------------------------------------------------------ feedback

def feedback_out(f: CollabFeedback) -> FeedbackOut:
    return FeedbackOut(id=f.id, target_type=f.target_type, target_id=f.target_id, rating=f.rating, comment=f.comment,
                       labels=list(f.labels), correctness=f.correctness, created_by=f.created_by,
                       created_at=f.created_at)


def create_feedback(db: Session, ctx: AuthContext, body: FeedbackIn) -> FeedbackOut:
    security.require_allowed(db, ctx, "collab.feedback.create")
    if body.target_type not in FEEDBACK_TARGETS:
        raise ValidationFailed("Unknown target_type", details={"allowed": sorted(FEEDBACK_TARGETS)})
    if body.target_type == "proposal":
        try:
            _get(db, ctx, uuid.UUID(body.target_id))
        except ValueError as exc:
            raise ValidationFailed("target_id must be a proposal UUID") from exc
    f = CollabFeedback(tenant_id=ctx.tenant_id, target_type=body.target_type, target_id=body.target_id,
                       rating=body.rating, comment=body.comment, labels=sorted({x.strip()[:40] for x in body.labels if x.strip()}),
                       correctness=body.correctness, created_by=ctx.user_id)
    db.add(f)
    db.flush()
    _audit(db, ctx, "collab.feedback.create", f.id, target_type=f.target_type, target_id=f.target_id, rating=f.rating,
           correctness=f.correctness, comment_size=len(f.comment or ""))
    return feedback_out(f)


def list_feedback(db: Session, ctx: AuthContext, *, limit: int | None, cursor: str | None,
                  target_type: str | None = None, target_id: str | None = None) -> tuple[list[FeedbackOut], str | None]:
    stmt = select(CollabFeedback).where(CollabFeedback.tenant_id == ctx.tenant_id)
    if target_type:
        stmt = stmt.where(CollabFeedback.target_type == target_type)
    if target_id:
        stmt = stmt.where(CollabFeedback.target_id == target_id)
    rows, nxt = paginate(db, stmt, CollabFeedback, limit=limit, cursor=cursor)
    return [feedback_out(r) for r in rows], nxt


def graded_feedback(db: Session, ctx: AuthContext, *, target_type: str | None = None) -> list[FeedbackOut]:
    """Feedback with an explicit ground-truth `correctness` judgement: read by `cognitive` (calibration source
    `collab_feedback`) through this service function."""
    stmt = select(CollabFeedback).where(CollabFeedback.tenant_id == ctx.tenant_id,
                                        CollabFeedback.correctness.is_not(None))
    if target_type:
        stmt = stmt.where(CollabFeedback.target_type == target_type)
    return [feedback_out(r) for r in db.execute(stmt.order_by(CollabFeedback.created_at)).scalars()]


# ------------------------------------------------------------------ expert knowledge

def create_expert_input(db: Session, ctx: AuthContext, body: ExpertInputIn) -> ExpertInputOut:
    security.require_allowed(db, ctx, "collab.expert.create")
    domain = body.domain.strip().lower()
    note = f"expert_attested: self-declared credentials, NOT verified by Aurora (domain: {domain})"
    meta: dict[str, Any] = {"label": "expert_attested", "domain": domain, "references": body.references,
                            "credentials_note": body.credentials_note, "credentials_verified": False,
                            "submitted_by": str(ctx.user_id)}
    mem = MemoryCreate(content=body.content, kind=RecordKind.fact, source=SourceRef(type="user", note=note),
                       verification=Verification.unverified, tags=["expert_attested", f"domain:{domain}"],
                       metadata=meta, shared=False)
    record_id: uuid.UUID | None = None
    verification, status, sha = Verification.unverified.value, "rejected", ""
    try:
        rec, _ = memory.create_record_ex(db, ctx, mem)
        record_id, verification = rec.id, rec.verification.value
        status = "quarantined" if rec.status == RecordStatus.quarantined else "stored"
    except (ApprovalRequired, SystemStopped):
        raise
    except (Forbidden, PolicyDenied, ValidationFailed) as exc:
        log.info("expert input rejected by memory: %s", exc.code)
    row = CollabExpertInput(tenant_id=ctx.tenant_id, memory_record_id=record_id, domain=domain,
                            verification=verification, status=status, content_sha256=sha or _sha(body.content),
                            credentials_note=body.credentials_note, created_by=ctx.user_id)
    db.add(row)
    db.flush()
    _audit(db, ctx, "collab.expert.create", row.id, domain=domain, status=status, memory_record_id=str(record_id),
           content_sha256=row.content_sha256, size=len(body.content))
    return ExpertInputOut(id=row.id, memory_record_id=record_id, verification=verification, domain=domain,
                          status=status, created_at=row.created_at)


def _sha(text: str) -> str:
    import hashlib

    return hashlib.sha256(text.encode()).hexdigest()


# ------------------------------------------------------------------ review queue

def review_out(r: CollabReviewItem) -> ReviewItemOut:
    return ReviewItemOut(id=r.id, kind=ReviewKind(r.kind), status=ReviewStatus(r.status), title=r.title,
                         summary=r.summary, ref_module=r.ref_module, ref_id=r.ref_id, evidence=list(r.evidence),
                         requested_by=r.requested_by, resolved_by=r.resolved_by, resolution_note=r.resolution_note,
                         created_at=r.created_at, resolved_at=r.resolved_at)


def enqueue_review(db: Session, ctx: AuthContext, *, kind: ReviewKind | str, title: str, summary: str,
                   ref_module: str, ref_id: str, evidence: list[dict[str, Any]] | None = None) -> ReviewItemOut:
    """Used by research_lab / discovery / learning_validation. Idempotent per pending (kind, ref_module, ref_id).
    Review content is untrusted data; it never grants anything."""
    k = ReviewKind(kind)
    existing = db.execute(select(CollabReviewItem).where(
        CollabReviewItem.tenant_id == ctx.tenant_id, CollabReviewItem.kind == k.value,
        CollabReviewItem.ref_module == ref_module, CollabReviewItem.ref_id == ref_id,
        CollabReviewItem.status.in_([ReviewStatus.pending.value, ReviewStatus.needs_work.value]))).scalars().first()
    if existing is not None:
        return review_out(existing)
    r = CollabReviewItem(tenant_id=ctx.tenant_id, kind=k.value, status=ReviewStatus.pending.value, title=title[:300],
                         summary=summary[:4000], ref_module=ref_module[:60], ref_id=str(ref_id)[:80],
                         evidence=list(evidence or [])[:50], requested_by=ctx.user_id)
    db.add(r)
    db.flush()
    _audit(db, ctx, "collab.review.request", r.id, kind=k.value, ref_module=ref_module, ref_id=str(ref_id))
    registry.emit("review.requested", {"tenant_id": str(ctx.tenant_id), "review_id": str(r.id), "kind": k.value})
    return review_out(r)


def list_review_queue(db: Session, ctx: AuthContext, *, limit: int | None, cursor: str | None,
                      status: str | None = None, kind: str | None = None) -> tuple[list[ReviewItemOut], str | None]:
    stmt = select(CollabReviewItem).where(CollabReviewItem.tenant_id == ctx.tenant_id)
    if status:
        stmt = stmt.where(CollabReviewItem.status == status)
    if kind:
        stmt = stmt.where(CollabReviewItem.kind == kind)
    rows, nxt = paginate(db, stmt, CollabReviewItem, limit=limit, cursor=cursor)
    return [review_out(r) for r in rows], nxt


REVIEW_RESOLVER_PLUGIN = "review_resolver"  # registry plugin kind: name = ref_module, impl(db, ctx, ref_id, outcome, note)


def resolve_review(db: Session, ctx: AuthContext, rid: uuid.UUID, body: ReviewResolveIn) -> ReviewItemOut:
    r = db.execute(select(CollabReviewItem).where(CollabReviewItem.id == rid,
                                                  CollabReviewItem.tenant_id == ctx.tenant_id)).scalar_one_or_none()
    if r is None:
        raise NotFound("Review item not found")
    if body.outcome == ReviewStatus.pending:
        raise ValidationFailed("outcome must be accepted, rejected or needs_work")
    if r.status not in (ReviewStatus.pending.value, ReviewStatus.needs_work.value):
        raise Conflict(f"Review item is already {r.status}", details={"status": r.status})
    if r.requested_by == ctx.user_id:
        _audit(db, ctx, "collab.review.resolve", r.id, outcome="denied", reason="self_review")
        db.commit()
        raise Forbidden("The requester cannot resolve their own review item")
    r.status, r.resolved_by, r.resolution_note = body.outcome.value, ctx.user_id, body.note
    r.resolved_at = utcnow()
    db.flush()
    _audit(db, ctx, "collab.review.resolve", r.id, outcome_status=r.status, kind=r.kind, ref_module=r.ref_module,
           ref_id=r.ref_id)
    resolver = registry.get_plugin(REVIEW_RESOLVER_PLUGIN, r.ref_module)  # owner module acts on the outcome (same txn)
    if resolver is not None:
        resolver(db, ctx, r.ref_id, r.status, body.note)
    return review_out(r)
