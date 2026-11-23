"""learning_validation routes (docs/CONTRACT.md, learning_validation table)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from ..contracts.common import AuthContext, Page
from ..contracts.learning_validation import (
    CandidateIn,
    CandidateOut,
    CandidateStatus,
    LeakageIn,
    LeakageReport,
    SplitIn,
    SplitOut,
    ValidationPolicyIn,
    ValidationPolicyOut,
    ValidationStatsOut,
)
from ..deps import get_tenant_db, require_permissions
from . import service as svc

router = APIRouter(tags=["learning_validation"])
_read = require_permissions("learning:read")
_review = require_permissions("learning:review")
_manage = require_permissions("learning:manage")
P = "/learning/validation"


@router.post(f"{P}/candidates", response_model=CandidateOut, status_code=201)
def validate_candidate(body: CandidateIn, ctx: AuthContext = Depends(_review),
                       db: Session = Depends(get_tenant_db)) -> CandidateOut:
    return svc.validate(db, ctx, body)


@router.get(f"{P}/candidates", response_model=Page[CandidateOut])
def list_candidates(limit: int = Query(50, ge=1, le=200), cursor: str | None = None,
                    status: CandidateStatus | None = None, ctx: AuthContext = Depends(_read),
                    db: Session = Depends(get_tenant_db)) -> Page[CandidateOut]:
    rows, nxt = svc.list_candidates(db, ctx, limit=limit, cursor=cursor, status=status.value if status else None)
    return Page[CandidateOut](items=[svc.out(r) for r in rows], next_cursor=nxt)


@router.get(f"{P}/stats", response_model=ValidationStatsOut)
def stats(ctx: AuthContext = Depends(_read), db: Session = Depends(get_tenant_db)) -> ValidationStatsOut:
    return svc.stats(db, ctx)


@router.get(f"{P}/policy", response_model=ValidationPolicyOut)
def get_policy(ctx: AuthContext = Depends(_read), db: Session = Depends(get_tenant_db)) -> ValidationPolicyOut:
    return svc.get_policy(db, ctx)


@router.put(f"{P}/policy", response_model=ValidationPolicyOut)
def put_policy(body: ValidationPolicyIn, ctx: AuthContext = Depends(_manage),
               db: Session = Depends(get_tenant_db)) -> ValidationPolicyOut:
    return svc.update_policy(db, ctx, body)


@router.post(f"{P}/leakage-check", response_model=LeakageReport)
def leakage_check(body: LeakageIn, ctx: AuthContext = Depends(_review),
                  db: Session = Depends(get_tenant_db)) -> LeakageReport:
    return svc.leakage_check(db, ctx, body)


@router.post(f"{P}/split", response_model=SplitOut)
def split(body: SplitIn, ctx: AuthContext = Depends(_review), db: Session = Depends(get_tenant_db)) -> SplitOut:
    return svc.make_split(db, ctx, body)


@router.get(f"{P}/candidates/{{cid}}", response_model=CandidateOut)
def get_candidate(cid: uuid.UUID, ctx: AuthContext = Depends(_read), db: Session = Depends(get_tenant_db)) -> CandidateOut:
    return svc.out(svc.get_candidate(db, ctx, cid))
