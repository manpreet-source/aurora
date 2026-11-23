"""system routes (mounted at /api/v1). Analytics routes are additive to the contract table."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy.orm import Session

from aurora.contracts.common import AuthContext
from aurora.contracts.system import ModuleStatusOut, OverviewState, SettingsUpdate, TenantSettings, VersionOut
from aurora.deps import get_tenant_db, require_permissions

from . import service
from .schemas import AnalyticsResult

router = APIRouter(tags=["system"])


@router.get("/overview/state", response_model=OverviewState)
def overview_state(request: Request, ctx: AuthContext = Depends(require_permissions("system:read")),
                   db: Session = Depends(get_tenant_db)) -> OverviewState:
    return service.overview_state(request.app, db, ctx)


@router.get("/system/modules", response_model=list[ModuleStatusOut])
def modules(request: Request, _: AuthContext = Depends(require_permissions("system:read"))) -> list[ModuleStatusOut]:
    return service.module_statuses(request.app)


@router.get("/system/version", response_model=VersionOut)
def version(request: Request, _: AuthContext = Depends(require_permissions("system:read"))) -> VersionOut:
    return service.version_info(request.app)


@router.get("/settings", response_model=TenantSettings)
def get_settings(ctx: AuthContext = Depends(require_permissions("settings:read")),
                 db: Session = Depends(get_tenant_db)) -> TenantSettings:
    return service.get_settings(db, ctx)


@router.patch("/settings", response_model=TenantSettings)
def patch_settings(body: SettingsUpdate, ctx: AuthContext = Depends(require_permissions("settings:manage")),
                   db: Session = Depends(get_tenant_db)) -> TenantSettings:
    return service.update_settings(db, ctx, body)


@router.get("/system/analytics/query", response_model=AnalyticsResult)
def analytics_query(dataset: Literal["usage", "tasks"] = "usage", group_by: str = "day",
                    since: datetime | None = None, until: datetime | None = None,
                    ctx: AuthContext = Depends(require_permissions("system:read")),
                    db: Session = Depends(get_tenant_db)) -> AnalyticsResult:
    return service.analytics_query(db, ctx, dataset=dataset, since=since, until=until, group_by=group_by)


@router.get("/system/analytics/export")
def analytics_export(dataset: Literal["usage", "tasks"] = "usage", group_by: str = "day",
                     format: Literal["csv", "json"] = Query("csv"),  # noqa: A002
                     since: datetime | None = None, until: datetime | None = None,
                     ctx: AuthContext = Depends(require_permissions("system:read")),
                     db: Session = Depends(get_tenant_db)) -> Response:
    body, media, name = service.export_analytics(db, ctx, dataset=dataset, since=since, until=until,
                                                 group_by=group_by, fmt=format)
    return Response(content=body, media_type=media, headers={
        "Content-Disposition": f'attachment; filename="{name}"', "Cache-Control": "no-store",
        "X-Content-Type-Options": "nosniff"})
