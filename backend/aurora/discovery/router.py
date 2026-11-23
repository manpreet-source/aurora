"""discovery routes (docs/CONTRACT.md, discovery table)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from ..contracts.common import AuthContext, Page
from ..contracts.discovery import (
    DiscoveryCreate,
    DiscoveryOut,
    DiscoveryStatus,
    FindingOut,
    GateDecisionIn,
    StageOut,
)
from ..deps import get_tenant_db, require_permissions
from . import service as svc

router = APIRouter(tags=["discovery"])
_read = require_permissions("discovery:read")
_run = require_permissions("discovery:run")
_review = require_permissions("discovery:review")
P = "/discovery/projects"


def _engine(request: Request) -> object | None:
    return getattr(request.app.state, "workflow_engine", None)


@router.post(P, response_model=DiscoveryOut, status_code=201)
def create(body: DiscoveryCreate, request: Request, ctx: AuthContext = Depends(_run),
           db: Session = Depends(get_tenant_db)) -> DiscoveryOut:
    p = svc.create_project(db, ctx, body)
    svc.submit_run(db, ctx, _engine(request), p)
    return DiscoveryOut(**svc.project_out(p))


@router.get(P, response_model=Page[DiscoveryOut])
def list_(limit: int = Query(50, ge=1, le=200), cursor: str | None = None, status: DiscoveryStatus | None = None,
          ctx: AuthContext = Depends(_read), db: Session = Depends(get_tenant_db)) -> Page[DiscoveryOut]:
    rows, nxt = svc.list_projects(db, ctx, limit=limit, cursor=cursor, status=status.value if status else None)
    return Page[DiscoveryOut](items=[DiscoveryOut(**svc.project_out(r)) for r in rows], next_cursor=nxt)


@router.get(f"{P}/{{did}}", response_model=DiscoveryOut)
def get(did: uuid.UUID, ctx: AuthContext = Depends(_read), db: Session = Depends(get_tenant_db)) -> DiscoveryOut:
    return DiscoveryOut(**svc.project_out(svc.get_project(db, ctx, did)))


@router.get(f"{P}/{{did}}/stages", response_model=list[StageOut])
def stages(did: uuid.UUID, ctx: AuthContext = Depends(_read), db: Session = Depends(get_tenant_db)) -> list[StageOut]:
    return [StageOut(**svc.stage_out(r)) for r in svc.stage_rows(db, ctx, did)]


@router.get(f"{P}/{{did}}/findings", response_model=list[FindingOut])
def findings(did: uuid.UUID, ctx: AuthContext = Depends(_read),
             db: Session = Depends(get_tenant_db)) -> list[FindingOut]:
    return [FindingOut(**svc.finding_out(f)) for f in svc.list_findings(db, ctx, did)]


@router.post(f"{P}/{{did}}/gates/{{stage}}/decide", response_model=DiscoveryOut)
def decide(did: uuid.UUID, stage: str, body: GateDecisionIn, request: Request, ctx: AuthContext = Depends(_review),
           db: Session = Depends(get_tenant_db)) -> DiscoveryOut:
    return DiscoveryOut(**svc.project_out(svc.decide_gate(db, ctx, _engine(request), did, stage, body)))


@router.post(f"{P}/{{did}}/cancel", response_model=DiscoveryOut)
def cancel(did: uuid.UUID, request: Request, ctx: AuthContext = Depends(_run),
           db: Session = Depends(get_tenant_db)) -> DiscoveryOut:
    return DiscoveryOut(**svc.project_out(svc.cancel_project(db, ctx, _engine(request), did)))
