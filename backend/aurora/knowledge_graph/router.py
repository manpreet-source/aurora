"""knowledge_graph routes (docs/CONTRACT.md, knowledge_graph table)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.orm import Session

from ..contracts.common import AuthContext, Page
from ..contracts.knowledge_graph import (
    EntityCreate,
    EntityOut,
    EntityStatus,
    EntityUpdate,
    ExtractIn,
    ExtractOut,
    GraphBackendOut,
    GraphExportOut,
    GraphStatsOut,
    NeighbourhoodOut,
    PathOut,
    RelationshipCreate,
    RelationshipOut,
)
from ..deps import get_tenant_db, require_permissions
from . import backends
from . import service as svc

router = APIRouter(tags=["knowledge_graph"])
_read = require_permissions("knowledge:read")
_write = require_permissions("knowledge:write")
P = "/knowledge-graph"


@router.get(f"{P}/entities", response_model=Page[EntityOut])
def list_entities(limit: int = Query(50, ge=1, le=200), cursor: str | None = None,
                  type: str | None = Query(None, max_length=60), status: EntityStatus | None = None,  # noqa: A002
                  q: str | None = Query(None, max_length=200), ctx: AuthContext = Depends(_read),
                  db: Session = Depends(get_tenant_db)) -> Page[EntityOut]:
    rows, nxt = svc.list_entities(db, ctx, limit=limit, cursor=cursor, type_=type,
                                  status=status.value if status else None, q=q)
    return Page[EntityOut](items=[EntityOut(**svc.entity_out(r)) for r in rows], next_cursor=nxt)


@router.post(f"{P}/entities", response_model=EntityOut, status_code=201)
def create_entity(body: EntityCreate, ctx: AuthContext = Depends(_write),
                  db: Session = Depends(get_tenant_db)) -> EntityOut:
    return EntityOut(**svc.entity_out(svc.create_entity(db, ctx, body)))


@router.get(f"{P}/entities/{{eid}}", response_model=EntityOut)
def get_entity(eid: uuid.UUID, ctx: AuthContext = Depends(_read), db: Session = Depends(get_tenant_db)) -> EntityOut:
    return EntityOut(**svc.entity_out(svc.get_entity(db, ctx, eid)))


@router.patch(f"{P}/entities/{{eid}}", response_model=EntityOut)
def update_entity(eid: uuid.UUID, body: EntityUpdate, ctx: AuthContext = Depends(_write),
                  db: Session = Depends(get_tenant_db)) -> EntityOut:
    return EntityOut(**svc.entity_out(svc.update_entity(db, ctx, eid, body)))


@router.delete(f"{P}/entities/{{eid}}", status_code=204)
def delete_entity(eid: uuid.UUID, ctx: AuthContext = Depends(_write), db: Session = Depends(get_tenant_db)) -> Response:
    svc.delete_entity(db, ctx, eid)
    return Response(status_code=204)


@router.get(f"{P}/entities/{{eid}}/neighbourhood", response_model=NeighbourhoodOut)
def neighbourhood(eid: uuid.UUID, depth: int = Query(1, ge=1, le=3), limit: int = Query(100, ge=1, le=500),
                  ctx: AuthContext = Depends(_read), db: Session = Depends(get_tenant_db)) -> NeighbourhoodOut:
    return svc.neighbourhood(db, ctx, eid, depth=depth, limit=limit)


@router.get(f"{P}/relationships", response_model=Page[RelationshipOut])
def list_relationships(limit: int = Query(50, ge=1, le=200), cursor: str | None = None,
                       type: str | None = Query(None, max_length=60), entity_id: uuid.UUID | None = None,  # noqa: A002
                       ctx: AuthContext = Depends(_read), db: Session = Depends(get_tenant_db)) -> Page[RelationshipOut]:
    rows, nxt = svc.list_relationships(db, ctx, limit=limit, cursor=cursor, type_=type, entity_id=entity_id)
    return Page[RelationshipOut](items=[RelationshipOut(**svc.rel_out(r)) for r in rows], next_cursor=nxt)


@router.post(f"{P}/relationships", response_model=RelationshipOut, status_code=201)
def create_relationship(body: RelationshipCreate, ctx: AuthContext = Depends(_write),
                        db: Session = Depends(get_tenant_db)) -> RelationshipOut:
    return RelationshipOut(**svc.rel_out(svc.create_relationship(db, ctx, body)))


@router.delete(f"{P}/relationships/{{rid}}", status_code=204)
def delete_relationship(rid: uuid.UUID, ctx: AuthContext = Depends(_write),
                        db: Session = Depends(get_tenant_db)) -> Response:
    svc.delete_relationship(db, ctx, rid)
    return Response(status_code=204)


@router.get(f"{P}/path", response_model=PathOut)
def path(source: uuid.UUID, target: uuid.UUID, max_depth: int = Query(4, ge=1, le=6),
         ctx: AuthContext = Depends(_read), db: Session = Depends(get_tenant_db)) -> PathOut:
    return svc.shortest_path(db, ctx, source, target, max_depth=max_depth)


@router.post(f"{P}/extract", response_model=ExtractOut)
def extract(body: ExtractIn, ctx: AuthContext = Depends(_write), db: Session = Depends(get_tenant_db)) -> ExtractOut:
    return svc.extract(db, ctx, body)


@router.get(f"{P}/export", response_model=GraphExportOut)
def export(limit: int = Query(200, ge=1, le=1000), type: str | None = Query(None, max_length=60),  # noqa: A002
           ctx: AuthContext = Depends(_read), db: Session = Depends(get_tenant_db)) -> GraphExportOut:
    return svc.export_graph(db, ctx, limit=limit, type_=type)


@router.get(f"{P}/stats", response_model=GraphStatsOut)
def stats(ctx: AuthContext = Depends(_read), db: Session = Depends(get_tenant_db)) -> GraphStatsOut:
    return svc.stats(db, ctx)


@router.get(f"{P}/backends", response_model=list[GraphBackendOut])
def list_backends(ctx: AuthContext = Depends(_read)) -> list[GraphBackendOut]:
    return backends.list_backends()
