"""Every route requires authentication except an explicit, minimal allowlist; every declared permission is enforced."""

from __future__ import annotations

import re

import pytest
from aurora.contracts.routes import ROUTES
from fastapi import FastAPI
from fastapi.testclient import TestClient

from .conftest import fill

PREFIX = "/api/v1"
# The ONLY unauthenticated surface. Adding to this set is a security decision: it must be reviewed.
PUBLIC_API = {
    ("POST", "/auth/register"), ("POST", "/auth/login"), ("POST", "/auth/refresh"), ("POST", "/auth/logout"),
    ("GET", "/health/live"), ("GET", "/health/ready"),
    # Phase 9 (auth_ext), reviewed: reset flow cannot be authenticated by definition; the forgot route always answers
    # 202 (no user enumeration) and the reset route needs a single-use, expiring, hashed token.
    ("POST", "/auth/password/forgot"), ("POST", "/auth/password/reset"),
}
# Infrastructure endpoints outside the API prefix / docs (no tenant data).
PUBLIC_INFRA = {("GET", "/healthz"), ("GET", "/docs"), ("GET", "/docs/oauth2-redirect"),
                ("GET", f"{PREFIX}/openapi.json")}
KNOWN_UNDOCUMENTED: set[tuple[str, str]] = set()  # contract now lists analytics + models/{id}/test
SAFE_ONLY = {"HEAD", "OPTIONS"}


def _norm(p: str) -> str:
    return re.sub(r"\{[^}/]+\}", "{}", p)


def enumerate_routes(app: FastAPI, client: TestClient) -> set[tuple[str, str]]:
    """(METHOD, path template) from the OpenAPI schema plus top-level routes (docs, healthz)."""
    out: set[tuple[str, str]] = set()
    for path, ops in client.get(f"{PREFIX}/openapi.json").json()["paths"].items():
        out |= {(m.upper(), path) for m in ops}
    for r in app.routes:
        for m in getattr(r, "methods", None) or ():
            if m not in SAFE_ONLY:
                out.add((m, r.path))
    return out


def test_public_allowlist_matches_contract() -> None:
    contract_public = {(r.method, r.path) for r in ROUTES if r.public}
    assert contract_public == PUBLIC_API, "contract public routes drifted from the reviewed allowlist"


def test_enumeration_is_not_vacuous(app: FastAPI, client: TestClient) -> None:
    routes = enumerate_routes(app, client)
    loaded = _loaded(app)
    assert len(routes) >= len([r for r in ROUTES if r.module in loaded and not r.ext]) * 0.9
    delivered_later = {("POST", "/auth/password/forgot"), ("POST", "/auth/password/reset")}  # auth_ext routes
    assert {(m, PREFIX + p) for m, p in PUBLIC_API - delivered_later} <= routes


def test_every_route_requires_auth_except_allowlist(app: FastAPI, client: TestClient) -> None:
    client.cookies.clear()
    allowed = {(m, PREFIX + p) for m, p in PUBLIC_API} | PUBLIC_INFRA
    failures: list[str] = []
    checked = 0
    for method, path in sorted(enumerate_routes(app, client)):
        if (method, path) in allowed:
            continue
        r = client.request(method, fill(path), json={} if method in {"POST", "PUT", "PATCH"} else None)
        checked += 1
        if r.status_code != 401:
            failures.append(f"{method} {path} -> {r.status_code}")
    assert checked > 40
    assert not failures, "unauthenticated access not rejected:\n" + "\n".join(failures)


@pytest.mark.parametrize("headers", [
    {"Authorization": "Bearer not-a-jwt"},
    {"Authorization": "Bearer "},
    {"Authorization": "Basic Zm9vOmJhcg=="},
    {"X-User-Id": "1", "X-Tenant-Id": "x", "X-Roles": "owner"},  # spoofed identity headers are meaningless
    {"Cookie": "aurora_access=garbage"},
])
def test_garbage_credentials_are_401(client: TestClient, headers: dict[str, str]) -> None:
    client.cookies.clear()
    for path in ("/auth/me", "/users", "/security/stop", "/tasks", "/overview/state"):
        assert client.get(PREFIX + path, headers=headers).status_code == 401, path


