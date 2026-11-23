"""agent_graph routes (docs/CONTRACT.md, agent_graph table)."""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from ..contracts.agent_graph import (
    CheckpointOut,
    WorkflowCreate,
    WorkflowOut,
    WorkflowResumeIn,
    WorkflowStatus,
)
from ..contracts.common import AuthContext, Page
from ..deps import get_tenant_db, require_permissions
from ..idempotency import IdempotencyGuard
from . import service

router = APIRouter(tags=["agent_graph"])
_read = require_permissions("agents:read")
_run = require_permissions("agents:run")


def _engine(request: Request) -> Any:
    return getattr(request.app.state, "workflow_engine", None)


@router.post("/agent-workflows", response_model=WorkflowOut, status_code=201)
def create_workflow(body: WorkflowCreate, request: Request, ctx: AuthContext = Depends(_run),
                    db: Session = Depends(get_tenant_db)) -> JSONResponse:
    guard = IdempotencyGuard(db, ctx, request, body.model_dump_json())
    if guard.replay is not None:
        return guard.replay
    out = service.create(db, ctx, body, _engine(request))
    return guard.store(201, out.model_dump(mode="json"))


@router.get("/agent-workflows", response_model=Page[WorkflowOut])
def list_workflows(limit: int = Query(50, ge=1, le=200), cursor: str | None = None,
                   status: WorkflowStatus | None = None, ctx: AuthContext = Depends(_read),
                   db: Session = Depends(get_tenant_db)) -> Page[WorkflowOut]:
    items, nxt = service.list_workflows(db, ctx, limit=limit, cursor=cursor, status=status)
    return Page[WorkflowOut](items=items, next_cursor=nxt)


@router.get("/agent-workflows/{id}", response_model=WorkflowOut)
def get_workflow(id: uuid.UUID, ctx: AuthContext = Depends(_read), db: Session = Depends(get_tenant_db)) -> WorkflowOut:
    return service.get_workflow(db, ctx, id)


@router.get("/agent-workflows/{id}/checkpoints", response_model=list[CheckpointOut])
def checkpoints(id: uuid.UUID, ctx: AuthContext = Depends(_read),
                db: Session = Depends(get_tenant_db)) -> list[CheckpointOut]:
    return service.list_checkpoints(db, ctx, id)


@router.post("/agent-workflows/{id}/resume", response_model=WorkflowOut)
def resume_workflow(id: uuid.UUID, body: WorkflowResumeIn, request: Request, ctx: AuthContext = Depends(_run),
                    db: Session = Depends(get_tenant_db)) -> WorkflowOut:
    return service.resume(db, ctx, id, body, _engine(request))


@router.post("/agent-workflows/{id}/cancel", response_model=WorkflowOut)
def cancel_workflow(id: uuid.UUID, request: Request, ctx: AuthContext = Depends(_run),
                    db: Session = Depends(get_tenant_db)) -> WorkflowOut:
    return service.cancel(db, ctx, id, _engine(request))
