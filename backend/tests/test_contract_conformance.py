"""Conformance: for every module that is LOADED, each route in contracts/routes.py must exist in the app.
Modules not implemented yet are skipped (shown as SKIPPED, not hidden)."""

from __future__ import annotations

import re

import pytest
from aurora.contracts.routes import ROUTES
from aurora.modules import MODULES

pytestmark = pytest.mark.contract


def _norm(path: str) -> str:
    return re.sub(r"\{[^}/]+\}", "{}", path)


def _live(app) -> set[tuple[str, str]]:
    """(METHOD, normalised path) from the OpenAPI schema; independent of how Starlette nests routers."""
    out = set()
    for path, ops in app.openapi()["paths"].items():
        for method in ops:
            if method.upper() in {"GET", "POST", "PUT", "PATCH", "DELETE"}:
                out.add((method.upper(), _norm(path)))
    return out


@pytest.mark.parametrize("module", [m.name for m in MODULES])
def test_module_routes_conform(app, module):
    status = {m.name: m.status for m in app.state.module_status}
    assert status[module] == "loaded", f"{module}: {status[module]}"
    prefix = app.state.settings.api_prefix
    have = _live(app)
    routes = [r for r in ROUTES if r.module == module]
    ext = [r for r in routes if r.ext]
    if ext and not any((r.method, _norm(prefix + r.path)) in have for r in ext):
        # extension routes of an already-delivered module (e.g. core_auth MFA) that no one has delivered yet:
        # skip them visibly; once ANY exists, ALL must exist (partial delivery fails).
        routes = [r for r in routes if not r.ext]
        if not routes:
            pytest.skip(f"{module}: extension routes not delivered yet")
    missing = [f"{r.method} {r.path}" for r in routes if (r.method, _norm(prefix + r.path)) not in have]
    assert not missing, f"{module} missing routes: {missing}"


def test_no_undocumented_routes(app):
    """Reverse check: every live API route (under the prefix) must be in contracts/routes.py."""
    prefix = app.state.settings.api_prefix
    loaded = {m.name for m in app.state.module_status if m.status == "loaded"}
    documented = {(r.method, _norm(prefix + r.path)) for r in ROUTES if r.module in loaded}
    extra = sorted(f"{m} {p}" for m, p in _live(app) - documented if p.startswith(prefix))
    assert not extra, f"routes missing from contracts/routes.py: {extra}"
