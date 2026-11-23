"""Concurrent users: each user (own tenant) runs a create-conversation / list / task-list / memory-list mix.

Runs a concurrency ladder so the report shows where (if anywhere) errors begin, then asserts zero errors."""

from __future__ import annotations

import os

import pytest
from fastapi.testclient import TestClient

from ._metrics import now, record, run_concurrent, scaled, summarize
from .conftest import API, Headers, require_ok

LADDER = [int(x) for x in os.environ.get("AURORA_PERF_USERS", "1,2,4,8,16").split(",")]


def _session(client: TestClient, h: Headers, rounds: int) -> tuple[list[float], list[str]]:
    lat: list[float] = []
    errors: list[str] = []
    for i in range(rounds):
        for method, path, body in (
            ("POST", "/conversations", {"title": f"c{i}"}),
            ("GET", "/conversations", None),
            ("GET", "/tasks", None),
            ("GET", "/memory/records", None),
        ):
            t0 = now()
            r = client.request(method, API + path, headers=h, json=body)
            lat.append(now() - t0)
            if r.status_code >= 300:
                errors.append(f"{method} {path} {r.status_code} {r.text[:120]}")
    return lat, errors


@pytest.mark.parametrize("users", LADDER)
def test_concurrent_users_mixed_api(client, register, users):
    rounds = scaled(5)
    heads = [register(f"cu{i}") for i in range(users)]
    t0 = now()
    results = run_concurrent(lambda h: _session(client, h, rounds), heads)
    wall = now() - t0
    crashed = [r for r in results if isinstance(r, BaseException)]
    ok = [r for r in results if not isinstance(r, BaseException)]
    lat = [x for r in ok for x in r[0]]
    errors = [e for r in ok for e in r[1]] + [repr(c) for c in crashed]
    record("concurrent_users_mixed_api", {
        "users": users, "rounds": rounds, "requests": len(lat), "errors": len(errors),
        "error_samples": errors[:3], "wall_s": round(wall, 2),
        "throughput_rps": round(len(lat) / wall, 1) if lat else 0, **(summarize(lat) if lat else {})})
    assert not errors, f"{len(errors)} failed requests at {users} concurrent users, e.g. {errors[:3]}"
    for h in heads:  # isolation under load: each user sees exactly their own conversations
        items = require_ok(client.get(f"{API}/conversations?limit=200", headers=h)).json()["items"]
        assert len(items) == rounds
    assert summarize(lat)["p95_ms"] < 5000  # generous regression guard, not a capacity claim
