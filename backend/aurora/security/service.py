"""security service: policies, approvals, STOP, scanning. All DB access for the module lives here."""

from __future__ import annotations

import hashlib
import json
import logging
import threading
import time
import uuid
from datetime import timedelta
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..clock import utcnow
from ..contracts.common import AuthContext, RiskLevel
from ..contracts.policies import EXT_BUILTIN_POLICIES
from ..contracts.security import (
    ApprovalStatus,
    Decision,
    DecisionOut,
    EvaluateIn,
    PolicyCreate,
    PolicyUpdate,
    ScanOut,
    ScanVerdict,
    SecurityOverview,
    StopIn,
    StopScope,
    StopStateOut,
)
from ..errors import (
    ApprovalRequired,
    BadRequest,
    Conflict,
    Forbidden,
    InjectionBlocked,
    NotFound,
    PolicyDenied,
    SystemStopped,
)
from ..pagination import paginate
from . import scanners
from .models import SecurityApproval, SecurityFinding, SecurityPolicy, SecurityStop
from .policy import PolicySpec, evaluate_policies
from .risk import ACTION_RE, at_least, tool_allowlist

log = logging.getLogger("aurora.security")

APPROVAL_TTL = timedelta(hours=24)
STOP_CACHE_SECONDS = 1.0
_APPROVAL_ID_KEY = "approval_id"

# (name, pattern, risk, decision, locked, description)
BUILTIN_POLICIES: tuple[tuple[str, str, RiskLevel, Decision, bool, str], ...] = (
    ("chat-generate", "chat.generate", RiskLevel.low, Decision.allow, False, "Generate a chat reply"),
    ("chat-upload", "chat.upload", RiskLevel.low, Decision.allow, False, "Upload a file for chat context"),
    ("memory-read", "memory.read", RiskLevel.low, Decision.allow, False, "Read memory records"),
    ("memory-write", "memory.write", RiskLevel.low, Decision.allow, False, "Write memory (poisoning guard applies)"),
    ("memory-release", "memory.release", RiskLevel.medium, Decision.require_approval, False,
     "Release a quarantined memory record"),
    ("memory-purge", "memory.purge", RiskLevel.high, Decision.require_approval, False, "Purge memory records"),
    ("provider-manage", "provider.*", RiskLevel.medium, Decision.allow, False,
     "Provider configuration (RBAC providers:manage also required)"),
    ("budget-manage", "budget.*", RiskLevel.medium, Decision.allow, False, "Budget configuration"),
    ("settings-update", "settings.update", RiskLevel.medium, Decision.allow, False, "Change tenant settings"),
    ("task-noop", "task.run.system.noop", RiskLevel.low, Decision.allow, False, "Built-in timed no-op task"),
    ("task-llm-complete", "task.run.llm.complete", RiskLevel.medium, Decision.allow, False,
     "Built-in LLM completion task"),
    ("task-run-other", "task.run.*", RiskLevel.medium, Decision.require_approval, False,
     "Any task kind without a more specific policy needs approval"),
    ("network-external", "network.external.*", RiskLevel.high, Decision.require_approval, False,
     "Contacting an external host"),
    ("tool-invoke", "tool.invoke.*", RiskLevel.low, Decision.allow, False,
     "Allowlisted tools; allowlist risk HIGH+ still forces approval, unknown tools are denied"),
    ("code-exec-deny", "code.exec.*", RiskLevel.critical, Decision.deny, True, "Arbitrary code execution is denied"),
    ("shell-deny", "system.shell.*", RiskLevel.critical, Decision.deny, True, "Shell access is denied"),
)
# Phase 2-9 action families (contracts/policies.py is the single source; additive, seeded lazily per tenant).
BUILTIN_POLICIES = BUILTIN_POLICIES + EXT_BUILTIN_POLICIES


# ------------------------------------------------------------------ helpers

