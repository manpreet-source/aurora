"""Conversation routes (mounted at /api/v1)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy.orm import Session

from ..contracts.common import AuthContext, Page
from ..contracts.conversations import (
    ConversationCreate,
    ConversationOut,
    ConversationUpdate,
    MessageOut,
    SearchHit,
)
from ..deps import get_tenant_db, require_permissions
from ..idempotency import IdempotencyGuard
from . import service

router = APIRouter(tags=["conversations"])
_PERM = "chat:use"


@router.get("/conversations", response_model=Page[ConversationOut])
def list_conversations(limit: int = Query(50, ge=1, le=200), cursor: str | None = None,
                       archived: bool | None = None, pinned: bool | None = None, q: str | None = Query(None, max_length=200),
                       ctx: AuthContext = Depends(require_permissions(_PERM)),
                       db: Session = Depends(get_tenant_db)) -> Page[ConversationOut]:
    return service.list_conversations(db, ctx, limit=limit, cursor=cursor, archived=archived, pinned=pinned, q=q)


@router.post("/conversations", response_model=ConversationOut, status_code=201)
def create_conversation(body: ConversationCreate, request: Request,
                        ctx: AuthContext = Depends(require_permissions(_PERM)),
                        db: Session = Depends(get_tenant_db)) -> Response:
    guard = IdempotencyGuard(db, ctx, request, body.model_dump_json())
    if guard.replay is not None:
        return guard.replay
    out = service.create(db, ctx, title=body.title, model_id=body.model_id, system_prompt=body.system_prompt)
    return guard.store(201, out.model_dump(mode="json"))


@router.get("/conversations/search", response_model=Page[SearchHit])
def search_messages(q: str = Query(..., min_length=1, max_length=200), limit: int = Query(50, ge=1, le=200),
                    cursor: str | None = None, ctx: AuthContext = Depends(require_permissions(_PERM)),
                    db: Session = Depends(get_tenant_db)) -> Page[SearchHit]:
    return service.search(db, ctx, q, limit=limit, cursor=cursor)


@router.get("/conversations/{id}", response_model=ConversationOut)
def get_conversation(id: uuid.UUID, ctx: AuthContext = Depends(require_permissions(_PERM)),
                     db: Session = Depends(get_tenant_db)) -> ConversationOut:
    return ConversationOut.model_validate(service.get_owned(db, ctx, id, write=False))


@router.patch("/conversations/{id}", response_model=ConversationOut)
def update_conversation(id: uuid.UUID, body: ConversationUpdate,
                        ctx: AuthContext = Depends(require_permissions(_PERM)),
                        db: Session = Depends(get_tenant_db)) -> ConversationOut:
    return service.update(db, ctx, id, body)


@router.delete("/conversations/{id}", status_code=204)
def delete_conversation(id: uuid.UUID, ctx: AuthContext = Depends(require_permissions(_PERM)),
                        db: Session = Depends(get_tenant_db)) -> Response:
    service.delete(db, ctx, id)
    return Response(status_code=204)


@router.get("/conversations/{id}/messages", response_model=Page[MessageOut])
def list_messages(id: uuid.UUID, limit: int = Query(50, ge=1, le=200), cursor: str | None = None,
                  ctx: AuthContext = Depends(require_permissions(_PERM)),
                  db: Session = Depends(get_tenant_db)) -> Page[MessageOut]:
    return service.list_messages(db, ctx, id, limit=limit, cursor=cursor)
