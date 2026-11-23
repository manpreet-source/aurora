"""Seeded role/permission catalogue checks (roles are code-defined, so seeding is idempotent by construction)."""

from __future__ import annotations

from ..contracts.permissions import APPROVER_ONLY, SEPARATED_PAIRS
from ..contracts.rbac import DEFAULT_ROLE_PERMISSIONS, PERMISSIONS
from ..contracts.routes import ROUTES

# Roles that intentionally hold the whole catalogue; separation is then enforced by services (requester != approver).
CATALOGUE_WIDE_ROLES: frozenset[str] = frozenset({"owner", "admin"})


def seeded_roles() -> dict[str, frozenset[str]]:
    """The built-in role table (same object contents on every call; nothing is written, so re-seeding is a no-op)."""
    return dict(DEFAULT_ROLE_PERMISSIONS)


def missing_route_permissions() -> list[str]:
    """Route permissions absent from the catalogue (must be empty)."""
    return sorted({r.perm for r in ROUTES if r.perm and r.perm not in PERMISSIONS})


def separation_violations() -> list[tuple[str, str, str]]:
    """(role, proposer_perm, approver_perm) for any role below catalogue-wide holding both sides of a pair."""
    out: list[tuple[str, str, str]] = []
    for role, perms in DEFAULT_ROLE_PERMISSIONS.items():
        if role in CATALOGUE_WIDE_ROLES:
            continue
        out += [(role, a, b) for a, b in SEPARATED_PAIRS if a in perms and b in perms]
    return out


def approver_only_violations() -> list[tuple[str, str]]:
    """Non-catalogue-wide roles holding an approver-only permission."""
    return [(role, p) for role, perms in DEFAULT_ROLE_PERMISSIONS.items() if role not in CATALOGUE_WIDE_ROLES
            for p in sorted(APPROVER_ONLY & perms)]