def _audit(db: Session, ctx: AuthContext | None, action: str, *, resource_type: str | None = None,
           resource_id: str | None = None, outcome: str = "success", details: dict[str, Any] | None = None,
           tenant_id: uuid.UUID | None = None) -> None:
    try:
        from ..audit import service as audit_service  # lower layer, lazily imported
    except ModuleNotFoundError:
        log.warning("audit module unavailable; security event not audited: %s", action)
        return
    audit_service.record(db, ctx, action, resource_type=resource_type, resource_id=resource_id, outcome=outcome,
                         details=scanners.redact_value(details or {}), tenant_id=tenant_id)  # type: ignore[arg-type]


def fingerprint(ctx: AuthContext, action: str, resource: str | None, context: dict[str, Any] | None) -> str:
    """Binds an approval to exact tenant + requester + action + target + parameters."""
    params = {k: v for k, v in (context or {}).items() if k != _APPROVAL_ID_KEY}
    raw = json.dumps({"t": str(ctx.tenant_id), "u": str(ctx.user_id), "a": action, "r": resource, "p": params},
                     sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(raw.encode()).hexdigest()


# ------------------------------------------------------------------ policies

def ensure_defaults(db: Session, tenant_id: uuid.UUID) -> None:
    """Seed missing builtin policies for the tenant (idempotent, race-safe)."""
    have = set(db.execute(select(SecurityPolicy.name).where(SecurityPolicy.tenant_id == tenant_id,
                                                           SecurityPolicy.builtin.is_(True))).scalars())
    for name, pat, risk, dec, locked, desc in BUILTIN_POLICIES:
        if name in have:
            continue
        try:
            with db.begin_nested():
                db.add(SecurityPolicy(tenant_id=tenant_id, name=name, action_pattern=pat, risk_level=risk.value,
                                      decision=dec.value, description=desc, enabled=True, builtin=True,
                                      locked=locked))
                db.flush()
        except IntegrityError:
            log.debug("builtin policy %s already seeded concurrently", name)


def policy_out(p: SecurityPolicy) -> dict[str, Any]:
    return {"id": p.id, "name": p.name, "action_pattern": p.action_pattern, "risk_level": RiskLevel(p.risk_level),
            "decision": Decision(p.decision), "description": p.description or "", "enabled": p.enabled,
            "builtin": p.builtin, "updated_at": p.updated_at}


def list_policies(db: Session, ctx: AuthContext) -> list[SecurityPolicy]:
    ensure_defaults(db, ctx.tenant_id)
    return list(db.execute(select(SecurityPolicy).where(SecurityPolicy.tenant_id == ctx.tenant_id)
                           .order_by(SecurityPolicy.name)).scalars())


def _validate_pattern(pattern: str, decision: Decision) -> None:
    if not all(ch.isascii() and (ch.isalnum() or ch in "_.:-*?") for ch in pattern):
        raise BadRequest("Pattern may only contain a-z, 0-9, '_', '.', ':', '-' and the wildcards '*' and '?'")
    if decision == Decision.allow and not any(ch.isalnum() for ch in pattern):
        raise BadRequest("An allow policy must contain literal characters (a bare wildcard would defeat default-deny)")


_PROTECTED_PREFIXES = ("sandbox", "network", "backup", "hf")


def create_policy(db: Session, ctx: AuthContext, body: PolicyCreate) -> SecurityPolicy:
    ensure_defaults(db, ctx.tenant_id)
    _validate_pattern(body.action_pattern, body.decision)
    pat = body.action_pattern.lower()
    if body.decision == Decision.allow and pat.startswith(_PROTECTED_PREFIXES):
        # a more specific tenant ALLOW would otherwise beat the locked builtin approval/deny policies
        raise Conflict("Tenant policies cannot allow instance-level capabilities (sandbox/network/backup/hf)")
    exists = db.execute(select(SecurityPolicy.id).where(SecurityPolicy.tenant_id == ctx.tenant_id,
                                                        SecurityPolicy.name == body.name)).first()
    if exists:
        raise Conflict("A policy with this name already exists")
    p = SecurityPolicy(tenant_id=ctx.tenant_id, name=body.name, action_pattern=body.action_pattern.lower(),
                       risk_level=body.risk_level.value, decision=body.decision.value,
                       description=body.description, enabled=True, builtin=False, locked=False)
    db.add(p)
    db.flush()
    _audit(db, ctx, "security.policy.create", resource_type="security_policy", resource_id=str(p.id),
           details={"name": p.name, "pattern": p.action_pattern, "decision": p.decision, "risk": p.risk_level})
    return p


# Instance-level capabilities (host code execution, external egress) must not be loosenable by tenant roles.
_FORCE_LOCKED = frozenset({"sandbox-run-eval", "sandbox-run-other", "sandbox-container-only", "net-research",
                           "net-hf-metadata", "net-webhook"})


def update_policy(db: Session, ctx: AuthContext, policy_id: uuid.UUID, body: PolicyUpdate) -> SecurityPolicy:
    ensure_defaults(db, ctx.tenant_id)
    p = db.execute(select(SecurityPolicy).where(SecurityPolicy.id == policy_id,
                                                SecurityPolicy.tenant_id == ctx.tenant_id)).scalar_one_or_none()
    if p is None:
        raise NotFound("Policy not found")
    changes = body.model_dump(exclude_unset=True)
    if (p.locked or (p.builtin and p.name in _FORCE_LOCKED)) and any(k in changes for k in ("decision", "enabled", "risk_level")):
        raise Conflict("This builtin safety policy is locked and cannot be loosened or disabled")
    if "decision" in changes and changes["decision"] is not None:
        _validate_pattern(p.action_pattern, changes["decision"])
    before = {"decision": p.decision, "risk": p.risk_level, "enabled": p.enabled}
    if body.risk_level is not None:
        p.risk_level = body.risk_level.value
    if body.decision is not None:
        p.decision = body.decision.value
    if body.enabled is not None:
        p.enabled = body.enabled
    if body.description is not None:
        p.description = body.description
    p.updated_at = utcnow()
    db.flush()
    _audit(db, ctx, "security.policy.update", resource_type="security_policy", resource_id=str(p.id),
           details={"name": p.name, "before": before,
                    "after": {"decision": p.decision, "risk": p.risk_level, "enabled": p.enabled}})
    return p


# ------------------------------------------------------------------ STOP

_stop_cache: dict[tuple[int, uuid.UUID], tuple[float, StopStateOut]] = {}
_stop_lock = threading.Lock()
_stop_gen = 0  # bumped on every engage/release/clear: a load that raced with a change must not repopulate the cache


def _ckey(db: Session, tenant_id: uuid.UUID) -> tuple[int, uuid.UUID]:
    return (id(db.get_bind()), tenant_id)


def clear_stop_cache() -> None:
    global _stop_gen
    with _stop_lock:
        _stop_cache.clear()
        _stop_gen += 1


def _load_stop(db: Session, tenant_id: uuid.UUID) -> StopStateOut:
    row = db.execute(select(SecurityStop).where(SecurityStop.tenant_id == tenant_id)).scalar_one_or_none()
    if row is None or not row.active:
        return StopStateOut(active=False)
    return StopStateOut(active=True, scope=StopScope(row.scope or "all"), reason=row.reason,
                        engaged_by=row.engaged_by, engaged_at=row.engaged_at)


def stop_state(db: Session, ctx: AuthContext, *, use_cache: bool = False) -> StopStateOut:
    key = _ckey(db, ctx.tenant_id)
    if use_cache:
        with _stop_lock:
            hit = _stop_cache.get(key)
        if hit and time.monotonic() - hit[0] < STOP_CACHE_SECONDS:
            return hit[1]
    with _stop_lock:
        gen = _stop_gen
    state = _load_stop(db, ctx.tenant_id)
    with _stop_lock:
        if gen == _stop_gen:  # no engage/release happened while we were reading: safe to cache
            _stop_cache[key] = (time.monotonic(), state)
    return state


def stop_blocks(state: StopStateOut, scope: StopScope) -> bool:
    """A STOP blocks the requested scope when it is `all` or the same scope."""
    return state.active and (state.scope == StopScope.all or state.scope == scope)


def assert_not_stopped(db: Session, ctx: AuthContext, scope: StopScope = StopScope.all) -> None:
    """Raise SystemStopped if a STOP covering `scope` is engaged. Cached <= 1 s (this process: invalidated at once)."""
    state = stop_state(db, ctx, use_cache=True)
    if stop_blocks(state, scope):
        raise SystemStopped("System is stopped", details={"scope": state.scope, "reason": state.reason})


def engage_stop(db: Session, ctx: AuthContext, body: StopIn) -> StopStateOut:
    row = db.execute(select(SecurityStop).where(SecurityStop.tenant_id == ctx.tenant_id)).scalar_one_or_none()
    now = utcnow()
    if row is None:
        row = SecurityStop(tenant_id=ctx.tenant_id)
        db.add(row)
    row.active, row.scope, row.reason = True, body.scope.value, body.reason
    row.engaged_by, row.engaged_at = ctx.user_id, now
    db.flush()
    _audit(db, ctx, "security.stop.engage", resource_type="stop", details={"scope": body.scope.value,
                                                                           "reason": body.reason})
    db.commit()  # STOP must be durable and visible immediately, independent of later request failures
    clear_stop_cache()
    return stop_state(db, ctx)


def release_stop(db: Session, ctx: AuthContext) -> StopStateOut:
    row = db.execute(select(SecurityStop).where(SecurityStop.tenant_id == ctx.tenant_id)).scalar_one_or_none()
    if row is not None and row.active:
        row.active, row.scope, row.reason = False, None, None
        db.flush()
        _audit(db, ctx, "security.stop.release", resource_type="stop")
        db.commit()
        clear_stop_cache()
    return stop_state(db, ctx)


# ------------------------------------------------------------------ approvals

def _expire_stale(db: Session, tenant_id: uuid.UUID) -> None:
    db.execute(update(SecurityApproval).where(
        SecurityApproval.tenant_id == tenant_id,
        SecurityApproval.status.in_([ApprovalStatus.pending.value, ApprovalStatus.approved.value]),
        SecurityApproval.expires_at <= utcnow()).values(status=ApprovalStatus.expired.value))
    db.flush()
    db.expire_all()


def _get_approval(db: Session, ctx: AuthContext, approval_id: uuid.UUID) -> SecurityApproval:
    _expire_stale(db, ctx.tenant_id)
    a = db.execute(select(SecurityApproval).where(SecurityApproval.id == approval_id,
                                                  SecurityApproval.tenant_id == ctx.tenant_id)).scalar_one_or_none()
    if a is None:
        raise NotFound("Approval not found")
    return a


def get_approval(db: Session, ctx: AuthContext, approval_id: uuid.UUID) -> SecurityApproval:
    return _get_approval(db, ctx, approval_id)


def list_approvals(db: Session, ctx: AuthContext, *, limit: int | None, cursor: str | None,
                   status: ApprovalStatus | None) -> tuple[list[SecurityApproval], str | None]:
    _expire_stale(db, ctx.tenant_id)
    stmt = select(SecurityApproval).where(SecurityApproval.tenant_id == ctx.tenant_id)
    if status is not None:
        stmt = stmt.where(SecurityApproval.status == status.value)
    return paginate(db, stmt, SecurityApproval, limit=limit, cursor=cursor)


def _find_active_approval(db: Session, ctx: AuthContext, fp: str) -> SecurityApproval | None:
    return db.execute(select(SecurityApproval).where(
        SecurityApproval.tenant_id == ctx.tenant_id, SecurityApproval.fingerprint == fp,
        SecurityApproval.requested_by == ctx.user_id,
        SecurityApproval.status.in_([ApprovalStatus.pending.value, ApprovalStatus.approved.value]),
        SecurityApproval.expires_at > utcnow()).order_by(SecurityApproval.created_at.desc())).scalars().first()


def decide_approval(db: Session, ctx: AuthContext, approval_id: uuid.UUID, decision: str,
                    note: str | None) -> SecurityApproval:
    a = _get_approval(db, ctx, approval_id)
    if a.status != ApprovalStatus.pending.value:
        raise Conflict(f"Approval is {a.status}, not pending", details={"status": a.status})
    if decision == "approve" and a.requested_by == ctx.user_id and at_least(RiskLevel(a.risk_level), RiskLevel.high):
        _audit(db, ctx, "security.approval.approve", resource_type="approval", resource_id=str(a.id),
               outcome="denied", details={"reason": "self_approval"})
        db.commit()
        raise Forbidden("Requesters cannot approve their own high/critical-risk actions", code="forbidden")
    new = ApprovalStatus.approved if decision == "approve" else ApprovalStatus.rejected
    now = utcnow()
    res = db.execute(update(SecurityApproval).where(
        SecurityApproval.id == a.id, SecurityApproval.tenant_id == ctx.tenant_id,
        SecurityApproval.status == ApprovalStatus.pending.value, SecurityApproval.expires_at > now).values(
        status=new.value, decided_by=ctx.user_id, decision_note=note, decided_at=now))
    if res.rowcount != 1:  # type: ignore[attr-defined]
        raise Conflict("Approval was already decided or has expired")
    db.expire_all()
    a = _get_approval(db, ctx, approval_id)
    _audit(db, ctx, f"security.approval.{decision}", resource_type="approval", resource_id=str(a.id),
           details={"action": a.action, "resource": a.resource, "risk": a.risk_level, "requested_by": str(a.requested_by)})
    return a


def consume_approval(db: Session, ctx: AuthContext, approval_id: uuid.UUID, action: str, *,
                     resource: str | None = None, context: dict[str, Any] | None = None) -> None:
    """Atomically spend an approved approval (single use). Raises Forbidden/Conflict/NotFound on any mismatch.
    Pass `resource`/`context` to additionally verify the exact parameters the approval was bound to."""
    a = _get_approval(db, ctx, approval_id)
    if a.requested_by != ctx.user_id:
        raise Forbidden("Approval belongs to another requester", code="forbidden")
    if a.action != action:
        raise Forbidden("Approval is bound to a different action", code="forbidden")
    if (context is not None or resource is not None) and a.fingerprint != fingerprint(ctx, action, resource, context):
        raise Forbidden("Approval is bound to different parameters or target", code="forbidden")
    if a.status != ApprovalStatus.approved.value:
        raise Conflict(f"Approval is {a.status}", details={"status": a.status})
    now = utcnow()
    res = db.execute(update(SecurityApproval).where(
        SecurityApproval.id == a.id, SecurityApproval.tenant_id == ctx.tenant_id,
        SecurityApproval.status == ApprovalStatus.approved.value, SecurityApproval.expires_at > now).values(
        status=ApprovalStatus.consumed.value, consumed_at=now))
    if res.rowcount != 1:  # type: ignore[attr-defined]
        raise Conflict("Approval was already used or has expired")
    db.expire_all()
    _audit(db, ctx, "security.approval.consume", resource_type="approval", resource_id=str(a.id),
           details={"action": action})


# ------------------------------------------------------------------ evaluate / require_allowed

def _scope_for(action: str) -> StopScope:
    if action.startswith("task."):
        return StopScope.tasks
    if action.startswith("chat.generate"):
        return StopScope.generation
    return StopScope.all


def _specs(db: Session, ctx: AuthContext) -> list[PolicySpec]:
    return [PolicySpec(p.id, p.name, p.action_pattern, RiskLevel(p.risk_level), Decision(p.decision), p.enabled)
            for p in list_policies(db, ctx)]


def evaluate(db: Session, ctx: AuthContext, action: str, resource: str | None = None,
             context: dict[str, Any] | None = None) -> DecisionOut:
    """Decide on an action. Creates (or reuses) a pending approval for `require_approval`. Never consumes one:
    an approved, unspent approval bound to the exact same requester/action/target/params yields `allow`
    (reported with its approval_id); `require_allowed` / `consume_approval` spends it."""
    if not isinstance(action, str) or not ACTION_RE.match(action):
        return DecisionOut(decision=Decision.deny, risk_level=RiskLevel.high, reasons=["malformed action name"])
    state = stop_state(db, ctx, use_cache=True)
    if stop_blocks(state, _scope_for(action)):
        return DecisionOut(decision=Decision.deny, risk_level=RiskLevel.critical,
                           reasons=[f"STOP engaged ({state.scope}): {state.reason}"])
    r = evaluate_policies(action, _specs(db, ctx), tool_allowlist)
    out = DecisionOut(decision=r.decision, risk_level=r.risk, matched_policy_id=r.policy_id, reasons=list(r.reasons))
    if r.decision != Decision.require_approval:
        return out
    _expire_stale(db, ctx.tenant_id)
    fp = fingerprint(ctx, action, resource, context)
    existing = _find_active_approval(db, ctx, fp)
    if existing is not None and existing.status == ApprovalStatus.approved.value:
        out.decision = Decision.allow
        out.approval_id = existing.id
        out.reasons.append("approved by a human; single-use approval not yet consumed")
        return out
    if existing is None:
        existing = SecurityApproval(
            tenant_id=ctx.tenant_id, action=action, resource=resource, risk_level=r.risk.value,
            status=ApprovalStatus.pending.value, requested_by=ctx.user_id,
            context=scanners.redact_value(context or {}), fingerprint=fp,  # type: ignore[arg-type]
            expires_at=utcnow() + APPROVAL_TTL)
        db.add(existing)
        db.flush()
        _audit(db, ctx, "security.approval.request", resource_type="approval", resource_id=str(existing.id),
               details={"action": action, "resource": resource, "risk": r.risk.value})
    out.approval_id = existing.id
    return out


def require_allowed(db: Session, ctx: AuthContext, action: str, resource: str | None = None,
                    context: dict[str, Any] | None = None) -> DecisionOut:
    """Gate. Returns on allow (spending a matching approval if one exists). Raises SystemStopped, PolicyDenied or
    ApprovalRequired(details.approval_id). Commits the session before raising so the approval request / denial
    audit survives the caller's rollback -- call it BEFORE doing other uncommitted work."""
    try:
        assert_not_stopped(db, ctx, _scope_for(action))
    except SystemStopped:
        _audit(db, ctx, "security.action.denied", outcome="denied", details={"action": action, "reason": "stop"})
        db.commit()
        raise
    d = evaluate(db, ctx, action, resource, context)
    if d.decision == Decision.allow:
        if d.approval_id is not None:
            consume_approval(db, ctx, d.approval_id, action, resource=resource, context=context)
        return d
    if d.decision == Decision.require_approval:
        db.commit()
        raise ApprovalRequired("Action requires human approval", details={
            "approval_id": str(d.approval_id), "action": action, "risk_level": d.risk_level.value})
    _audit(db, ctx, "security.action.denied", outcome="denied",
           details={"action": action, "resource": resource, "reasons": d.reasons})
    db.commit()
    raise PolicyDenied("Action denied by policy", details={"action": action, "reasons": d.reasons})


# ------------------------------------------------------------------ scanning

def scan_text(db: Session | None, ctx: AuthContext | None, text: str, source: str = "user_input",
              resource_ref: str | None = None) -> ScanOut:
    """Scan untrusted text. When db+ctx are given a non-clean result is logged (rule names only, never the text)."""
    out = scanners.scan_injection(text)
    if db is not None and ctx is not None and out.verdict != ScanVerdict.clean:
        sev = scanners.overall_severity(out.findings)
        db.add(SecurityFinding(tenant_id=ctx.tenant_id, source=source[:40], verdict=out.verdict.value,
                               rules=sorted({f.rule for f in out.findings}), severity=sev.value,
                               resource_ref=resource_ref, user_id=ctx.user_id))
        db.flush()
        if out.verdict == ScanVerdict.blocked:
            _audit(db, ctx, "security.scan.blocked", resource_type="scan", resource_id=resource_ref,
                   outcome="denied", details={"source": source, "rules": sorted({f.rule for f in out.findings}),
                                              "size": len(text)})
    return out


def guard_text(db: Session | None, ctx: AuthContext | None, text: str, source: str = "user_input",
               resource_ref: str | None = None) -> ScanOut:
    """scan_text, raising InjectionBlocked when blocked (commits first so the finding survives the rollback)."""
    out = scan_text(db, ctx, text, source, resource_ref)
    if out.verdict == ScanVerdict.blocked:
        if db is not None and ctx is not None:
            db.commit()
        raise InjectionBlocked("Content blocked: possible prompt injection", details={
            "source": source, "rules": sorted({f.rule for f in out.findings})})
    return out


wrap_untrusted = scanners.wrap_untrusted


def list_findings(db: Session, ctx: AuthContext, *, limit: int | None, cursor: str | None,
                  verdict: ScanVerdict | None) -> tuple[list[SecurityFinding], str | None]:
    stmt = select(SecurityFinding).where(SecurityFinding.tenant_id == ctx.tenant_id)
    if verdict is not None:
        stmt = stmt.where(SecurityFinding.verdict == verdict.value)
    return paginate(db, stmt, SecurityFinding, limit=limit, cursor=cursor)


# ------------------------------------------------------------------ overview

def overview(db: Session, ctx: AuthContext) -> SecurityOverview:
    ensure_defaults(db, ctx.tenant_id)
    _expire_stale(db, ctx.tenant_id)
    since = utcnow() - timedelta(hours=24)
    t = ctx.tenant_id
    pending = db.execute(select(func.count()).select_from(SecurityApproval).where(
        SecurityApproval.tenant_id == t, SecurityApproval.status == ApprovalStatus.pending.value)).scalar_one()
    rows = db.execute(select(SecurityFinding.verdict, SecurityFinding.severity, func.count()).where(
        SecurityFinding.tenant_id == t, SecurityFinding.created_at >= since)
        .group_by(SecurityFinding.verdict, SecurityFinding.severity)).all()
    risk_counts = {lvl.value: 0 for lvl in RiskLevel}
    blocked = total = 0
    for verdict, sev, n in rows:
        total += n
        risk_counts[sev] = risk_counts.get(sev, 0) + n
        if verdict == ScanVerdict.blocked.value:
            blocked += n
    enabled = db.execute(select(func.count()).select_from(SecurityPolicy).where(
        SecurityPolicy.tenant_id == t, SecurityPolicy.enabled.is_(True))).scalar_one()
    return SecurityOverview(stop=stop_state(db, ctx), pending_approvals=pending, findings_24h=total,
                            blocked_24h=blocked, risk_counts_24h=risk_counts, policies_enabled=enabled)


def overview_section(db: Session, ctx: AuthContext) -> dict[str, Any]:
    o = overview(db, ctx)
    return {"stop_active": o.stop.active, "pending_approvals": o.pending_approvals,
            "blocked_24h": o.blocked_24h, "findings_24h": o.findings_24h}


__all__ = ["evaluate", "require_allowed", "consume_approval", "assert_not_stopped", "scan_text", "guard_text",
           "wrap_untrusted", "ensure_defaults", "EvaluateIn"]
