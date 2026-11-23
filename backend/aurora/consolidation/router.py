"""Consolidation routes (docs/CONTRACT.md, consolidation table)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from ..contracts.common import AuthContext, Page
from ..contracts.consolidation import (
    ContradictionOut,
    ContradictionResolveIn,
    DuplicateDecisionIn,
    DuplicateGroupOut,
    PoisonDecisionIn,
    PoisonReviewItemOut,
    RecordVersionOut,
    RunCreate,
    RunOut,
)
from ..deps import get_tenant_db, require_permissions
from . import service

router = APIRouter(tags=["consolidation"])
_read = require_permissions("consolidation:read")
_manage = require_permissions("consolidation:manage")


@router.post("/consolidation/runs", response_model=RunOut, status_code=202)
def start_run(body: RunCreate, request: Request, ctx: AuthContext = Depends(_manage),
              db: Session = Depends(get_tenant_db)) -> JSONResponse:
    out = service.start_run(db, ctx, body, getattr(request.app.state, "workflow_engine", None))
    return JSONResponse(status_code=202, content=out.model_dump(mode="json"))


@router.get("/consolidation/runs", response_model=Page[RunOut])
def list_runs(limit: int = Query(50, ge=1, le=200), cursor: str | None = None, kind: str | None = None,
              state: str | None = None, ctx: AuthContext = Depends(_read),
              db: Session = Depends(get_tenant_db)) -> Page[RunOut]:
    items, nxt = service.list_runs(db, ctx, limit=limit, cursor=cursor, kind=kind, state=state)
    return Page[RunOut](items=items, next_cursor=nxt)


@router.get("/consolidation/runs/{id}", response_model=RunOut)
def get_run(id: uuid.UUID, ctx: AuthContext = Depends(_read), db: Session = Depends(get_tenant_db)) -> RunOut:
    return service.get_run(db, ctx, id)


@router.get("/consolidation/duplicates", response_model=Page[DuplicateGroupOut])
def list_duplicates(limit: int = Query(50, ge=1, le=200), cursor: str | None = None, status: str | None = None,
                    ctx: AuthContext = Depends(_read), db: Session = Depends(get_tenant_db)) -> Page[DuplicateGroupOut]:
    items, nxt = service.list_duplicates(db, ctx, limit=limit, cursor=cursor, status=status)
    return Page[DuplicateGroupOut](items=items, next_cursor=nxt)


@router.post("/consolidation/duplicates/{id}/decision", response_model=DuplicateGroupOut)
def decide_duplicate(id: uuid.UUID, body: DuplicateDecisionIn, ctx: AuthContext = Depends(_manage),
                     db: Session = Depends(get_tenant_db)) -> DuplicateGroupOut:
    return service.decide_duplicate(db, ctx, id, body)


@router.get("/consolidation/contradictions", response_model=Page[ContradictionOut])
def list_contradictions(limit: int = Query(50, ge=1, le=200), cursor: str | None = None, status: str | None = None,
                        ctx: AuthContext = Depends(_read), db: Session = Depends(get_tenant_db)) -> Page[ContradictionOut]:
    items, nxt = service.list_contradictions(db, ctx, limit=limit, cursor=cursor, status=status)
    return Page[ContradictionOut](items=items, next_cursor=nxt)


@router.post("/consolidation/contradictions/{id}/resolve", response_model=ContradictionOut)
def resolve_contradiction(id: uuid.UUID, body: ContradictionResolveIn, ctx: AuthContext = Depends(_manage),
                          db: Session = Depends(get_tenant_db)) -> ContradictionOut:
    return service.resolve_contradiction(db, ctx, id, body)


@router.get("/consolidation/poison-review", response_model=Page[PoisonReviewItemOut])
def list_poison(limit: int = Query(50, ge=1, le=200), cursor: str | None = None, status: str | None = None,
                ctx: AuthContext = Depends(_read), db: Session = Depends(get_tenant_db)) -> Page[PoisonReviewItemOut]:
    items, nxt = service.list_poison(db, ctx, limit=limit, cursor=cursor, status=status)
    return Page[PoisonReviewItemOut](items=items, next_cursor=nxt)


@router.post("/consolidation/poison-review/{id}/decision", response_model=PoisonReviewItemOut)
def decide_poison(id: uuid.UUID, body: PoisonDecisionIn, ctx: AuthContext = Depends(_manage),
                  db: Session = Depends(get_tenant_db)) -> PoisonReviewItemOut:
    return service.decide_poison(db, ctx, id, body)


@router.get("/consolidation/records/{record_id}/versions", response_model=list[RecordVersionOut])
def record_versions(record_id: uuid.UUID, ctx: AuthContext = Depends(_read),
                    db: Session = Depends(get_tenant_db)) -> list[RecordVersionOut]:
    return service.record_versions(db, ctx, record_id)
