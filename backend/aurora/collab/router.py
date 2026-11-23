"""collab routes (docs/CONTRACT.md, collab table)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from ..contracts.collab import (
    CollabSettingsIn,
    CollabSettingsOut,
    ExpertInputIn,
    ExpertInputOut,
    FeedbackIn,
    FeedbackOut,
    ModeOut,
    ProposalCreate,
    ProposalDecisionIn,
    ProposalOut,
    ReviewItemOut,
    ReviewResolveIn,
)
from ..contracts.common import AuthContext, Page
from ..deps import get_tenant_db, require_permissions
from ..idempotency import IdempotencyGuard
from . import service

router = APIRouter(tags=["collab"])
_read = require_permissions("collab:read")
_write = require_permissions("collab:write")
_review = require_permissions("collab:review")


@router.get("/collab/modes", response_model=list[ModeOut])
def modes(ctx: AuthContext = Depends(_read)) -> list[ModeOut]:
    return list(service.MODES)


@router.get("/collab/settings", response_model=CollabSettingsOut)
def get_settings(ctx: AuthContext = Depends(_read), db: Session = Depends(get_tenant_db)) -> CollabSettingsOut:
    return service.get_settings(db, ctx)


@router.put("/collab/settings", response_model=CollabSettingsOut)
def put_settings(body: CollabSettingsIn, ctx: AuthContext = Depends(_review),
                 db: Session = Depends(get_tenant_db)) -> CollabSettingsOut:
    return service.update_settings(db, ctx, body)


@router.post("/collab/proposals", response_model=ProposalOut, status_code=201)
def create_proposal(body: ProposalCreate, request: Request, ctx: AuthContext = Depends(_write),
                    db: Session = Depends(get_tenant_db)) -> JSONResponse:
    guard = IdempotencyGuard(db, ctx, request, body.model_dump_json())
    if guard.replay is not None:
        return guard.replay
    out = service.create_proposal(db, ctx, body)
    return guard.store(201, out.model_dump(mode="json"))


@router.get("/collab/proposals", response_model=Page[ProposalOut])
def list_proposals(limit: int = Query(50, ge=1, le=200), cursor: str | None = None, status: str | None = None,
                   mode: str | None = None, domain: str | None = None, ctx: AuthContext = Depends(_read),
                   db: Session = Depends(get_tenant_db)) -> Page[ProposalOut]:
    items, nxt = service.list_proposals(db, ctx, limit=limit, cursor=cursor, status=status, mode=mode, domain=domain)
    return Page[ProposalOut](items=items, next_cursor=nxt)


@router.get("/collab/proposals/{id}", response_model=ProposalOut)
def get_proposal(id: uuid.UUID, ctx: AuthContext = Depends(_read), db: Session = Depends(get_tenant_db)) -> ProposalOut:
    return service.get_proposal(db, ctx, id)


@router.post("/collab/proposals/{id}/decision", response_model=ProposalOut)
def decide(id: uuid.UUID, body: ProposalDecisionIn, ctx: AuthContext = Depends(_review),
           db: Session = Depends(get_tenant_db)) -> ProposalOut:
    return service.decide_proposal(db, ctx, id, body)


@router.post("/collab/proposals/{id}/execute", response_model=ProposalOut)
def execute(id: uuid.UUID, ctx: AuthContext = Depends(_write), db: Session = Depends(get_tenant_db)) -> ProposalOut:
    return service.execute_proposal(db, ctx, id)


@router.post("/collab/feedback", response_model=FeedbackOut, status_code=201)
def create_feedback(body: FeedbackIn, ctx: AuthContext = Depends(_write),
                    db: Session = Depends(get_tenant_db)) -> FeedbackOut:
    return service.create_feedback(db, ctx, body)


@router.get("/collab/feedback", response_model=Page[FeedbackOut])
def list_feedback(limit: int = Query(50, ge=1, le=200), cursor: str | None = None, target_type: str | None = None,
                  target_id: str | None = None, ctx: AuthContext = Depends(_read),
                  db: Session = Depends(get_tenant_db)) -> Page[FeedbackOut]:
    items, nxt = service.list_feedback(db, ctx, limit=limit, cursor=cursor, target_type=target_type,
                                       target_id=target_id)
    return Page[FeedbackOut](items=items, next_cursor=nxt)


@router.post("/collab/expert-knowledge", response_model=ExpertInputOut, status_code=201)
def expert_knowledge(body: ExpertInputIn, ctx: AuthContext = Depends(_write),
                     db: Session = Depends(get_tenant_db)) -> ExpertInputOut:
    return service.create_expert_input(db, ctx, body)


@router.get("/collab/review-queue", response_model=Page[ReviewItemOut])
def review_queue(limit: int = Query(50, ge=1, le=200), cursor: str | None = None, status: str | None = None,
                 kind: str | None = None, ctx: AuthContext = Depends(_read),
                 db: Session = Depends(get_tenant_db)) -> Page[ReviewItemOut]:
    items, nxt = service.list_review_queue(db, ctx, limit=limit, cursor=cursor, status=status, kind=kind)
    return Page[ReviewItemOut](items=items, next_cursor=nxt)


@router.post("/collab/review-queue/{id}/resolve", response_model=ReviewItemOut)
def resolve(id: uuid.UUID, body: ReviewResolveIn, ctx: AuthContext = Depends(_review),
            db: Session = Depends(get_tenant_db)) -> ReviewItemOut:
    return service.resolve_review(db, ctx, id, body)
