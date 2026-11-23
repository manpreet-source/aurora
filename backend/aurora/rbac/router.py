"""RBAC routes (paths exactly as in contracts/routes.py; mounted at /api/v1)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Response
from sqlalchemy.orm import Session

from ..contracts.common import AuthContext
from ..contracts.rbac import (
    PermissionOut,
    RoleCreate,
    RoleOut,
    RoleUpdate,
    UserRolesIn,
    UserRolesOut,
)
from ..deps import get_tenant_db
from . import service
from .guards import require_permission

router = APIRouter(tags=["rbac"])


@router.get("/rbac/permissions", response_model=list[PermissionOut])
def list_permissions(_: AuthContext = Depends(require_permission("rbac:read"))) -> list[PermissionOut]:
    return service.permission_catalogue()


@router.get("/rbac/roles", response_model=list[RoleOut])
def list_roles(ctx: AuthContext = Depends(require_permission("rbac:read")),
               db: Session = Depends(get_tenant_db)) -> list[RoleOut]:
    return service.list_roles(db, ctx)


@router.post("/rbac/roles", response_model=RoleOut, status_code=201)
def create_role(body: RoleCreate, ctx: AuthContext = Depends(require_permission("rbac:manage")),
                db: Session = Depends(get_tenant_db)) -> RoleOut:
    return service.create_role(db, ctx, body)


@router.patch("/rbac/roles/{id}", response_model=RoleOut)
def update_role(id: uuid.UUID, body: RoleUpdate, ctx: AuthContext = Depends(require_permission("rbac:manage")),
                db: Session = Depends(get_tenant_db)) -> RoleOut:
    return service.update_role(db, ctx, id, body)


@router.delete("/rbac/roles/{id}", status_code=204)
def delete_role(id: uuid.UUID, ctx: AuthContext = Depends(require_permission("rbac:manage")),
                db: Session = Depends(get_tenant_db)) -> Response:
    service.delete_role(db, ctx, id)
    return Response(status_code=204)


@router.get("/rbac/users/{user_id}/roles", response_model=UserRolesOut)
def get_user_roles(user_id: uuid.UUID, ctx: AuthContext = Depends(require_permission("rbac:read")),
                   db: Session = Depends(get_tenant_db)) -> UserRolesOut:
    return service.get_user_roles(db, ctx, user_id)


@router.put("/rbac/users/{user_id}/roles", response_model=UserRolesOut)
def set_user_roles(user_id: uuid.UUID, body: UserRolesIn,
                   ctx: AuthContext = Depends(require_permission("rbac:manage")),
                   db: Session = Depends(get_tenant_db)) -> UserRolesOut:
    return service.set_user_roles(db, ctx, user_id, body)
