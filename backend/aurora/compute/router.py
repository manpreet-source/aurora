"""Compute routes (mounted at /api/v1)."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from ..contracts.common import AuthContext
from ..contracts.compute import (
    ComputeLimits,
    ComputeLimitsUpdate,
    ComputeStatusOut,
    HardwareOut,
    PlacementDecision,
    WorkloadIn,
)
from ..deps import get_tenant_db, require_permissions
from . import service
from .hardware import detect_hardware

router = APIRouter(tags=["compute"])


@router.get("/compute/hardware", response_model=HardwareOut)
def hardware(ctx: AuthContext = Depends(require_permissions("compute:read"))) -> HardwareOut:
    return detect_hardware()


@router.get("/compute/status", response_model=ComputeStatusOut)
def status(ctx: AuthContext = Depends(require_permissions("compute:read")),
           db: Session = Depends(get_tenant_db)) -> ComputeStatusOut:
    return service.get_status(db, ctx)


@router.get("/compute/limits", response_model=ComputeLimits)
def get_limits(ctx: AuthContext = Depends(require_permissions("compute:read")),
               db: Session = Depends(get_tenant_db)) -> ComputeLimits:
    return service.get_limits(db, ctx)


@router.put("/compute/limits", response_model=ComputeLimits)
def put_limits(body: ComputeLimitsUpdate, ctx: AuthContext = Depends(require_permissions("compute:manage")),
               db: Session = Depends(get_tenant_db)) -> ComputeLimits:
    return service.update_limits(db, ctx, body)


@router.post("/compute/decide", response_model=PlacementDecision)
def decide(body: WorkloadIn, ctx: AuthContext = Depends(require_permissions("compute:read")),
           db: Session = Depends(get_tenant_db)) -> PlacementDecision:
    return service.decide(db, ctx, body)
