"""Compute service: limits, live status, leases and the local/cloud placement decision.

Cloud is available only when `CloudGpuExecutor` is configured from env (`cloud_executor_available()`); otherwise a
request that would need the cloud is denied with an honest reason. Time estimates are heuristics
(labelled `estimate_basis=heuristic`); no cloud cost is invented.
"""

from __future__ import annotations

import logging
import uuid
from typing import Any

import psutil
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..clock import utcnow
from ..contracts.common import AuthContext
from ..contracts.compute import (
    ComputeLimits,
    ComputeLimitsUpdate,
    ComputeStatusOut,
    HardwareOut,
    PlacementDecision,
    PlacementTarget,
    Sensitivity,
    WorkloadIn,
)
from ..contracts.system import ComputeSection
from ..db import Base
from .executors import cloud_executor_available as _cloud_available
from .hardware import ComputeProfile, classify_profile, detect_hardware
from .models import ComputeLease, ComputeLimitsRow

log = logging.getLogger("aurora.compute")


def cloud_executor_available() -> bool:
    """True only when the cloud GPU executor is fully configured via env (see executors.CloudGpuExecutor)."""
    return _cloud_available()


# ---------------------------------------------------------------- limits
def _row(db: Session, tenant_id: uuid.UUID) -> ComputeLimitsRow | None:
    return db.execute(select(ComputeLimitsRow).where(ComputeLimitsRow.tenant_id == tenant_id)).scalar_one_or_none()


def _to_limits(row: ComputeLimitsRow | None) -> ComputeLimits:
    if row is None:
        return ComputeLimits()
    return ComputeLimits(max_concurrent_tasks=row.max_concurrent_tasks, max_cpu_percent=row.max_cpu_percent,
                         max_ram_percent=row.max_ram_percent, cloud_enabled=row.cloud_enabled,
                         cloud_requires_approval=row.cloud_requires_approval)


def get_limits(db: Session, ctx: AuthContext) -> ComputeLimits:
    return _to_limits(_row(db, ctx.tenant_id))


def update_limits(db: Session, ctx: AuthContext, body: ComputeLimitsUpdate) -> ComputeLimits:
    changes = {k: v for k, v in body.model_dump(exclude_unset=True).items() if v is not None}
    row = _row(db, ctx.tenant_id)
    if row is None:
        row = ComputeLimitsRow(tenant_id=ctx.tenant_id)
        db.add(row)
    for k, v in changes.items():
        setattr(row, k, v)
    db.flush()
    try:
        from ..audit import service as audit_service  # lazy: audit may not be loaded
    except ImportError:
        log.warning("audit module unavailable; compute.limits.update not recorded")
    else:
        audit_service.record(db, ctx, "compute.limits.update", resource_type="compute_limits",
                             resource_id=str(row.id), details={"changed": sorted(changes), **changes})
    return _to_limits(row)


# ---------------------------------------------------------------- status & leases
def active_leases(db: Session, tenant_id: uuid.UUID) -> int:
    return int(db.execute(select(func.count()).select_from(ComputeLease).where(
        ComputeLease.tenant_id == tenant_id, ComputeLease.released_at.is_(None))).scalar_one())


def queued_tasks(db: Session, tenant_id: uuid.UUID) -> int:
    """Count of queued tasks, read from the tasks table when that module is loaded (0 otherwise)."""
    table = Base.metadata.tables.get("tasks_task")
    if table is None or "status" not in table.c or "tenant_id" not in table.c:
        return 0
    return int(db.execute(select(func.count()).select_from(table).where(
        table.c.tenant_id == tenant_id, table.c.status == "queued")).scalar_one())


def acquire_lease(db: Session, ctx: AuthContext, owner: str = "") -> uuid.UUID | None:
    """Take a concurrency slot. Returns the lease id, or None when the tenant is at max_concurrent_tasks."""
    if active_leases(db, ctx.tenant_id) >= get_limits(db, ctx).max_concurrent_tasks:
        return None
    lease = ComputeLease(tenant_id=ctx.tenant_id, owner=owner[:200], acquired_at=utcnow())
    db.add(lease)
    db.flush()
    return lease.id


def release_lease(db: Session, ctx: AuthContext, lease_id: uuid.UUID) -> bool:
    """Release a lease (idempotent). False if it does not exist for this tenant."""
    lease = db.execute(select(ComputeLease).where(ComputeLease.id == lease_id,
                                                  ComputeLease.tenant_id == ctx.tenant_id)).scalar_one_or_none()
    if lease is None:
        return False
    if lease.released_at is None:
        lease.released_at = utcnow()
        db.flush()
    return True


