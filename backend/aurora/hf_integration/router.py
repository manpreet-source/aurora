"""Hugging Face routes (docs/CONTRACT.md, hf_integration table)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from ..config import Settings
from ..contracts.common import AuthContext, Page
from ..contracts.hf_integration import (
    DownloadPlanCreate,
    DownloadPlanOut,
    HFEndpointCheckIn,
    HFEndpointCheckOut,
    HFModelOut,
    HFStatusOut,
)
from ..deps import get_settings, get_tenant_db, require_permissions
from . import service

router = APIRouter(tags=["hf_integration"])
_read = require_permissions("hf:read")
_manage = require_permissions("hf:manage")


@router.get("/hf/status", response_model=HFStatusOut)
def status(ctx: AuthContext = Depends(_read), settings: Settings = Depends(get_settings)) -> HFStatusOut:
    return service.status(settings)


@router.get("/hf/models/search", response_model=list[HFModelOut])
def search(q: str | None = Query(None, max_length=200), pipeline_tag: str | None = Query(None, max_length=60),
           limit: int = Query(20, ge=1, le=100), ctx: AuthContext = Depends(_read),
           db: Session = Depends(get_tenant_db), settings: Settings = Depends(get_settings)) -> list[HFModelOut]:
    return service.search(db, ctx, settings, q, pipeline_tag, limit)


@router.get("/hf/models/detail", response_model=HFModelOut)
def detail(repo_id: str = Query(..., min_length=3, max_length=200, pattern=r"^[\w.-]+/[\w.-]+$"),
           ctx: AuthContext = Depends(_read), db: Session = Depends(get_tenant_db),
           settings: Settings = Depends(get_settings)) -> HFModelOut:
    return service.detail(db, ctx, settings, repo_id)


@router.post("/hf/download-plans", response_model=DownloadPlanOut, status_code=201)
def create_plan(body: DownloadPlanCreate, ctx: AuthContext = Depends(_manage), db: Session = Depends(get_tenant_db),
                settings: Settings = Depends(get_settings)) -> DownloadPlanOut:
    return service.create_plan(db, ctx, settings, body)


@router.get("/hf/download-plans", response_model=Page[DownloadPlanOut])
def list_plans(limit: int | None = Query(None, ge=1, le=200), cursor: str | None = None,
               ctx: AuthContext = Depends(_read), db: Session = Depends(get_tenant_db)) -> Page[DownloadPlanOut]:
    return service.list_plans(db, ctx, limit, cursor)


@router.post("/hf/endpoints/check", response_model=HFEndpointCheckOut)
def check_endpoint(body: HFEndpointCheckIn, ctx: AuthContext = Depends(_manage),
                   db: Session = Depends(get_tenant_db),
                   settings: Settings = Depends(get_settings)) -> HFEndpointCheckOut:
    return service.check_endpoint(db, ctx, settings, body)
