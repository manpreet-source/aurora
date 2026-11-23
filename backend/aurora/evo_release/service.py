"""evo_release service: staged release, monitoring, rollback, history, ActiveConfigReader."""

from __future__ import annotations

import hashlib
import json
import random
import uuid
from collections.abc import Callable
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..audit import service as audit
from ..clock import utcnow
from ..contracts.common import AuthContext
from ..contracts.evo_release import (
    AdvanceStageIn,
    ConfigTarget,
    ConfigVersionOut,
    DeploymentEventOut,
    MonitorOut,
    ReleaseCreate,
    ReleaseOut,
    ReleaseStatus,
    RollbackIn,
)
from ..contracts.security import ApprovalStatus, ScanVerdict
from ..errors import AppError, Conflict, Forbidden, NotFound, ValidationFailed
from ..pagination import paginate
from ..registry import emit
from ..security import service as security
from . import metrics
from .models import EvoConfigVersion, EvoRelease, EvoReleaseEvent
from .proposals import load_proposal, report
from .targets import check_not_forbidden, get_target, resolve_target

RELEASE_ACTION = "evolution.release"
DEPLOYABLE_KINDS = {"prompt", "config", "routing"}
OPEN = {ReleaseStatus.staged.value, ReleaseStatus.active.value, ReleaseStatus.monitoring.value}
_rng: Callable[[], float] = random.random  # canary sampling; replaceable in tests


