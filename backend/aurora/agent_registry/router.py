"""agent_registry routes (docs/CONTRACT.md, agent_registry table)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, Request, Response
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from ..contracts.agent_registry import (
    AgentCreate,
    AgentOut,
    AgentTemplateOut,
    AgentUpdate,
    AgentVersionOut,
    CollaborationRulesOut,
    InstantiateIn,
    ValidateOut,
)
from ..contracts.common import AuthContext, Page
from ..deps import get_tenant_db, require_permissions
from ..idempotency import IdempotencyGuard
from . import service

router = APIRouter(tags=["agent_registry"])
_read = require_permissions("agents:read")
_manage = require_permissions("agents:manage")


@router.get("/agents", response_model=Page[AgentOut])
def list_agents(limit: int = Query(50, ge=1, le=200), cursor: str | None = None, status: str | None = None,
                q: str | None = Query(None, max_length=200), ctx: AuthContext = Depends(_read),
                db: Session = Depends(get_tenant_db)) -> Page[AgentOut]:
    items, nxt = service.list_agents(db, ctx, limit=limit, cursor=cursor, status=status, q=q)
    return Page[AgentOut](items=items, next_cursor=nxt)


@router.post("/agents", response_model=AgentOut, status_code=201)
def create_agent(body: AgentCreate, request: Request, ctx: AuthContext = Depends(_manage),
                 db: Session = Depends(get_tenant_db)) -> JSONResponse:
    guard = IdempotencyGuard(db, ctx, request, body.model_dump_json())
    if guard.replay is not None:
        return guard.replay
    return guard.store(201, service.create_agent(db, ctx, body).model_dump(mode="json"))


@router.get("/agents/templates", response_model=list[AgentTemplateOut])
def list_templates(ctx: AuthContext = Depends(_read)) -> list[AgentTemplateOut]:
    return service.list_templates()


@router.post("/agents/templates/{key}/instantiate", response_model=AgentOut, status_code=201)
def instantiate(key: str, body: InstantiateIn, ctx: AuthContext = Depends(_manage),
                db: Session = Depends(get_tenant_db)) -> AgentOut:
    return service.instantiate(db, ctx, key, body)


@router.get("/agents/collaboration-rules", response_model=CollaborationRulesOut)
def collaboration_rules(ctx: AuthContext = Depends(_read), db: Session = Depends(get_tenant_db)) -> CollaborationRulesOut:
    return service.collaboration_rules(db, ctx)


@router.post("/agents/validate", response_model=ValidateOut)
def validate(body: AgentCreate, ctx: AuthContext = Depends(_manage), db: Session = Depends(get_tenant_db)) -> ValidateOut:
    return service.validate(db, ctx, body)


@router.get("/agents/{id}", response_model=AgentOut)
def get_agent(id: uuid.UUID, ctx: AuthContext = Depends(_read), db: Session = Depends(get_tenant_db)) -> AgentOut:
    return service.get_agent(db, ctx, id)


@router.patch("/agents/{id}", response_model=AgentOut)
def update_agent(id: uuid.UUID, body: AgentUpdate, ctx: AuthContext = Depends(_manage),
                 db: Session = Depends(get_tenant_db)) -> AgentOut:
    return service.update_agent(db, ctx, id, body)


@router.get("/agents/{id}/versions", response_model=list[AgentVersionOut])
def versions(id: uuid.UUID, ctx: AuthContext = Depends(_read), db: Session = Depends(get_tenant_db)) -> list[AgentVersionOut]:
    return service.list_versions(db, ctx, id)


@router.post("/agents/{id}/enable", response_model=AgentOut)
def enable(id: uuid.UUID, ctx: AuthContext = Depends(_manage), db: Session = Depends(get_tenant_db)) -> AgentOut:
    return service.enable(db, ctx, id)


@router.post("/agents/{id}/disable", response_model=AgentOut)
def disable(id: uuid.UUID, ctx: AuthContext = Depends(_manage), db: Session = Depends(get_tenant_db)) -> AgentOut:
    return service.disable(db, ctx, id)


@router.delete("/agents/{id}", status_code=204)
def retire(id: uuid.UUID, ctx: AuthContext = Depends(_manage), db: Session = Depends(get_tenant_db)) -> Response:
    service.retire(db, ctx, id)
    return Response(status_code=204)
