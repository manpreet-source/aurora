"""robotics service. Every actuation command is HIGH risk: limits are enforced BEFORE an approval is requested, then
`security.require_allowed("robotics.actuate", ...)` binds the approval to (device, action, params hash)."""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..audit import service as audit
from ..clock import utcnow
from ..contracts.common import AuthContext, Availability, RiskLevel
from ..contracts.protocols import PLUGIN_ROBOTICS_ADAPTER
from ..contracts.robotics import (
    AdapterKind,
    AdapterOut,
    CommandIn,
    CommandOut,
    CommandStatus,
    DeviceCreate,
    DeviceOut,
    ProfileCreate,
    ProfileOut,
)
from ..errors import AppError, ApprovalRequired, Forbidden, NotFound, Unavailable, ValidationFailed
from ..registry import get_plugin, list_plugins
from ..security import service as security
from .adapters import DEFAULT_LIMITS
from .models import RoboticsCommand, RoboticsDevice, RoboticsProfile

ACTION = "robotics.actuate"


def get_adapter(name: str) -> Any:
    a = get_plugin(PLUGIN_ROBOTICS_ADAPTER, name)
    if a is None:
        raise ValidationFailed(f"unknown robotics adapter '{name}'", details={"adapter": name})
    return a


def adapter_out(a: Any) -> AdapterOut:
    return AdapterOut(name=a.name, kind=AdapterKind(a.kind), availability=a.availability(),
                      description=getattr(a, "description", ""), supported_actions=list(a.supported_actions),
                      detail=getattr(a, "detail", "") or ("Executes in simulation only; no hardware." if a.kind == "simulated" else ""))


def list_adapters() -> list[AdapterOut]:
    return [adapter_out(a) for _, a in sorted(list_plugins(PLUGIN_ROBOTICS_ADAPTER).items())]


# ---- profiles ----------------------------------------------------------------------------------------------------
def profile_out(p: RoboticsProfile) -> ProfileOut:
    return ProfileOut(id=p.id, name=p.name, adapter=p.adapter, limits=p.limits, description=p.description,
                      created_at=p.created_at)


def create_profile(db: Session, ctx: AuthContext, body: ProfileCreate) -> RoboticsProfile:
    a = get_adapter(body.adapter)
    limits = body.limits
    if hasattr(a, "validate_limits"):
        try:
            limits = a.validate_limits(body.limits)
        except ValueError as exc:
            raise ValidationFailed(str(exc), details={"field": "limits"}) from exc
    p = RoboticsProfile(tenant_id=ctx.tenant_id, name=body.name.strip(), adapter=body.adapter, limits=limits,
                        description=body.description, created_by=ctx.user_id)
    db.add(p)
    db.flush()
    audit.record(db, ctx, "robotics.profile.create", resource_type="robotics_profile", resource_id=p.id,
                 details={"name": p.name, "adapter": p.adapter})
    return p


def list_profiles(db: Session, ctx: AuthContext) -> list[RoboticsProfile]:
    return list(db.execute(select(RoboticsProfile).where(RoboticsProfile.tenant_id == ctx.tenant_id).order_by(
        RoboticsProfile.created_at.desc(), RoboticsProfile.id)).scalars())


# ---- devices -----------------------------------------------------------------------------------------------------
def device_out(d: RoboticsDevice) -> DeviceOut:
    a = get_plugin(PLUGIN_ROBOTICS_ADAPTER, d.adapter)
    avail = a.availability() if a is not None else Availability.unavailable
    kind = AdapterKind(a.kind) if a is not None else AdapterKind.real
    return DeviceOut(id=d.id, name=d.name, adapter=d.adapter, profile_id=d.profile_id, kind=kind, availability=avail,
                     simulated=kind == AdapterKind.simulated, state=d.state, created_at=d.created_at)


def get_device(db: Session, ctx: AuthContext, device_id: uuid.UUID) -> RoboticsDevice:
    d = db.execute(select(RoboticsDevice).where(RoboticsDevice.id == device_id,
                                                RoboticsDevice.tenant_id == ctx.tenant_id)).scalar_one_or_none()
    if d is None:
        raise NotFound("Device not found")
    return d