def change_hash(value: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"), default=str).encode()).hexdigest()


def binding_context(proposal_id: uuid.UUID, target: ConfigTarget, key: str, value: dict[str, Any]) -> dict[str, Any]:
    """Exact parameters a release approval is bound to (security.evaluate(action=evolution.release,
    resource=f'proposal:{id}', context=binding_context(...)))."""
    return {"proposal_id": str(proposal_id), "target": target.value, "target_key": key, "change_sha256": change_hash(value)}


def _out(r: EvoRelease) -> ReleaseOut:
    return ReleaseOut(id=r.id, proposal_id=r.proposal_id, target=ConfigTarget(r.target), target_key=r.target_key,
                      status=ReleaseStatus(r.status), stages=list(r.stages), current_stage_index=r.current_stage_index,
                      config_version=r.config_version, previous_version=r.previous_version, change=dict(r.change),
                      approval_id=r.approval_id, approved_by=r.approved_by, rollback_reason=r.rollback_reason,
                      auto_rolled_back=r.auto_rolled_back, created_by=r.created_by, created_at=r.created_at,
                      updated_at=r.updated_at)


def _ver_out(v: EvoConfigVersion) -> ConfigVersionOut:
    return ConfigVersionOut(target=ConfigTarget(v.target), target_key=v.target_key, version=v.version, value=dict(v.value),
                            release_id=v.release_id, active=v.active, created_at=v.created_at)


def _get(db: Session, ctx: AuthContext, id_: uuid.UUID) -> EvoRelease:
    r = db.execute(select(EvoRelease).where(EvoRelease.id == id_, EvoRelease.tenant_id == ctx.tenant_id)).scalar_one_or_none()
    if r is None:
        raise NotFound("Release not found")
    return r


def _event(db: Session, ctx: AuthContext | None, r: EvoRelease, event: str, detail: dict[str, Any] | None = None) -> None:
    db.add(EvoReleaseEvent(tenant_id=r.tenant_id, release_id=r.id, event=event, detail=detail or {},
                           actor_id=ctx.user_id if ctx else None, created_at=utcnow()))
    db.flush()


def _versions(db: Session, tenant_id: uuid.UUID, target: str, key: str) -> list[EvoConfigVersion]:
    return list(db.execute(select(EvoConfigVersion).where(
        EvoConfigVersion.tenant_id == tenant_id, EvoConfigVersion.target == target, EvoConfigVersion.target_key == key)
        .order_by(EvoConfigVersion.version)).scalars())


def _version(db: Session, tenant_id: uuid.UUID, target: str, key: str, version: int) -> EvoConfigVersion | None:
    return next((v for v in _versions(db, tenant_id, target, key) if v.version == version), None)


# ---- create ---------------------------------------------------------------------------------------------------
def _validate_stages(stages: list[int]) -> None:
    ok = (1 <= len(stages) <= 6 and stages[-1] == 100 and all(1 <= s <= 100 for s in stages)
          and all(a < b for a, b in zip(stages, stages[1:], strict=False)))
    if not ok:
        raise ValidationFailed("stages must be strictly ascending percentages (1..100, max 6) ending with 100")


def create_release(db: Session, ctx: AuthContext, body: ReleaseCreate) -> ReleaseOut:
    security.assert_not_stopped(db, ctx)
    _validate_stages(body.stages)
    prop = load_proposal(db, ctx, body.proposal_id)
    try:
        target, key, value = resolve_target(prop.target, prop.kind, prop.change)
    except Forbidden:
        audit.record(db, ctx, "evolution.release", resource_type="proposal", resource_id=prop.id, outcome="denied",
                     details={"reason": "forbidden_target", "target": prop.target[:120]})
        db.commit()
        raise
    if prop.kind not in DEPLOYABLE_KINDS or not prop.deployable:
        raise Conflict("Only deployable prompt/config/routing candidates can be released")
    if prop.stage != "approval" or prop.approved_by is None or prop.approval_id is None:
        raise Conflict("Proposal has not passed approval", details={"stage": prop.stage})
    if prop.release_id is not None:
        raise Conflict("Proposal already has a release; submit a new proposal")
    plugin = get_target(target)
    errs = plugin.validate(key, value)
    if errs:
        raise ValidationFailed("Invalid config value", details={"errors": errs})
    if target is ConfigTarget.agent_prompt:
        scan = security.scan_text(db, ctx, value["system_prompt"], source="model_output", resource_ref=str(prop.id))
        if scan.verdict == ScanVerdict.blocked:
            raise ValidationFailed("Candidate prompt was blocked by the injection scanner")
    current = plugin.read(db, ctx, key)
    if current is None:
        raise ValidationFailed("Release target does not exist")
    busy = db.execute(select(EvoRelease.id).where(
        EvoRelease.tenant_id == ctx.tenant_id, EvoRelease.target == target.value, EvoRelease.target_key == key,
        EvoRelease.status.in_(OPEN))).first()
    if busy is not None:
        raise Conflict("Another release is in progress for this target")
    # approval: decided, bound to this exact proposal + change, approver != proposer/requester, single use
    ap = security.get_approval(db, ctx, body.approval_id)
    if ap.status != ApprovalStatus.approved.value:
        raise Conflict(f"Approval is {ap.status}", details={"status": ap.status})
    if ap.decided_by is None or ap.decided_by == ap.requested_by or ap.decided_by == prop.proposed_by:
        raise Forbidden("Approval must be decided by someone other than the requester and the proposer", code="forbidden")
    security.consume_approval(db, ctx, body.approval_id, RELEASE_ACTION, resource=f"proposal:{prop.id}",
                              context=binding_context(prop.id, target, key, value))
    now = utcnow()
    vs = _versions(db, ctx.tenant_id, target.value, key)
    if not vs:
        db.add(EvoConfigVersion(tenant_id=ctx.tenant_id, target=target.value, target_key=key, version=1,
                                value=current, release_id=None, active=True))
        db.flush()
        vs = _versions(db, ctx.tenant_id, target.value, key)
    act = next((v for v in vs if v.active), None)
    if act is not None and act.value != current:  # live value drifted (manual edit): snapshot it as the restore point
        for v in vs:
            v.active = False
        db.add(EvoConfigVersion(tenant_id=ctx.tenant_id, target=target.value, target_key=key,
                                version=max(v.version for v in vs) + 1, value=current, release_id=None, active=True))
        db.flush()
        vs = _versions(db, ctx.tenant_id, target.value, key)
        act = next(v for v in vs if v.active)
    prev = act or vs[-1]
    new_v = max(v.version for v in vs) + 1
    rel = EvoRelease(tenant_id=ctx.tenant_id, proposal_id=prop.id, target=target.value, target_key=key,
                     status=ReleaseStatus.staged.value, stages=list(body.stages), current_stage_index=0,
                     config_version=new_v, previous_version=prev.version, change=value, approval_id=body.approval_id,
                     approved_by=ap.decided_by, created_by=ctx.user_id,
                     baseline=metrics.baseline_snapshot(db, ctx.tenant_id, now))
    db.add(rel)
    db.flush()
    db.add(EvoConfigVersion(tenant_id=ctx.tenant_id, target=target.value, target_key=key, version=new_v, value=value,
                            release_id=rel.id, active=False))
    db.flush()
    audit.record(db, ctx, "evolution.release", resource_type="release", resource_id=rel.id,
                 details={"proposal_id": str(prop.id), "target": target.value, "target_key": key,
                          "version": new_v, "stages": body.stages, "change_sha256": change_hash(value)})
    _event(db, ctx, rel, "staged", {"stage_percent": body.stages[0], "version": new_v})
    _enter_stage(db, ctx, rel)
    report(db, ctx, prop.id, "deployed", rel.id)
    return _out(rel)


def _enter_stage(db: Session, ctx: AuthContext, rel: EvoRelease) -> None:
    """Stage < 100%: canary served through the ActiveConfigReader. 100%: version activated and applied via the target."""
    if rel.stages[rel.current_stage_index] < 100:
        rel.status = ReleaseStatus.staged.value
        db.flush()
        return
    plugin = get_target(ConfigTarget(rel.target))
    plugin.apply(db, ctx, rel.target_key, dict(rel.change))
    for v in _versions(db, rel.tenant_id, rel.target, rel.target_key):
        v.active = v.version == rel.config_version
    rel.applied = True
    rel.status = ReleaseStatus.active.value
    db.flush()


# ---- advance / monitor / check / rollback ---------------------------------------------------------------------
def _monitor(db: Session, rel: EvoRelease) -> MonitorOut:
    cur = metrics.window_metrics(db, rel.tenant_id, rel.created_at, None)
    return metrics.evaluate(rel.id, dict(rel.baseline), cur)


def advance(db: Session, ctx: AuthContext, id_: uuid.UUID, body: AdvanceStageIn) -> ReleaseOut:
    security.assert_not_stopped(db, ctx)
    rel = _get(db, ctx, id_)
    if rel.status not in OPEN:
        raise Conflict(f"Release is {rel.status}", details={"status": rel.status})
    mon = _monitor(db, rel)
    if mon.regression_detected:
        _event(db, ctx, rel, "regression_detected", {"current": mon.current_metrics, "blocked_advance": True})
        db.commit()
        raise Conflict("Advance blocked: regression detected", details={"recommendation": mon.recommendation})
    last = rel.current_stage_index >= len(rel.stages) - 1
    if last:
        rel.status = ReleaseStatus.completed.value
        _event(db, ctx, rel, "completed", {"note": body.note, "monitor": mon.recommendation})
        report(db, ctx, rel.proposal_id, "completed")
    else:
        rel.current_stage_index += 1
        _enter_stage(db, ctx, rel)
        _event(db, ctx, rel, "advanced", {"stage_percent": rel.stages[rel.current_stage_index], "note": body.note,
                                           "monitor": mon.recommendation})
    audit.record(db, ctx, "evolution.release", resource_type="release", resource_id=rel.id,
                 details={"op": "advance", "status": rel.status, "stage_index": rel.current_stage_index})
    return _out(rel)


def _do_rollback(db: Session, ctx: AuthContext, rel: EvoRelease, reason: str, *, auto: bool) -> None:
    versions = _versions(db, rel.tenant_id, rel.target, rel.target_key)
    new_v = next((v for v in versions if v.version == rel.config_version), None)
    prev = next((v for v in versions if v.version == rel.previous_version), None)
    failed: str | None = None
    if rel.applied and prev is not None and prev.value:
        try:
            get_target(ConfigTarget(rel.target)).apply(db, ctx, rel.target_key, dict(prev.value))
        except AppError as exc:
            failed = exc.__class__.__name__
    if new_v is not None:
        new_v.active = False
    if prev is not None:
        for v in versions:
            v.active = v.version == prev.version
    rel.status = ReleaseStatus.failed.value if failed else ReleaseStatus.rolled_back.value
    rel.rollback_reason = reason if not failed else f"{reason} (restoring previous value failed: {failed})"
    rel.auto_rolled_back = auto
    rel.applied = False
    db.flush()
    _event(db, ctx, rel, "auto_rollback" if auto else "rolled_back", {"reason": reason, "restore_error": failed})
    audit.record(db, ctx, "evolution.rollback", resource_type="release", resource_id=rel.id,
                 details={"auto": auto, "reason": reason[:500], "to_version": rel.previous_version})
    report(db, ctx, rel.proposal_id, "rolled_back", reason=reason)
    emit("release.rolled_back", {"tenant_id": str(rel.tenant_id), "release_id": str(rel.id), "auto": auto,
                                 "target": rel.target, "target_key": rel.target_key})


def rollback(db: Session, ctx: AuthContext, id_: uuid.UUID, body: RollbackIn) -> ReleaseOut:
    rel = _get(db, ctx, id_)  # rollback is always permitted while the release is live (safety-increasing); STOP not checked
    live = rel.status in OPEN or (rel.status == ReleaseStatus.completed.value and rel.applied)
    if not live:
        raise Conflict(f"Release is {rel.status}", details={"status": rel.status})
    newer = db.execute(select(EvoRelease.id).where(
        EvoRelease.tenant_id == rel.tenant_id, EvoRelease.target == rel.target, EvoRelease.target_key == rel.target_key,
        EvoRelease.config_version > rel.config_version, EvoRelease.applied.is_(True))).first()
    if newer is not None:
        raise Conflict("A newer release is applied on this target; roll that one back first")
    _do_rollback(db, ctx, rel, body.reason, auto=False)
    return _out(rel)


def monitor(db: Session, ctx: AuthContext, id_: uuid.UUID) -> MonitorOut:
    return _monitor(db, _get(db, ctx, id_))


def check(db: Session, ctx: AuthContext, id_: uuid.UUID) -> MonitorOut:
    rel = _get(db, ctx, id_)
    mon = _monitor(db, rel)
    if rel.status not in OPEN:
        return mon
    if mon.regression_detected:
        _event(db, ctx, rel, "regression_detected", {"current": mon.current_metrics, "baseline": mon.baseline_metrics})
        _do_rollback(db, ctx, rel, f"automatic: regression detected ({mon.recommendation})", auto=True)
    elif mon.regression_detected is False and rel.status == ReleaseStatus.active.value:
        rel.status = ReleaseStatus.monitoring.value
        db.flush()
    audit.record(db, ctx, "evolution.release", resource_type="release", resource_id=rel.id,
                 details={"op": "check", "regression": mon.regression_detected, "status": rel.status})
    return mon


# ---- reads ----------------------------------------------------------------------------------------------------
def list_releases(db: Session, ctx: AuthContext, *, limit: int | None, cursor: str | None,
                  status: ReleaseStatus | None) -> tuple[list[ReleaseOut], str | None]:
    stmt = select(EvoRelease).where(EvoRelease.tenant_id == ctx.tenant_id)
    if status is not None:
        stmt = stmt.where(EvoRelease.status == status.value)
    rows, nxt = paginate(db, stmt, EvoRelease, limit=limit, cursor=cursor)
    return [_out(r) for r in rows], nxt


def get_release(db: Session, ctx: AuthContext, id_: uuid.UUID) -> ReleaseOut:
    return _out(_get(db, ctx, id_))


def list_events(db: Session, ctx: AuthContext, id_: uuid.UUID) -> list[DeploymentEventOut]:
    _get(db, ctx, id_)
    rows = db.execute(select(EvoReleaseEvent).where(EvoReleaseEvent.release_id == id_,
                                                     EvoReleaseEvent.tenant_id == ctx.tenant_id)
                      .order_by(EvoReleaseEvent.created_at, EvoReleaseEvent.id)).scalars()
    return [DeploymentEventOut(id=e.id, release_id=e.release_id, event=e.event, detail=dict(e.detail), actor_id=e.actor_id,
                               created_at=e.created_at) for e in rows]


def active_config(db: Session, ctx: AuthContext) -> list[ConfigVersionOut]:
    rows = db.execute(select(EvoConfigVersion).where(EvoConfigVersion.tenant_id == ctx.tenant_id,
                                                      EvoConfigVersion.active.is_(True))
                      .order_by(EvoConfigVersion.target, EvoConfigVersion.target_key)).scalars()
    return [_ver_out(v) for v in rows]


def config_history(db: Session, ctx: AuthContext, *, limit: int | None, cursor: str | None,
                   target: ConfigTarget | None) -> tuple[list[ConfigVersionOut], str | None]:
    stmt = select(EvoConfigVersion).where(EvoConfigVersion.tenant_id == ctx.tenant_id)
    if target is not None:
        stmt = stmt.where(EvoConfigVersion.target == target.value)
    rows, nxt = paginate(db, stmt, EvoConfigVersion, limit=limit, cursor=cursor)
    return [_ver_out(v) for v in rows], nxt


def count_open(db: Session, tenant_id: uuid.UUID) -> int:
    return db.execute(select(func.count()).select_from(EvoRelease).where(
        EvoRelease.tenant_id == tenant_id, EvoRelease.status.in_(OPEN))).scalar_one()


# ---- ActiveConfigReader ---------------------------------------------------------------------------------------
class ActiveConfigReaderImpl:
    """Returns the active override (or None). During a canary stage the candidate is served with probability
    stage_percent/100, otherwise the previous version's value. Forbidden keys always return None."""

    def get(self, db: Session, tenant_id: uuid.UUID, target: ConfigTarget, key: str) -> dict[str, Any] | None:
        try:
            check_not_forbidden(key)
        except Forbidden:
            return None
        canary = db.execute(select(EvoRelease).where(
            EvoRelease.tenant_id == tenant_id, EvoRelease.target == target.value, EvoRelease.target_key == key,
            EvoRelease.status == ReleaseStatus.staged.value)).scalars().first()
        vs = _versions(db, tenant_id, target.value, key)
        if canary is not None:
            if _rng() * 100 < canary.stages[canary.current_stage_index]:
                return dict(canary.change)
            prev = next((v for v in vs if v.version == canary.previous_version), None)
            return dict(prev.value) if prev and prev.value else None
        # only an open (applied, being monitored) release overrides; once finished or rolled back the live
        # definition owns the value, so later operator edits are never shadowed by a stale snapshot
        open_rel = db.execute(select(EvoRelease).where(
            EvoRelease.tenant_id == tenant_id, EvoRelease.target == target.value, EvoRelease.target_key == key,
            EvoRelease.status.in_(OPEN))).scalars().first()
        if open_rel is None:
            return None
        act = next((v for v in vs if v.active and v.release_id == open_rel.id), None)
        return dict(act.value) if act and act.value else None
