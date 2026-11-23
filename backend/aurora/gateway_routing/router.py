"""gateway_routing routes (mounted at /api/v1). Thin: authorise, call service, shape."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.orm import Session

from aurora.contracts.common import AuthContext
from aurora.contracts.gateway import (
    CircuitOut,
    DiscoveryOut,
    ModelCreate,
    ModelUpdate,
    ProviderTestOut,
    ResolveIn,
    RouteDecision,
    RoutingPolicyOut,
    RoutingPolicyUpdate,
    UsageSummary,
)
from aurora.contracts.system import UsagePoint
from aurora.deps import get_tenant_db, require_permissions

from . import service

router = APIRouter(tags=["gateway_routing"])

Read = Depends(require_permissions("models:read"))
Manage = Depends(require_permissions("models:manage"))
UsageRead = Depends(require_permissions("budgets:read"))


@router.get("/models", response_model=list[service.ModelOutExt])
def list_models(provider_id: uuid.UUID | None = None, enabled: bool | None = None, capability: str | None = None,
                ctx: AuthContext = Read, db: Session = Depends(get_tenant_db)) -> list[service.ModelOutExt]:
    return service.list_models(db, ctx, provider_id=provider_id, enabled=enabled, capability=capability)


@router.post("/models", response_model=service.ModelOutExt, status_code=201)
def create_model(body: ModelCreate, ctx: AuthContext = Manage,
                 db: Session = Depends(get_tenant_db)) -> service.ModelOutExt:
    return service.create_model(db, ctx, body)


@router.post("/models/discover", response_model=DiscoveryOut)
def discover_models(ctx: AuthContext = Manage, db: Session = Depends(get_tenant_db)) -> DiscoveryOut:
    return service.discover(db, ctx)


@router.patch("/models/{id}", response_model=service.ModelOutExt)
def update_model(id: uuid.UUID, body: ModelUpdate, ctx: AuthContext = Manage,
                 db: Session = Depends(get_tenant_db)) -> service.ModelOutExt:
    return service.update_model(db, ctx, id, body)


@router.delete("/models/{id}", status_code=204)
def delete_model(id: uuid.UUID, ctx: AuthContext = Manage, db: Session = Depends(get_tenant_db)) -> Response:
    service.delete_model(db, ctx, id)
    return Response(status_code=204)


@router.post("/models/{id}/test", response_model=ProviderTestOut)
def test_model(id: uuid.UUID, ctx: AuthContext = Manage, db: Session = Depends(get_tenant_db)) -> ProviderTestOut:
    """Extra (additive): non-spending connectivity test for one registered model."""
    return service.test_model(db, ctx, id)


@router.get("/routing/policy", response_model=RoutingPolicyOut)
def get_policy(ctx: AuthContext = Read, db: Session = Depends(get_tenant_db)) -> RoutingPolicyOut:
    return service.get_policy(db, ctx)


@router.put("/routing/policy", response_model=RoutingPolicyOut)
def put_policy(body: RoutingPolicyUpdate, ctx: AuthContext = Manage,
               db: Session = Depends(get_tenant_db)) -> RoutingPolicyOut:
    return service.update_policy(db, ctx, body)


@router.post("/routing/resolve", response_model=RouteDecision)
def resolve(body: ResolveIn, ctx: AuthContext = Read, db: Session = Depends(get_tenant_db)) -> RouteDecision:
    return service.route(db, ctx, body)


@router.get("/routing/circuits", response_model=list[CircuitOut])
def circuits(ctx: AuthContext = Read, db: Session = Depends(get_tenant_db)) -> list[CircuitOut]:
    return service.list_circuits(db, ctx)


@router.get("/usage/summary", response_model=UsageSummary)
def usage_summary(since: datetime | None = None, until: datetime | None = None,
                  group_by: Literal["model", "provider", "day", "none"] = "none", ctx: AuthContext = UsageRead,
                  db: Session = Depends(get_tenant_db)) -> UsageSummary:
    return service.usage_summary(db, ctx, since=since, until=until, group_by=group_by)


@router.get("/usage/timeseries", response_model=list[UsagePoint])
def usage_timeseries(days: int = Query(7, ge=1, le=90), ctx: AuthContext = UsageRead,
                     db: Session = Depends(get_tenant_db)) -> list[UsagePoint]:
    return service.usage_timeseries(db, ctx, days)
