"""Integration routes (mounted at /api/v1)."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from ..config import Settings
from ..contracts.common import AuthContext
from ..contracts.integrations import IntegrationOut, IntegrationTestOut
from ..deps import get_settings, get_tenant_db, require_permissions
from . import service

router = APIRouter(tags=["integrations"])


@router.get("/integrations", response_model=list[IntegrationOut])
def list_integrations(ctx: AuthContext = Depends(require_permissions("integrations:read")),
                      db: Session = Depends(get_tenant_db),
                      settings: Settings = Depends(get_settings)) -> list[IntegrationOut]:
    return service.list_integrations(db, ctx, settings)


@router.get("/integrations/{key}", response_model=IntegrationOut)
def get_integration(key: str, ctx: AuthContext = Depends(require_permissions("integrations:read")),
                    db: Session = Depends(get_tenant_db),
                    settings: Settings = Depends(get_settings)) -> IntegrationOut:
    return service.get_integration(db, ctx, settings, key)


@router.post("/integrations/{key}/test", response_model=IntegrationTestOut)
def test_integration(key: str, ctx: AuthContext = Depends(require_permissions("integrations:test")),
                     db: Session = Depends(get_tenant_db),
                     settings: Settings = Depends(get_settings)) -> IntegrationTestOut:
    return service.test_integration(db, ctx, settings, key)