def test_undocumented_routes_do_not_exist(app: FastAPI, client: TestClient) -> None:
    """Any authenticated-API route absent from the contract table is an unreviewed surface."""
    have = {(m, _norm(p)) for m, p in enumerate_routes(app, client)
            if p.startswith(PREFIX + "/") and (m, p) not in PUBLIC_INFRA}
    declared = {(r.method, _norm(PREFIX + r.path)) for r in ROUTES}
    extra = have - declared
    assert extra == KNOWN_UNDOCUMENTED, f"undocumented route set changed: {sorted(extra ^ KNOWN_UNDOCUMENTED)}"


def _perm_routes() -> list:
    return [r for r in ROUTES if not r.public and r.perm]


def _loaded(app: FastAPI) -> set[str]:
    return {m.name for m in app.state.module_status if m.status == "loaded"}


def _skip_if_module_absent(app: FastAPI, route) -> None:  # noqa: ANN001
    """Contract routes of modules that are not (yet) delivered have nothing to enforce: skipped, never hidden."""
    if route.module not in _loaded(app):
        pytest.skip(f"module {route.module} is not loaded")
    if route.ext:
        live = {(m.upper(), _norm(p)) for p, ops in app.openapi()["paths"].items() for m in ops}
        if (route.method, _norm(PREFIX + route.path)) not in live:
            pytest.skip(f"extension route {route.method} {route.path} not delivered yet")


@pytest.mark.parametrize("route", _perm_routes(), ids=lambda r: f"{r.method} {r.path} [{r.perm}]")
def test_declared_permission_is_enforced(app: FastAPI, client: TestClient, as_user, make_ctx, route) -> None:  # noqa: ANN001
    """No permissions -> 403 permission_denied naming the permission; exactly that permission -> not 401/403."""
    _skip_if_module_absent(app, route)
    path = PREFIX + fill(route.path)
    if route.path.startswith("/system/analytics/"):
        path += "?dataset=tasks"  # dataset=usage additionally needs budgets:read (see test below)
    body = {} if route.method in {"POST", "PUT", "PATCH"} else None
    as_user(make_ctx(permissions=set()))
    r = client.request(route.method, path, json=body)
    assert r.status_code == 403, f"{route.method} {route.path}: {r.status_code} {r.text[:200]}"
    assert r.json()["error"]["code"] in {"permission_denied", "forbidden"}
    as_user(make_ctx(permissions={route.perm}))
    r = client.request(route.method, path, json=body)
    assert r.status_code not in (401, 403), f"{route.method} {route.path}: {r.status_code} {r.text[:200]}"


@pytest.mark.parametrize("path", ["/system/analytics/query", "/system/analytics/export"])
def test_analytics_usage_dataset_needs_budgets_read(client: TestClient, as_user, make_ctx, path: str) -> None:  # noqa: ANN001
    as_user(make_ctx(permissions={"system:read"}))
    r = client.get(PREFIX + path + "?dataset=usage")
    assert r.status_code == 403 and r.json()["error"]["details"]["required"] == ["budgets:read"]
    as_user(make_ctx(permissions={"system:read", "budgets:read"}))
    assert client.get(PREFIX + path + "?dataset=usage").status_code == 200


@pytest.mark.parametrize("route", [r for r in ROUTES if not r.public and not r.perm],
                         ids=lambda r: f"{r.method} {r.path}")
def test_any_user_routes_need_no_permission(app: FastAPI, client: TestClient, as_user, make_ctx, route) -> None:  # noqa: ANN001
    _skip_if_module_absent(app, route)
    as_user(make_ctx(permissions=set()))
    body = {} if route.method in {"POST", "PUT", "PATCH"} else None
    r = client.request(route.method, PREFIX + fill(route.path), json=body)
    assert r.status_code != 403, f"{route.method} {route.path} unexpectedly needs a permission"