def get_status(db: Session, ctx: AuthContext) -> ComputeStatusOut:
    vm = psutil.virtual_memory()
    try:
        load: float | None = psutil.getloadavg()[0]
    except (AttributeError, OSError):
        load = None
    return ComputeStatusOut(
        cpu_percent=psutil.cpu_percent(interval=0.1), ram_percent=vm.percent, ram_available_mb=vm.available // 1024**2,
        load_avg_1m=load, active_leases=active_leases(db, ctx.tenant_id), queued=queued_tasks(db, ctx.tenant_id),
        cloud_enabled=get_limits(db, ctx).cloud_enabled, sampled_at=utcnow())


def overview(db: Session, ctx: AuthContext) -> dict[str, Any]:
    st = get_status(db, ctx)
    return ComputeSection(cpu_percent=st.cpu_percent, ram_percent=st.ram_percent,
                          accelerator=detect_hardware().accelerator, active_leases=st.active_leases,
                          cloud_enabled=st.cloud_enabled).model_dump()


# ---------------------------------------------------------------- placement
def estimate_local_seconds(w: WorkloadIn, profile: ComputeProfile) -> float:
    return round(w.est_tokens / profile.est_tokens_per_s, 1) if w.est_tokens > 0 else 0.0


def decide_placement(w: WorkloadIn, hw: HardwareOut, limits: ComputeLimits, *, active: int, cpu_percent: float,
                     ram_percent: float, ram_available_mb: int, cloud_available: bool) -> PlacementDecision:
    """Pure placement logic (no I/O). Confidential data is never placed in the cloud."""
    profile = classify_profile(hw)
    cons: dict[str, float | int | str | bool] = {
        "profile": profile.id, "profile_name": profile.name, "estimate_basis": "heuristic",
        "est_local_seconds": estimate_local_seconds(w, profile), "est_local_cost_usd": 0.0,
        "est_cloud_cost_usd": "unpriced" if cloud_available else "unavailable",
    }
    cloud_allowed = limits.cloud_enabled and cloud_available and w.data_sensitivity != Sensitivity.confidential

    def outcome(target: PlacementTarget, reason: str, approval: bool = False) -> PlacementDecision:
        return PlacementDecision(target=target, reason=reason, requires_approval=approval, constraints=cons,
                                 cloud_available=cloud_available)

    def cloud_or_deny(why: str) -> PlacementDecision:
        if cloud_allowed:
            return outcome(PlacementTarget.cloud, f"{why}; routed to cloud", limits.cloud_requires_approval)
        if w.data_sensitivity == Sensitivity.confidential:
            return outcome(PlacementTarget.deny, f"{why}; confidential data never leaves this machine")
        if not cloud_available:
            return outcome(PlacementTarget.deny, f"{why}; cloud execution is unavailable (no executor configured)")
        return outcome(PlacementTarget.deny, f"{why}; cloud is disabled in compute limits")

    if w.needs_gpu and hw.accelerator == "none":
        return cloud_or_deny("workload needs a GPU but none was detected")
    budget_mb = hw.ram_total_mb * limits.max_ram_percent / 100
    cons["ram_budget_mb"] = int(budget_mb)
    if w.est_memory_mb > budget_mb:
        return cloud_or_deny(f"estimated memory {w.est_memory_mb} MB exceeds the RAM budget of {int(budget_mb)} MB")
    if w.est_memory_mb > ram_available_mb:
        return outcome(PlacementTarget.queue, f"only {ram_available_mb} MB RAM available now; waiting for capacity")
    if active >= limits.max_concurrent_tasks:
        return outcome(PlacementTarget.queue, f"{active} of {limits.max_concurrent_tasks} concurrent slots in use")
    if cpu_percent > limits.max_cpu_percent:
        return outcome(PlacementTarget.queue, f"CPU at {cpu_percent:.0f}% exceeds limit {limits.max_cpu_percent:.0f}%")
    used_after = ram_percent + 100.0 * w.est_memory_mb / max(hw.ram_total_mb, 1)
    if used_after > limits.max_ram_percent:
        return outcome(PlacementTarget.queue, f"RAM would reach {used_after:.0f}% (limit {limits.max_ram_percent:.0f}%)")
    return outcome(PlacementTarget.local, f"fits local capacity (profile {profile.id}, {hw.accelerator} accelerator)")


def decide(db: Session, ctx: AuthContext, w: WorkloadIn) -> PlacementDecision:
    vm = psutil.virtual_memory()
    return decide_placement(w, detect_hardware(), get_limits(db, ctx), active=active_leases(db, ctx.tenant_id),
                            cpu_percent=psutil.cpu_percent(interval=0.1), ram_percent=vm.percent,
                            ram_available_mb=vm.available // 1024**2, cloud_available=cloud_executor_available())