def list_devices(db: Session, ctx: AuthContext) -> list[RoboticsDevice]:
    return list(db.execute(select(RoboticsDevice).where(RoboticsDevice.tenant_id == ctx.tenant_id).order_by(
        RoboticsDevice.created_at.desc(), RoboticsDevice.id)).scalars())


def _profile(db: Session, ctx: AuthContext, pid: uuid.UUID) -> RoboticsProfile:
    p = db.execute(select(RoboticsProfile).where(RoboticsProfile.id == pid,
                                                 RoboticsProfile.tenant_id == ctx.tenant_id)).scalar_one_or_none()
    if p is None:
        raise ValidationFailed("profile_id does not exist", details={"field": "profile_id"})
    return p


def create_device(db: Session, ctx: AuthContext, body: DeviceCreate) -> RoboticsDevice:
    a = get_adapter(body.adapter)
    if a.availability() == Availability.unavailable:
        raise Unavailable(f"adapter '{body.adapter}' is unavailable", details={"adapter": body.adapter})
    if body.profile_id is not None and _profile(db, ctx, body.profile_id).adapter != body.adapter:
        raise ValidationFailed("profile adapter does not match device adapter", details={"field": "profile_id"})
    state = a.connect(body.connection)  # may raise Unavailable
    d = RoboticsDevice(tenant_id=ctx.tenant_id, name=body.name.strip(), adapter=body.adapter,
                       profile_id=body.profile_id, connection=body.connection, state=state, created_by=ctx.user_id)
    db.add(d)
    db.flush()
    audit.record(db, ctx, "robotics.device.create", resource_type="robotics_device", resource_id=d.id,
                 details={"name": d.name, "adapter": d.adapter})
    return d


def delete_device(db: Session, ctx: AuthContext, device_id: uuid.UUID) -> None:
    d = get_device(db, ctx, device_id)
    audit.record(db, ctx, "robotics.device.delete", resource_type="robotics_device", resource_id=d.id,
                 details={"name": d.name})
    for c in db.execute(select(RoboticsCommand).where(RoboticsCommand.device_id == d.id,
                                                      RoboticsCommand.tenant_id == ctx.tenant_id)).scalars():
        db.delete(c)
    db.delete(d)


def device_state(d: RoboticsDevice) -> dict[str, Any]:
    a = get_plugin(PLUGIN_ROBOTICS_ADAPTER, d.adapter)
    if a is None or a.availability() == Availability.unavailable:
        raise Unavailable(f"adapter '{d.adapter}' is unavailable", details={"adapter": d.adapter})
    return {"device_id": str(d.id), "adapter": d.adapter, "simulated": a.kind == "simulated",
            "availability": a.availability().value, "state": a.get_state(d.state)}


# ---- commands ----------------------------------------------------------------------------------------------------
def command_out(c: RoboticsCommand) -> CommandOut:
    return CommandOut(id=c.id, device_id=c.device_id, action=c.action, params=c.params, risk_level=RiskLevel.high,
                      status=CommandStatus(c.status), approval_id=c.approval_id, simulated=c.simulated,
                      result=c.result, error=c.error, issued_by=c.issued_by, created_at=c.created_at)


def params_hash(params: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(params, sort_keys=True, separators=(",", ":"), default=str).encode()).hexdigest()


def _limits(db: Session, ctx: AuthContext, d: RoboticsDevice) -> dict[str, Any]:
    if d.profile_id is not None:
        return dict(_profile(db, ctx, d.profile_id).limits)
    return dict(DEFAULT_LIMITS)


def _log(db: Session, ctx: AuthContext, d: RoboticsDevice, body: CommandIn, status: CommandStatus, *, simulated: bool,
         approval_id: uuid.UUID | None = None, error: str | None = None, result: dict[str, Any] | None = None,
         row: RoboticsCommand | None = None) -> RoboticsCommand:
    if row is None:
        row = RoboticsCommand(tenant_id=ctx.tenant_id, device_id=d.id, action=body.action, params=body.params,
                              issued_by=ctx.user_id, simulated=simulated, status=status.value)
        db.add(row)
    row.status, row.error, row.result = status.value, error, result
    if approval_id is not None:
        row.approval_id = approval_id
    db.flush()
    audit.record(db, ctx, "robotics.command." + status.value, resource_type="robotics_command", resource_id=row.id,
                 outcome="success" if status == CommandStatus.executed else "denied",
                 details={"device_id": str(d.id), "action": body.action, "params_sha256": params_hash(body.params),
                          "simulated": simulated, "risk": "high", "error": error})
    return row


