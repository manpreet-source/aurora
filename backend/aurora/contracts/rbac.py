"""RBAC contract: permission catalogue + default role grants (single source of truth)."""

from __future__ import annotations

import uuid

from pydantic import Field

from .common import RequestSchema, Schema
from .permissions import ANALYST_EXTRA, EXT_PERMISSIONS, OPERATOR_EXTRA, VIEWER_EXCLUDED_READS

_CORE_PERMISSIONS: dict[str, str] = {
    "users:read": "List and view users in the tenant",
    "users:manage": "Create, edit, deactivate users",
    "rbac:read": "View roles and permissions",
    "rbac:manage": "Create roles, assign roles",
    "audit:read": "Read and verify the audit log",
    "observability:read": "Read health detail and metrics",
    "security:read": "View policies, approvals, findings, STOP state",
    "security:manage": "Edit policies",
    "security:approve": "Decide approval requests",
    "security:stop": "Engage / release the STOP switch",
    "budgets:read": "View budgets and usage",
    "budgets:manage": "Create/edit budgets",
    "providers:read": "View model providers",
    "providers:manage": "Create/edit/test providers (handles API keys)",
    "models:read": "View model registry and routing",
    "models:manage": "Discover/register models, edit routing",
    "chat:use": "Create conversations, chat, upload files (own data)",
    "chat:read_all": "Read all tenant conversations",
    "tasks:read": "View tasks and events (own; all with tasks:manage)",
    "tasks:create": "Submit tasks",
    "tasks:manage": "Cancel/resume any task",
    "compute:read": "View hardware and placement",
    "compute:manage": "Edit compute limits",
    "memory:read": "Read/search memory records",
    "memory:write": "Create/edit own memory records",
    "memory:manage": "Verify, quarantine-release, purge any record",
    "integrations:read": "View integration status",
    "integrations:test": "Run integration tests",
    "system:read": "Overview state, modules, analytics",
    "settings:read": "Read tenant settings",
    "settings:manage": "Change tenant settings",
}
PERMISSIONS: dict[str, str] = {**_CORE_PERMISSIONS, **EXT_PERMISSIONS}  # Phase 2-9 names: contracts/permissions.py

_READ = {p for p in PERMISSIONS if p.endswith(":read")}
_ANALYST = _READ | {"chat:use", "tasks:create", "memory:write", "integrations:test"} | set(ANALYST_EXTRA)
_OPERATOR = _ANALYST | {"security:approve", "tasks:manage", "memory:manage", "compute:manage",
                        "models:manage", "providers:manage", "budgets:manage", "security:stop",
                        "chat:read_all"} | set(OPERATOR_EXTRA)
DEFAULT_ROLE_PERMISSIONS: dict[str, frozenset[str]] = {
    "owner": frozenset({"*"}),
    "admin": frozenset(set(PERMISSIONS)),
    "operator": frozenset(_OPERATOR),
    "analyst": frozenset(_ANALYST),
    "viewer": frozenset(_READ - {"audit:read", "observability:read", "rbac:read", "users:read"}
                       - set(VIEWER_EXCLUDED_READS)),
}
DEFAULT_ROLE = "viewer"


def permissions_for_roles(roles: list[str], custom: dict[str, frozenset[str]] | None = None) -> frozenset[str]:
    table = {**DEFAULT_ROLE_PERMISSIONS, **(custom or {})}
    out: set[str] = set()
    for r in roles:
        out |= table.get(r, frozenset())
    return frozenset(out)


class PermissionOut(Schema):
    key: str
    description: str


class RoleOut(Schema):
    id: uuid.UUID | None = None  # None for built-in roles
    name: str
    description: str = ""
    permissions: list[str]
    builtin: bool = True


class RoleCreate(RequestSchema):
    name: str = Field(min_length=2, max_length=48, pattern=r"^[a-z][a-z0-9_-]*$")
    description: str = ""
    permissions: list[str]


class RoleUpdate(RequestSchema):
    description: str | None = None
    permissions: list[str] | None = None


class UserRolesIn(RequestSchema):
    roles: list[str] = Field(min_length=1)


class UserRolesOut(Schema):
    user_id: uuid.UUID
    roles: list[str]
    permissions: list[str]
