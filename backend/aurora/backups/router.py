"""Backup routes (mounted at /api/v1)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.orm import Session

from ..config import Settings
from ..contracts.backups import (
    BackupCreateIn,
    BackupOut,
    BackupVerifyOut,
    RestoreIn,
    RestoreOut,
    RetentionIn,
    RetentionOut,
    RotateOut,
)
from ..contracts.common import AuthContext, Page
from ..deps import get_settings, get_tenant_db, require_permissions
from . import service

router = APIRouter(tags=["backups"])


@router.get("/backups", response_model=Page[BackupOut])
def list_backups(limit: int | None = Query(None, ge=1, le=200), cursor: str | None = None, status: str | None = None,
                 ctx: AuthContext = Depends(require_permissions("backups:read")),
                 db: Session = Depends(get_tenant_db)) -> Page[BackupOut]:
    return service.list_backups(db, ctx, limit=limit, cursor=cursor, status=status)


@router.post("/backups", response_model=BackupOut, status_code=201)
def create_backup(body: BackupCreateIn, ctx: AuthContext = Depends(require_permissions("backups:create")),
                  db: Session = Depends(get_tenant_db), settings: Settings = Depends(get_settings)) -> BackupOut:
    return service.create_backup(db, ctx, body, settings=settings)


@router.get("/backups/retention", response_model=RetentionOut)
def get_retention(ctx: AuthContext = Depends(require_permissions("backups:read")),
                  db: Session = Depends(get_tenant_db), settings: Settings = Depends(get_settings)) -> RetentionOut:
    return service.get_retention(db, ctx, settings=settings)


@router.put("/backups/retention", response_model=RetentionOut)
def set_retention(body: RetentionIn, ctx: AuthContext = Depends(require_permissions("backups:manage")),
                  db: Session = Depends(get_tenant_db)) -> RetentionOut:
    return service.set_retention(db, ctx, body)


@router.post("/backups/rotate", response_model=RotateOut)
def rotate(ctx: AuthContext = Depends(require_permissions("backups:manage")),
           db: Session = Depends(get_tenant_db), settings: Settings = Depends(get_settings)) -> RotateOut:
    return service.rotate(db, ctx, settings=settings)


@router.get("/backups/{backup_id}", response_model=BackupOut)
def get_backup(backup_id: uuid.UUID, ctx: AuthContext = Depends(require_permissions("backups:read")),
               db: Session = Depends(get_tenant_db)) -> BackupOut:
    return service.get_backup(db, ctx, backup_id)


@router.post("/backups/{backup_id}/verify", response_model=BackupVerifyOut)
def verify_backup(backup_id: uuid.UUID, ctx: AuthContext = Depends(require_permissions("backups:create")),
                  db: Session = Depends(get_tenant_db), settings: Settings = Depends(get_settings)) -> BackupVerifyOut:
    return service.verify_backup(db, ctx, backup_id, settings=settings)


@router.post("/backups/{backup_id}/restore", response_model=RestoreOut)
def restore_backup(backup_id: uuid.UUID, body: RestoreIn,
                   ctx: AuthContext = Depends(require_permissions("backups:restore")),
                   db: Session = Depends(get_tenant_db), settings: Settings = Depends(get_settings)) -> RestoreOut:
    return service.restore_backup(db, ctx, backup_id, body, settings=settings)


@router.delete("/backups/{backup_id}", status_code=204)
def delete_backup(backup_id: uuid.UUID, ctx: AuthContext = Depends(require_permissions("backups:manage")),
                  db: Session = Depends(get_tenant_db), settings: Settings = Depends(get_settings)) -> Response:
    service.delete_backup(db, ctx, backup_id, settings=settings)
    return Response(status_code=204)