def issue_command(db: Session, ctx: AuthContext, device_id: uuid.UUID, body: CommandIn) -> RoboticsCommand:
    d = get_device(db, ctx, device_id)
    a = get_plugin(PLUGIN_ROBOTICS_ADAPTER, d.adapter)
    sim = a is not None and a.kind == "simulated"
    if a is None or a.availability() == Availability.unavailable:
        c = _log(db, ctx, d, body, CommandStatus.unavailable, simulated=False, error=f"adapter '{d.adapter}' is unavailable")
        db.commit()
        return c
    if body.action not in a.supported_actions:
        c = _log(db, ctx, d, body, CommandStatus.rejected, simulated=sim, error=f"unsupported action '{body.action}'")
        db.commit()
        return c
    # 1) limits are enforced BEFORE any approval is requested
    if hasattr(a, "check"):
        try:
            a.check(d.state, body.action, body.params, _limits(db, ctx, d))
        except ValueError as exc:
            c = _log(db, ctx, d, body, CommandStatus.rejected, simulated=sim, error=str(exc))
            db.commit()
            return c
    # 2) bound approval (device, action, params hash); STOP / policy / RBAC are checked inside
    resource = f"robotics_device:{d.id}"
    context = {"device_id": str(d.id), "action": body.action, "params_sha256": params_hash(body.params)}
    pending = db.execute(select(RoboticsCommand).where(
        RoboticsCommand.tenant_id == ctx.tenant_id, RoboticsCommand.device_id == d.id,
        RoboticsCommand.status == CommandStatus.pending_approval.value, RoboticsCommand.issued_by == ctx.user_id,
        RoboticsCommand.action == body.action).order_by(RoboticsCommand.created_at.desc())).scalars().all()
    row = next((r for r in pending if params_hash(r.params) == context["params_sha256"]), None)
    try:
        dec = security.require_allowed(db, ctx, ACTION, resource, context)
    except ApprovalRequired as exc:
        aid = uuid.UUID(str((exc.details or {})["approval_id"]))
        if body.approval_id is not None and body.approval_id != aid:
            raise Forbidden("approval_id is not bound to this device/action/params", code="forbidden") from exc
        if row is None or row.approval_id != aid:
            _log(db, ctx, d, body, CommandStatus.pending_approval, simulated=sim, approval_id=aid)
        db.commit()
        raise
    except AppError as exc:  # policy denied / STOP
        _log(db, ctx, d, body, CommandStatus.rejected, simulated=sim, error=exc.message, row=row)
        db.commit()
        raise
    if body.approval_id is not None and dec.approval_id is not None and body.approval_id != dec.approval_id:
        raise Forbidden("approval_id is not bound to this device/action/params", code="forbidden")
    # 3) execute (simulation for simulated adapters)
    try:
        new_state, result = a.execute(d.state, body.action, body.params, _limits(db, ctx, d))
    except Unavailable as exc:
        c = _log(db, ctx, d, body, CommandStatus.unavailable, simulated=sim, approval_id=dec.approval_id,
                 error=exc.message, row=row)
    except ValueError as exc:
        c = _log(db, ctx, d, body, CommandStatus.failed, simulated=sim, approval_id=dec.approval_id, error=str(exc), row=row)
    else:
        d.state = new_state
        c = _log(db, ctx, d, body, CommandStatus.executed, simulated=sim, approval_id=dec.approval_id, result=result,
                 row=row)
    db.commit()
    return c


def overview_section(db: Session, ctx: AuthContext) -> dict[str, Any]:
    n = db.execute(select(func.count()).select_from(RoboticsDevice).where(
        RoboticsDevice.tenant_id == ctx.tenant_id)).scalar_one()
    c = db.execute(select(func.count()).select_from(RoboticsCommand).where(
        RoboticsCommand.tenant_id == ctx.tenant_id, RoboticsCommand.created_at >= utcnow() - timedelta(hours=24),
        RoboticsCommand.status == CommandStatus.executed.value)).scalar_one()
    return {"devices": int(n), "commands_24h": int(c), "simulated_only": True}

