"""evo_release routes (docs/CONTRACT.md, evo_release table)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from ..contracts.common import AuthContext, Page
from ..contracts.evo_release import (
    AdvanceStageIn,
    ConfigTarget,
    ConfigVersionOut,
    DeploymentEventOut,
    MonitorOut,
    ReleaseCreate,
    ReleaseOut,
    ReleaseStatus,
    RollbackIn,
)
from ..deps import get_tenant_db, require_permissions
from . import service

router = APIRouter(tags=["evo_release"])
_read = require_permissions("evolution:read")
_release = require_permissions("evolution:release")
_rollback = require_permissions("evolution:rollback")


@router.post("/evolution/releases", response_model=ReleaseOut, status_code=201)
def create_release(body: ReleaseCreate, ctx: AuthContext = Depends(_release), db: Session = Depends(get_tenant_db)) -> ReleaseOut:
    return service.create_release(db, ctx, body)


@router.get("/evolution/releases", response_model=Page[ReleaseOut])
def list_releases(limit: int = Query(50, ge=1, le=200), cursor: str | None = None, status: ReleaseStatus | None = None,
                  ctx: AuthContext = Depends(_read), db: Session = Depends(get_tenant_db)) -> Page[ReleaseOut]:
    items, nxt = service.list_releases(db, ctx, limit=limit, cursor=cursor, status=status)
    return Page[ReleaseOut](items=items, next_cursor=nxt)


@router.get("/evolution/releases/{id}", response_model=ReleaseOut)
def get_release(id: uuid.UUID, ctx: AuthContext = Depends(_read), db: Session = Depends(get_tenant_db)) -> ReleaseOut:
    return service.get_release(db, ctx, id)


@router.post("/evolution/releases/{id}/advance", response_model=ReleaseOut)
def advance(id: uuid.UUID, body: AdvanceStageIn, ctx: AuthContext = Depends(_release),
            db: Session = Depends(get_tenant_db)) -> ReleaseOut:
    return service.advance(db, ctx, id, body)


@router.post("/evolution/releases/{id}/rollback", response_model=ReleaseOut)
def rollback(id: uuid.UUID, body: RollbackIn, ctx: AuthContext = Depends(_rollback),
             db: Session = Depends(get_tenant_db)) -> ReleaseOut:
    return service.rollback(db, ctx, id, body)


@router.get("/evolution/releases/{id}/monitor", response_model=MonitorOut)
def monitor(id: uuid.UUID, ctx: AuthContext = Depends(_read), db: Session = Depends(get_tenant_db)) -> MonitorOut:
    return service.monitor(db, ctx, id)


@router.post("/evolution/releases/{id}/check", response_model=MonitorOut)
def check(id: uuid.UUID, ctx: AuthContext = Depends(_release), db: Session = Depends(get_tenant_db)) -> MonitorOut:
    return service.check(db, ctx, id)


@router.get("/evolution/releases/{id}/events", response_model=list[DeploymentEventOut])
def events(id: uuid.UUID, ctx: AuthContext = Depends(_read), db: Session = Depends(get_tenant_db)) -> list[DeploymentEventOut]:
    return service.list_events(db, ctx, id)


@router.get("/evolution/config", response_model=list[ConfigVersionOut])
def active_config(ctx: AuthContext = Depends(_read), db: Session = Depends(get_tenant_db)) -> list[ConfigVersionOut]:
    return service.active_config(db, ctx)


@router.get("/evolution/config/history", response_model=Page[ConfigVersionOut])
def config_history(limit: int = Query(50, ge=1, le=200), cursor: str | None = None, target: ConfigTarget | None = None,
                   ctx: AuthContext = Depends(_read), db: Session = Depends(get_tenant_db)) -> Page[ConfigVersionOut]:
    items, nxt = service.config_history(db, ctx, limit=limit, cursor=cursor, target=target)
    return Page[ConfigVersionOut](items=items, next_cursor=nxt)
