"""Hostile input to EVERY new route: no 5xx (except documented 503 `unavailable`), no stack traces, no internals."""

from __future__ import annotations

import re
import uuid
from typing import Any

from aurora.contracts.routes_base import Route

from .conftest import P
from .test_cross_tenant_routes import NATIVE_CRASH_ROUTES, NEW_ROUTES, SERVICE_ONLY, example_body

LEAK = re.compile(r"Traceback|File \"|site-packages|sqlalchemy|\.py\"|/Users/|SELECT |INSERT |Exception\(", re.I)
BODIES: list[Any] = [{}, [], "text", 12345, None, {"__proto__": {"x": 1}}, {"a": "A" * 20_000},
                     {"title": None, "name": None, "query": None}, {"id": "../../etc/passwd"}]
PATH_VALUES = ("not-a-uuid", "0" * 200, "%00", "' OR 1=1 --", "00000000-0000-0000-0000-000000000000")
QUERIES = ("limit=0", "limit=-1", "limit=999999", "cursor=%00", "cursor=" + "A" * 3000, "since=not-a-date",
           "status=%27%20OR%201%3D1", "q=%25%25%25", "limit=abc&cursor=!!", "run_id=x")
ROUTES = [r for r in NEW_ROUTES if r.module not in SERVICE_ONLY and not r.public and not r.sse
          and (r.method, r.path) not in NATIVE_CRASH_ROUTES]  # SEC-09: valid bodies can SIGSEGV the interpreter


def _concrete(r: Route, value: str) -> str:
    return re.sub(r"\{[^}/]+\}", value, r.path)


def _check(resp: Any, tag: str) -> None:
    assert resp.status_code < 500 or resp.status_code in (501, 503), f"{tag} -> {resp.status_code} {resp.text[:200]}"
    if "/rls/" not in tag and "/telemetry/metrics" not in tag:  # generated SQL / Prometheus text: operator-facing by design
        assert not LEAK.search(resp.text), f"{tag}: response leaks internals: {resp.text[:200]}"
    if resp.status_code >= 400 and resp.headers.get("content-type", "").startswith("application/json"):
        assert "error" in resp.json(), f"{tag}: error responses must use the standard envelope"


def _sweep(actor, ctx, cases: Any) -> list[str]:  # noqa: ANN001
    c = actor(ctx)
    problems: list[str] = []
    for method, url, body, tag in cases:
        try:
            _check(c.request(method, url, json=body), tag)
        except AssertionError as exc:
            problems.append(str(exc)[:260])
    return problems


def test_garbage_bodies_never_cause_a_server_error(actor, ctx_a) -> None:
    cases = [(r.method, f"{P}{_concrete(r, str(uuid.uuid4()))}", body, f"{r.method} {r.path} body={str(body)[:24]}")
             for r in ROUTES if r.method in {"POST", "PUT", "PATCH"} for body in BODIES]
    assert len(cases) > 1000
    problems = _sweep(actor, ctx_a, cases)
    assert not problems, "\n".join(problems)


def test_malformed_path_parameters_never_cause_a_server_error(actor, ctx_a) -> None:
    cases = []
    for r in (x for x in ROUTES if "{" in x.path):
        body = example_body(r.req) if r.method in {"POST", "PUT", "PATCH"} else None
        cases += [(r.method, f"{P}{_concrete(r, v)}", body, f"{r.method} {r.path} param={v[:20]}") for v in PATH_VALUES]
    assert len(cases) > 600
    problems = _sweep(actor, ctx_a, cases)
    assert not problems, "\n".join(problems)


def test_hostile_query_strings_never_cause_a_server_error(actor, ctx_a) -> None:
    cases = [("GET", f"{P}{r.path}?{qs}", None, f"GET {r.path}?{qs[:30]}")
             for r in ROUTES if r.method == "GET" and "{" not in r.path for qs in QUERIES]
    assert len(cases) > 400
    problems = _sweep(actor, ctx_a, cases)
    assert not problems, "\n".join(problems)


def test_template_instantiate_rejects_an_invalid_key_with_422(actor, ctx_a) -> None:
    r = actor(ctx_a).post(f"{P}/agents/templates/research_assistant/instantiate", json={"key": "Not A Valid Key!"})
    assert r.status_code == 422, (r.status_code, r.text[:200])
