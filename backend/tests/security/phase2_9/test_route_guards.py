"""Static guard inspection: every new route is wired to authentication, its contract permission, and a tenant-bound
session (FastAPI dependency tree, no request is made). The dynamic counterpart (403/404 behaviour) lives elsewhere."""

from __future__ import annotations

import re
from typing import Any

import pytest
from aurora.contracts.routes_base import Route
from aurora.deps import get_auth_context, get_db, get_tenant_db
from fastapi.routing import APIRoute

from .test_cross_tenant_routes import NEW_ROUTES

PREFIX = "/api/v1"
# Routes that legitimately have no tenant-bound DB session (reason documented). Anything else must use get_tenant_db.
_STATELESS = "stateless catalogue / pure computation: reads no tenant data"
NO_TENANT_DB: dict[tuple[str, str], str] = {(m, p): _STATELESS for m, p in (
    ("GET", "/collab/modes"), ("GET", "/agents/templates"), ("POST", "/embeddings/rerank"), ("GET", "/research/sources"),
    ("GET", "/knowledge-graph/backends"), ("GET", "/learning/workflows"), ("GET", "/eval/suites"),
    ("GET", "/training/trainers"), ("GET", "/sandbox/capabilities"), ("POST", "/sandbox/analyze"),
    ("GET", "/simulation/status"), ("POST", "/simulation/scenarios/validate"), ("GET", "/simulation/domains"),
    ("GET", "/simulation/domains/{name}"), ("GET", "/quantum/capabilities"), ("GET", "/quantum/providers"),
    ("POST", "/quantum/providers/crosscheck"), ("GET", "/quantum/providers/{name}/capabilities"),
    ("POST", "/quantum/vqe/demo"), ("GET", "/robotics/adapters"), ("GET", "/rls/status"), ("GET", "/rls/script"))}


def _walk(dep: Any) -> list[Any]:
    out = [dep.call]
    for d in dep.dependencies:
        out.extend(_walk(d))
    return out


def _perms_of(fn: Any) -> tuple[str, ...] | None:
    if getattr(fn, "__qualname__", "").startswith("require_permissions.<locals>"):
        for cell in fn.__closure__ or ():
            if isinstance(cell.cell_contents, tuple) and all(isinstance(x, str) for x in cell.cell_contents):
                return tuple(cell.cell_contents)
    return None


@pytest.fixture
def live(app, client) -> dict[tuple[str, str], APIRoute]:  # noqa: ANN001
    out: dict[tuple[str, str], APIRoute] = {}
    for inc in app.routes:  # FastAPI wraps each include_router() call; the module's own APIRoutes are `original_router`
        for r in getattr(getattr(inc, "original_router", None), "routes", ()):
            if isinstance(r, APIRoute):
                for m in r.methods:
                    out[(m, re.sub(r"\{[^}/]+\}", "{}", r.path))] = r
    return out


def _route(live: dict[tuple[str, str], APIRoute], r: Route) -> APIRoute:
    key = (r.method, re.sub(r"\{[^}/]+\}", "{}", r.path))
    assert key in live, f"{r.method} {r.path} is in the contract but not in the app"
    return live[key]


@pytest.mark.parametrize("route", [r for r in NEW_ROUTES if not r.public], ids=lambda r: f"{r.method} {r.path}")
def test_route_is_authenticated_permissioned_and_tenant_bound(live, route: Route) -> None:
    api = _route(live, route)
    calls = _walk(api.dependant)
    assert get_auth_context in calls, "no authentication dependency in the route's dependency tree"
    perms = [p for p in (_perms_of(c) for c in calls) if p]
    if route.perm:
        assert any(route.perm in p for p in perms), f"declared permission {route.perm} is not enforced (found {perms})"
    if (route.method, route.path) in NO_TENANT_DB:
        direct = [d.call for d in api.dependant.dependencies]  # get_auth_context itself depends on get_db: look 1 level up
        assert get_db not in direct, "a 'stateless' route must not take an un-tenanted DB session"
    elif route.module != "core_auth":
        tenant_bound = get_tenant_db in calls or route.module in {"object_storage", "telemetry", "hf_integration"} \
            or any(getattr(c, "__name__", "").startswith("_tenant") for c in calls)
        assert tenant_bound, "route takes no tenant-bound DB session (get_tenant_db) and is not on the reviewed list"


def test_no_new_route_is_public(live) -> None:  # noqa: ANN001
    for r in NEW_ROUTES:
        if r.public:
            assert (r.method, r.path) in {("POST", "/auth/password/forgot"), ("POST", "/auth/password/reset")}


def test_every_mutating_new_route_requires_a_permission_or_is_self_service(live) -> None:  # noqa: ANN001
    self_service = {("POST", "/notifications/read-all"), ("PUT", "/notifications/preferences"),
                    ("POST", "/notifications/{id}/read"), ("DELETE", "/auth/sessions/{id}"),
                    ("POST", "/auth/mfa/enroll"), ("POST", "/auth/mfa/verify"), ("POST", "/auth/mfa/disable"),
                    ("POST", "/auth/mfa/recovery-codes"), ("POST", "/auth/password/forgot"),
                    ("POST", "/auth/password/reset")}
    unguarded = [f"{r.method} {r.path}" for r in NEW_ROUTES
                 if r.method in {"POST", "PUT", "PATCH", "DELETE"} and not r.perm and (r.method, r.path) not in self_service]
    assert not unguarded, f"mutating routes with no permission: {unguarded}"
