"""Phase 2-9 catalogue: route permissions exist, seeding is stable, separation of duties holds."""

from __future__ import annotations

import pytest
from aurora.contracts.permissions import APPROVER_ONLY, EXT_PERMISSIONS, SEPARATED_PAIRS
from aurora.contracts.rbac import DEFAULT_ROLE_PERMISSIONS, PERMISSIONS, permissions_for_roles
from aurora.contracts.routes import ROUTES
from aurora.rbac import seed, service

REQUIRED_PREFIXES = ("agents:", "research:", "learning:", "evolution:", "sim:", "sandbox:", "quantum:",
                     "robotics:", "cognitive:", "backups:")


def test_every_route_permission_in_catalogue() -> None:
    assert seed.missing_route_permissions() == []
    assert all(r.perm in PERMISSIONS for r in ROUTES if r.perm)


def test_required_permission_families_present() -> None:
    assert "intelligence:execute" in PERMISSIONS
    for prefix in REQUIRED_PREFIXES:
        assert any(p.startswith(prefix) for p in PERMISSIONS), prefix
    assert set(EXT_PERMISSIONS) <= set(PERMISSIONS)


def test_catalogue_endpoint_lists_ext_permissions() -> None:
    keys = {p.key for p in service.permission_catalogue()}
    assert set(EXT_PERMISSIONS) <= keys


def test_seed_is_idempotent_and_roles_reference_known_perms() -> None:
    assert seed.seeded_roles() == seed.seeded_roles()
    assert {r.name for r in service.builtin_roles()} == set(DEFAULT_ROLE_PERMISSIONS)
    for role, perms in DEFAULT_ROLE_PERMISSIONS.items():
        if role != "owner":
            assert perms <= set(PERMISSIONS), role
    assert DEFAULT_ROLE_PERMISSIONS["owner"] == frozenset({"*"})
    assert DEFAULT_ROLE_PERMISSIONS["admin"] == frozenset(PERMISSIONS)


def test_no_limited_role_holds_both_sides_of_a_separated_pair() -> None:
    assert seed.separation_violations() == []
    assert seed.approver_only_violations() == []


@pytest.mark.parametrize("role", ["analyst", "operator", "viewer"])
def test_proposer_roles_cannot_approve(role: str) -> None:
    perms = permissions_for_roles([role])
    for _, approver in SEPARATED_PAIRS:
        assert approver not in perms
    assert not (APPROVER_ONLY & perms)


def test_intelligence_execute_not_for_viewer() -> None:
    assert "intelligence:execute" not in DEFAULT_ROLE_PERMISSIONS["viewer"]
    assert "intelligence:execute" in DEFAULT_ROLE_PERMISSIONS["analyst"]


def test_viewer_has_no_sensitive_reads() -> None:
    viewer = DEFAULT_ROLE_PERMISSIONS["viewer"]
    for p in ("backups:read", "sandbox:read", "robotics:read", "evolution:read", "learning:read"):
        assert p not in viewer


def test_combined_roles_can_still_combine_sides() -> None:
    """Documented limit: role combination on one user is not blocked by RBAC; services enforce requester != approver."""
    combined = permissions_for_roles(["analyst", "admin"])
    assert "evolution:propose" in combined and "evolution:approve" in combined
