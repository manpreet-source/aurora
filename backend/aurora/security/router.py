"""security routes (mounted at /api/v1)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from ..contracts.common import AuthContext, Page
from ..contracts.security import (
    ApprovalDecisionIn,
    ApprovalOut,
    ApprovalStatus,
    DecisionOut,
    EvaluateIn,
    FindingRecordOut,
    PolicyCreate,
    PolicyOut,
    PolicyUpdate,
    ScanIn,
    ScanOut,
    ScanVerdict,
    SecurityOverview,
    StopIn,
    StopStateOut,
)
from ..deps import get_tenant_db, require_permissions
from . import service
from .ratelimit import RateLimiter

router = APIRouter(tags=["security"])

# Per-process limiters on the endpoints that do CPU work on caller-supplied input.
scan_limiter = RateLimiter(limit=60, window_seconds=60)
evaluate_limiter = RateLimiter(limit=120, window_seconds=60)


def _policy(p: object) -> PolicyOut:
    return PolicyOut(**service.policy_out(p))  # type: ignore[arg-type]


@router.get("/security/overview", response_model=SecurityOverview)
def get_overview(ctx: AuthContext = Depends(require_permissions("security:read")),
                 db: Session = Depends(get_tenant_db)) -> SecurityOverview:
    return service.overview(db, ctx)


@router.get("/security/policies", response_model=list[PolicyOut])
def list_policies(ctx: AuthContext = Depends(require_permissions("security:read")),
                  db: Session = Depends(get_tenant_db)) -> list[PolicyOut]:
    return [_policy(p) for p in service.list_policies(db, ctx)]


@router.post("/security/policies", response_model=PolicyOut, status_code=201)
def create_policy(body: PolicyCreate, ctx: AuthContext = Depends(require_permissions("security:manage")),
                  db: Session = Depends(get_tenant_db)) -> PolicyOut:
    return _policy(service.create_policy(db, ctx, body))


@router.patch("/security/policies/{id}", response_model=PolicyOut)
def update_policy(id: uuid.UUID, body: PolicyUpdate,
                  ctx: AuthContext = Depends(require_permissions("security:manage")),
                  db: Session = Depends(get_tenant_db)) -> PolicyOut:
    return _policy(service.update_policy(db, ctx, id, body))


@router.post("/security/evaluate", response_model=DecisionOut)
def evaluate(body: EvaluateIn, ctx: AuthContext = Depends(require_permissions("security:read")),
             db: Session = Depends(get_tenant_db)) -> DecisionOut:
    evaluate_limiter.enforce((ctx.tenant_id, ctx.user_id))
    return service.evaluate(db, ctx, body.action, body.resource, body.context)


@router.get("/security/approvals", response_model=Page[ApprovalOut])
def list_approvals(limit: int = Query(50, ge=1, le=200), cursor: str | None = None,
                   status: ApprovalStatus | None = None,
                   ctx: AuthContext = Depends(require_permissions("security:read")),
                   db: Session = Depends(get_tenant_db)) -> Page[ApprovalOut]:
    rows, nxt = service.list_approvals(db, ctx, limit=limit, cursor=cursor, status=status)
    return Page[ApprovalOut](items=[ApprovalOut.model_validate(r) for r in rows], next_cursor=nxt)


@router.get("/security/approvals/{id}", response_model=ApprovalOut)
def get_approval(id: uuid.UUID, ctx: AuthContext = Depends(require_permissions("security:read")),
                 db: Session = Depends(get_tenant_db)) -> ApprovalOut:
    return ApprovalOut.model_validate(service.get_approval(db, ctx, id))


@router.post("/security/approvals/{id}/decide", response_model=ApprovalOut)
def decide_approval(id: uuid.UUID, body: ApprovalDecisionIn,
                    ctx: AuthContext = Depends(require_permissions("security:approve")),
                    db: Session = Depends(get_tenant_db)) -> ApprovalOut:
    return ApprovalOut.model_validate(service.decide_approval(db, ctx, id, body.decision, body.note))


@router.get("/security/stop", response_model=StopStateOut)
def get_stop(ctx: AuthContext = Depends(require_permissions("security:read")),
             db: Session = Depends(get_tenant_db)) -> StopStateOut:
    return service.stop_state(db, ctx)


@router.post("/security/stop", response_model=StopStateOut)
def engage_stop(body: StopIn, ctx: AuthContext = Depends(require_permissions("security:stop")),
                db: Session = Depends(get_tenant_db)) -> StopStateOut:
    return service.engage_stop(db, ctx, body)


@router.post("/security/stop/release", response_model=StopStateOut)
def release_stop(ctx: AuthContext = Depends(require_permissions("security:stop")),
                 db: Session = Depends(get_tenant_db)) -> StopStateOut:
    return service.release_stop(db, ctx)


@router.post("/security/scan", response_model=ScanOut)
def scan(body: ScanIn, ctx: AuthContext = Depends(require_permissions("security:read")),
         db: Session = Depends(get_tenant_db)) -> ScanOut:
    scan_limiter.enforce((ctx.tenant_id, ctx.user_id))
    return service.scan_text(db, ctx, body.text, body.source)


@router.get("/security/findings", response_model=Page[FindingRecordOut])
def list_findings(limit: int = Query(50, ge=1, le=200), cursor: str | None = None,
                  verdict: ScanVerdict | None = None,
                  ctx: AuthContext = Depends(require_permissions("security:read")),
                  db: Session = Depends(get_tenant_db)) -> Page[FindingRecordOut]:
    rows, nxt = service.list_findings(db, ctx, limit=limit, cursor=cursor, verdict=verdict)
    return Page[FindingRecordOut](items=[FindingRecordOut.model_validate(r) for r in rows], next_cursor=nxt)
