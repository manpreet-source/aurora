"""Routes for /api/v1/providers (see CONTRACT section 6)."""

from __future__ import annotations

import hashlib
import json
import uuid

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy.orm import Session

from aurora.contracts.common import AuthContext
from aurora.contracts.gateway import ProviderCreate, ProviderOut, ProviderTestOut, ProviderUpdate
from aurora.deps import get_tenant_db, require_permissions
from aurora.idempotency import IdempotencyGuard

from . import service

router = APIRouter(tags=["gateway_providers"])


@router.get("/providers", response_model=list[ProviderOut])
def list_providers(ctx: AuthContext = Depends(require_permissions("providers:read")),
                   db: Session = Depends(get_tenant_db)) -> list[ProviderOut]:
    return service.list_providers(db, ctx)


@router.post("/providers", status_code=201, response_model=ProviderOut)
def create_provider(body: ProviderCreate, request: Request,
                    ctx: AuthContext = Depends(require_permissions("providers:manage")),
                    db: Session = Depends(get_tenant_db)):  # noqa: ANN201
    payload = body.model_dump(mode="json")
    if body.api_key:  # never persist the key, even inside the idempotency fingerprint
        payload["api_key"] = hashlib.sha256(body.api_key.encode()).hexdigest()
    guard = IdempotencyGuard(db, ctx, request, json.dumps(payload, sort_keys=True))
    if guard.replay is not None:
        return guard.replay
    out = service.create_provider(db, ctx, body)
    return guard.store(201, out.model_dump(mode="json"))


@router.get("/providers/{id}", response_model=ProviderOut)
def get_provider(id: uuid.UUID, ctx: AuthContext = Depends(require_permissions("providers:read")),
                 db: Session = Depends(get_tenant_db)) -> ProviderOut:
    return service.get_provider(db, ctx, id)


@router.patch("/providers/{id}", response_model=ProviderOut)
def update_provider(id: uuid.UUID, body: ProviderUpdate,
                    ctx: AuthContext = Depends(require_permissions("providers:manage")),
                    db: Session = Depends(get_tenant_db)) -> ProviderOut:
    return service.update_provider(db, ctx, id, body)


@router.delete("/providers/{id}", status_code=204)
def delete_provider(id: uuid.UUID, ctx: AuthContext = Depends(require_permissions("providers:manage")),
                    db: Session = Depends(get_tenant_db)) -> Response:
    service.delete_provider(db, ctx, id)
    return Response(status_code=204)


@router.post("/providers/{id}/test", response_model=ProviderTestOut)
def test_provider(id: uuid.UUID, ctx: AuthContext = Depends(require_permissions("providers:manage")),
                  db: Session = Depends(get_tenant_db)) -> ProviderTestOut:
    return service.test_provider(db, ctx, id)
