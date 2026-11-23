"""RBAC business logic. All queries filter by tenant explicitly (defence in depth over the session filter)."""

from __future__ import annotations

import logging
import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..contracts.common import AuthContext
from ..contracts.rbac import (
    DEFAULT_ROLE_PERMISSIONS,
    PERMISSIONS,
    PermissionOut,
    RoleCreate,
    RoleOut,
    RoleUpdate,
    UserRolesIn,
    UserRolesOut,
    permissions_for_roles,
)
from ..errors import Conflict, NotFound, ValidationFailed
from .guards import ensure_can_grant
from .models import Role
from .store import get_store

log = logging.getLogger("aurora.rbac")

_BUILTIN_DESCRIPTIONS = {
    "owner": "Full access to the tenant (all permissions, including future ones)",
    "admin": "All catalogued permissions",
    "operator": "Operate the platform: approvals, tasks, models, providers, budgets, STOP",
    "analyst": "Read everything allowed, chat, submit tasks, write memory",
    "viewer": "Read-only access to non-sensitive areas",
}


def _audit(db: Session, ctx: AuthContext, action: str, resource_id: str | None, details: dict[str, Any]) -> None:
    """Record via the audit module. Only a missing module is tolerated (logged); real errors propagate."""
    try:
        from ..audit import service as audit_service
    except ImportError:
        log.warning("audit module unavailable; event not recorded: %s", action)
        return
    audit_service.record(db, ctx, action, resource_type="role" if action.startswith("rbac.role") else "user",
                         resource_id=resource_id, details=details)


def permission_catalogue() -> list[PermissionOut]:
    return [PermissionOut(key=k, description=v) for k, v in sorted(PERMISSIONS.items())]


def builtin_roles() -> list[RoleOut]:
    """Seeded default roles (code-defined; present for every tenant without DB rows)."""
    return [RoleOut(name=n, description=_BUILTIN_DESCRIPTIONS.get(n, ""), permissions=sorted(p), builtin=True)
            for n, p in DEFAULT_ROLE_PERMISSIONS.items()]


def _to_out(role: Role) -> RoleOut:
    return RoleOut(id=role.id, name=role.name, description=role.description or "",
                   permissions=sorted(role.permissions or []), builtin=False)


def custom_role_permissions(db: Session, tenant_id: uuid.UUID) -> dict[str, frozenset[str]]:
    rows = db.execute(select(Role).where(Role.tenant_id == tenant_id)).scalars().all()
    return {r.name: frozenset(r.permissions or []) for r in rows}


def _validate_permissions(perms: list[str]) -> list[str]:
    unknown = sorted({p for p in perms if p not in PERMISSIONS})
    if unknown:  # also rejects '*': wildcard is reserved for the built-in owner role
        raise ValidationFailed("Unknown permissions", details={"unknown": unknown})
    return sorted(set(perms))


def list_roles(db: Session, ctx: AuthContext) -> list[RoleOut]:
    rows = db.execute(select(Role).where(Role.tenant_id == ctx.tenant_id).order_by(Role.name)).scalars().all()
    return builtin_roles() + [_to_out(r) for r in rows]


def _get_custom(db: Session, ctx: AuthContext, role_id: uuid.UUID) -> Role:
    row = db.execute(select(Role).where(Role.id == role_id, Role.tenant_id == ctx.tenant_id)).scalar_one_or_none()
    if row is None:
        raise NotFound("Role not found")
    return row


def create_role(db: Session, ctx: AuthContext, body: RoleCreate) -> RoleOut:
    if body.name in DEFAULT_ROLE_PERMISSIONS:
        raise Conflict("Name is reserved by a built-in role", details={"name": body.name})
    perms = _validate_permissions(body.permissions)
    ensure_can_grant(ctx, perms, what="role permissions")
    role = Role(tenant_id=ctx.tenant_id, name=body.name, description=body.description, permissions=perms)
    exists = db.execute(select(Role.id).where(Role.tenant_id == ctx.tenant_id, Role.name == body.name)).first()
    if exists:
        raise Conflict("A role with this name already exists", details={"name": body.name})
    db.add(role)
    db.flush()
    _audit(db, ctx, "rbac.role.create", str(role.id), {"name": role.name, "permissions": perms})
    return _to_out(role)


def update_role(db: Session, ctx: AuthContext, role_id: uuid.UUID, body: RoleUpdate) -> RoleOut:
    role = _get_custom(db, ctx, role_id)
    changes: dict[str, Any] = {}
    if body.description is not None:
        role.description = body.description
        changes["description"] = body.description
    if body.permissions is not None:
        perms = _validate_permissions(body.permissions)
        old = set(role.permissions or [])
        ensure_can_grant(ctx, set(perms) ^ old, what="role permissions")  # added or removed beyond your own level
        role.permissions = perms
        changes["permissions"] = perms
    db.flush()
    _audit(db, ctx, "rbac.role.update", str(role.id), {"name": role.name, **changes})
    return _to_out(role)


def delete_role(db: Session, ctx: AuthContext, role_id: uuid.UUID) -> None:
    role = _get_custom(db, ctx, role_id)
    in_use = get_store().count_active_with_role(db, ctx.tenant_id, role.name)
    if in_use:
        raise Conflict("Role is assigned to users", details={"name": role.name, "users": in_use})
    db.delete(role)
    db.flush()
    _audit(db, ctx, "rbac.role.delete", str(role_id), {"name": role.name})


def _out_for(db: Session, tenant_id: uuid.UUID, user_id: uuid.UUID, roles: list[str]) -> UserRolesOut:
    perms = permissions_for_roles(roles, custom_role_permissions(db, tenant_id))
    return UserRolesOut(user_id=user_id, roles=roles, permissions=sorted(perms))


def get_user_roles(db: Session, ctx: AuthContext, user_id: uuid.UUID) -> UserRolesOut:
    roles = get_store().get_roles(db, ctx.tenant_id, user_id)
    if roles is None:
        raise NotFound("User not found")
    return _out_for(db, ctx.tenant_id, user_id, roles)


def set_user_roles(db: Session, ctx: AuthContext, user_id: uuid.UUID, body: UserRolesIn) -> UserRolesOut:
    store = get_store()
    current = store.get_roles(db, ctx.tenant_id, user_id)
    if current is None:
        raise NotFound("User not found")
    new = list(dict.fromkeys(body.roles))
    custom = custom_role_permissions(db, ctx.tenant_id)
    unknown = [r for r in new if r not in DEFAULT_ROLE_PERMISSIONS and r not in custom]
    if unknown:
        raise ValidationFailed("Unknown roles", details={"unknown": unknown})
    # Anyone adding or removing a role must hold everything that role grants (no escalation, no demoting superiors).
    changed = set(new) ^ set(current)
    table = {**DEFAULT_ROLE_PERMISSIONS, **custom}
    for r in changed:
        ensure_can_grant(ctx, table.get(r, frozenset()), what=f"role '{r}'")
    if ("owner" in current and "owner" not in new
            and store.count_active_with_role(db, ctx.tenant_id, "owner", exclude_user=user_id) == 0):
        raise Conflict("Cannot remove the last owner of the tenant")
    store.set_roles(db, ctx.tenant_id, user_id, new)
    _audit(db, ctx, "rbac.user_roles.set", str(user_id), {"before": current, "after": new})
    return _out_for(db, ctx.tenant_id, user_id, new)
