"""agent_messages routes (docs/CONTRACT.md, agent_messages table)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from ..contracts.agent_messages import (
    AgentMessage,
    AgentMessageOut,
    AgentRunOut,
    ConflictOut,
    ConflictResolveIn,
    DelegationGraphOut,
    ValidateMessageOut,
)
from ..contracts.common import AuthContext, Page
from ..deps import get_tenant_db, require_permissions
from . import service

router = APIRouter(tags=["agent_messages"])
_read = require_permissions("agents:read")
_run = require_permissions("agents:run")
_review = require_permissions("collab:review")


@router.get("/agent-runs", response_model=Page[AgentRunOut])
def list_runs(limit: int = Query(50, ge=1, le=200), cursor: str | None = None, status: str | None = None,
              agent: str | None = None, ctx: AuthContext = Depends(_read),
              db: Session = Depends(get_tenant_db)) -> Page[AgentRunOut]:
    items, nxt = service.list_runs(db, ctx, limit=limit, cursor=cursor, status=status, agent=agent)
    return Page[AgentRunOut](items=items, next_cursor=nxt)


@router.get("/agent-runs/{id}", response_model=AgentRunOut)
def get_run(id: uuid.UUID, ctx: AuthContext = Depends(_read), db: Session = Depends(get_tenant_db)) -> AgentRunOut:
    return service.get_run(db, ctx, id)


@router.get("/agent-runs/{id}/messages", response_model=Page[AgentMessageOut])
def list_messages(id: uuid.UUID, limit: int = Query(50, ge=1, le=200), cursor: str | None = None,
                  ctx: AuthContext = Depends(_read), db: Session = Depends(get_tenant_db)) -> Page[AgentMessageOut]:
    items, nxt = service.list_messages(db, ctx, id, limit=limit, cursor=cursor)
    return Page[AgentMessageOut](items=items, next_cursor=nxt)


@router.get("/agent-runs/{id}/graph", response_model=DelegationGraphOut)
def get_graph(id: uuid.UUID, ctx: AuthContext = Depends(_read),
              db: Session = Depends(get_tenant_db)) -> DelegationGraphOut:
    return service.graph(db, ctx, id)


@router.post("/agent-runs/{id}/cancel", response_model=AgentRunOut)
def cancel(id: uuid.UUID, ctx: AuthContext = Depends(_run), db: Session = Depends(get_tenant_db)) -> AgentRunOut:
    return service.cancel_run(db, ctx, id)


@router.get("/agent-runs/{id}/conflicts", response_model=list[ConflictOut])
def conflicts(id: uuid.UUID, ctx: AuthContext = Depends(_read), db: Session = Depends(get_tenant_db)) -> list[ConflictOut]:
    return service.list_conflicts(db, ctx, id)


@router.post("/agent-conflicts/{id}/resolve", response_model=ConflictOut)
def resolve(id: uuid.UUID, body: ConflictResolveIn, ctx: AuthContext = Depends(_review),
            db: Session = Depends(get_tenant_db)) -> ConflictOut:
    return service.resolve_conflict(db, ctx, id, body)


@router.post("/agent-messages/validate", response_model=ValidateMessageOut)
def validate(body: AgentMessage, ctx: AuthContext = Depends(_read),
             db: Session = Depends(get_tenant_db)) -> ValidateMessageOut:
    return service.validate_message(db, ctx, body)
