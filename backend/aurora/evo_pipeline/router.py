"""evo_pipeline routes (docs/CONTRACT.md, evo_pipeline table)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from ..contracts.common import AuthContext, Page
from ..contracts.evo_pipeline import (
    AdvanceIn,
    ApproveIn,
    EvidenceOut,
    ExperimentIn,
    ObservationOut,
    ProposalCreate,
    ProposalOut,
    RejectIn,
    ScanIn,
    ScanOut,
    SecurityReviewIn,
)
from ..contracts.sandbox import SandboxRunIn, SandboxRunOut
from ..deps import get_tenant_db, require_permissions
from . import service as svc

router = APIRouter(tags=["evo_pipeline"])
_read = require_permissions("evolution:read")
_propose = require_permissions("evolution:propose")
_review = require_permissions("evolution:review")
_approve = require_permissions("evolution:approve")
P = "/evolution"


@router.get(f"{P}/observations", response_model=Page[ObservationOut])
def list_observations(limit: int = Query(50, ge=1, le=200), cursor: str | None = None, source: str | None = None,
                      ctx: AuthContext = Depends(_read), db: Session = Depends(get_tenant_db)) -> Page[ObservationOut]:
    rows, nxt = svc.list_observations(db, ctx, limit=limit, cursor=cursor, source=source)
    return Page[ObservationOut](items=[svc.obs_out(r) for r in rows], next_cursor=nxt)


@router.post(f"{P}/observations/scan", response_model=ScanOut)
def scan(body: ScanIn, ctx: AuthContext = Depends(_propose), db: Session = Depends(get_tenant_db)) -> ScanOut:
    return svc.scan(db, ctx, body)


@router.get(f"{P}/proposals", response_model=Page[ProposalOut])
def list_proposals(limit: int = Query(50, ge=1, le=200), cursor: str | None = None, stage: str | None = None,
                   kind: str | None = None, ctx: AuthContext = Depends(_read),
                   db: Session = Depends(get_tenant_db)) -> Page[ProposalOut]:
    rows, nxt = svc.list_proposals(db, ctx, limit=limit, cursor=cursor, stage=stage, kind=kind)
    return Page[ProposalOut](items=[svc.out(r) for r in rows], next_cursor=nxt)


@router.post(f"{P}/proposals", response_model=ProposalOut, status_code=201)
def create_proposal(body: ProposalCreate, ctx: AuthContext = Depends(_propose),
                    db: Session = Depends(get_tenant_db)) -> ProposalOut:
    return svc.create_proposal(db, ctx, body)


@router.get(f"{P}/proposals/{{pid}}", response_model=ProposalOut)
def get_proposal(pid: uuid.UUID, ctx: AuthContext = Depends(_read), db: Session = Depends(get_tenant_db)) -> ProposalOut:
    return svc.out(svc.get(db, ctx, pid))


@router.post(f"{P}/proposals/{{pid}}/advance", response_model=ProposalOut)
def advance(pid: uuid.UUID, body: AdvanceIn, ctx: AuthContext = Depends(_propose),
            db: Session = Depends(get_tenant_db)) -> ProposalOut:
    return svc.advance(db, ctx, pid, body)


@router.post(f"{P}/proposals/{{pid}}/experiment", response_model=ProposalOut, status_code=202)
def experiment(pid: uuid.UUID, body: ExperimentIn, ctx: AuthContext = Depends(_propose),
               db: Session = Depends(get_tenant_db)) -> ProposalOut:
    return svc.run_experiment(db, ctx, pid, body)


@router.post(f"{P}/proposals/{{pid}}/sandbox", response_model=SandboxRunOut, status_code=201)
def sandbox(pid: uuid.UUID, body: SandboxRunIn, ctx: AuthContext = Depends(_propose),
            db: Session = Depends(get_tenant_db)) -> SandboxRunOut:
    return svc.run_sandbox(db, ctx, pid, body)


@router.post(f"{P}/proposals/{{pid}}/security-review", response_model=ProposalOut)
def security_review(pid: uuid.UUID, body: SecurityReviewIn, ctx: AuthContext = Depends(_review),
                    db: Session = Depends(get_tenant_db)) -> ProposalOut:
    return svc.record_review(db, ctx, pid, body)


@router.post(f"{P}/proposals/{{pid}}/approve", response_model=ProposalOut)
def approve(pid: uuid.UUID, body: ApproveIn, ctx: AuthContext = Depends(_approve),
            db: Session = Depends(get_tenant_db)) -> ProposalOut:
    return svc.approve(db, ctx, pid, body)


@router.post(f"{P}/proposals/{{pid}}/reject", response_model=ProposalOut)
def reject(pid: uuid.UUID, body: RejectIn, ctx: AuthContext = Depends(_review),
           db: Session = Depends(get_tenant_db)) -> ProposalOut:
    return svc.reject(db, ctx, pid, body)


@router.get(f"{P}/proposals/{{pid}}/evidence", response_model=EvidenceOut)
def get_evidence(pid: uuid.UUID, ctx: AuthContext = Depends(_read), db: Session = Depends(get_tenant_db)) -> EvidenceOut:
    return svc.evidence(db, ctx, pid)
