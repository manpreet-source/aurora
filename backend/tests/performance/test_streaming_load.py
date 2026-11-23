"""Streaming under load: concurrent SSE chats on the deterministic local fallback (simulated, not an LLM)."""

from __future__ import annotations

import os
from typing import Any

import pytest
from aurora.sse import parse_sse
from fastapi.testclient import TestClient

from ._metrics import now, record, run_concurrent, scaled, summarize
from .conftest import API, Headers, require_ok


def _chat(client: TestClient, h: Headers, text: str) -> dict[str, Any]:
    t0 = now()
    first: float | None = None
    body = bytearray()
    with client.stream("POST", f"{API}/chat/stream", headers=h, json={"message": text}) as r:
        status = r.status_code
        for chunk in r.iter_bytes():
            if first is None and chunk:
                first = now() - t0
            body.extend(chunk)
    total = now() - t0
    events = parse_sse(body.decode()) if status == 200 else []
    return {"status": status, "ttfb": first, "total": total, "events": events}


def _check(res: dict[str, Any], text: str) -> list[str]:
    ev = res["events"]
    if res["status"] != 200:
        return [f"status {res['status']}"]
    names = [e["event"] for e in ev]
    problems = []
    if names[:1] != ["meta"] or names[-1:] != ["done"]:
        problems.append(f"bad framing {names[:2]}..{names[-1:]}")
    if "error" in names:
        problems.append("error event")
    if not ev or ev[0]["data"].get("simulated") is not True:
        problems.append("simulated flag missing on fallback")
    return problems


LADDER = [int(x) for x in os.environ.get("AURORA_PERF_STREAMS", "1,2,4,8").split(",")]


@pytest.mark.parametrize("n", LADDER)
def test_concurrent_streams(client, register, n):
    per = scaled(3)
    heads = [register(f"st{i}") for i in range(n)]

    def worker(i: int) -> list[dict[str, Any]]:
        return [_chat(client, heads[i], f"load test message {i}-{j} about retrieval") for j in range(per)]

    t0 = now()
    res = run_concurrent(worker, list(range(n)))
    wall = now() - t0
    crashed = [repr(r) for r in res if isinstance(r, BaseException)]
    out = [r for rs in res if not isinstance(rs, BaseException) for r in rs]
    problems = [p for r in out for p in _check(r, "")] + crashed
    ttfb = [r["ttfb"] for r in out if r["ttfb"] is not None]
    tot = [r["total"] for r in out]
    record("concurrent_streams", {
        "concurrent_streams": n, "streams": len(out), "failed": len(problems), "wall_s": round(wall, 2),
        "streams_per_s": round(len(out) / wall, 2),
        "ttfb": summarize(ttfb) if ttfb else None, "total": summarize(tot)})
    assert not problems, problems[:5]
    # Persistence under load: each user has exactly `per` conversations, each with user+assistant complete.
    for h in heads[:: max(1, n // 4)]:
        convs = require_ok(client.get(f"{API}/conversations?limit=200", headers=h)).json()["items"]
        assert len(convs) == per
        msgs = require_ok(client.get(f"{API}/conversations/{convs[0]['id']}/messages", headers=h)).json()["items"]
        assert [m["role"] for m in msgs] == ["user", "assistant"] and msgs[1]["status"] == "complete"


def test_long_conversation_stream_latency_stays_flat(client, owner):
    """Many turns in ONE conversation: does time-to-first-byte grow with history length?"""
    turns = scaled(30)
    first = _chat(client, owner, "turn 0")
    assert first["status"] == 200, f"first chat turn failed: HTTP {first['status']}"
    cid = first["events"][0]["data"]["conversation_id"]
    totals: list[float] = []
    for i in range(1, turns):
        t0 = now()
        with client.stream("POST", f"{API}/chat/stream", headers=owner,
                           json={"conversation_id": cid, "message": f"turn {i} " + "word " * 50}) as r:
            assert r.status_code == 200
            body = b"".join(r.iter_bytes())
        totals.append(now() - t0)
        assert parse_sse(body.decode())[-1]["event"] == "done"
    k = max(1, len(totals) // 3)
    early, late = sum(totals[:k]) / k, sum(totals[-k:]) / k
    record("long_conversation_stream", {
        "turns": turns, "early_mean_ms": round(early * 1000, 2), "late_mean_ms": round(late * 1000, 2),
        "ratio_late_over_early": round(late / early, 2), **summarize(totals)})
    msgs = require_ok(client.get(f"{API}/conversations/{cid}/messages?limit=200", headers=owner)).json()["items"]
    assert len(msgs) == 2 * turns
    assert late < max(early * 5, 0.5)  # no pathological growth
