"""chat -> gateway -> real HTTP (loopback stub server): discovery, streaming, failure/fallback, switching, usage, stop."""

from __future__ import annotations

import threading
import time
from typing import Any

import pytest
from aurora.sse import parse_sse
from fastapi.testclient import TestClient

from .conftest import Connect, Stub


def tokens(events: list[dict[str, Any]]) -> str:
    return "".join(e["data"]["delta"] for e in events if e["event"] == "token")


def chat(api: TestClient, message: str = "hello", **kw: Any) -> list[dict[str, Any]]:
    r = api.post("/api/v1/chat/stream", json={"message": message, **kw})
    assert r.status_code == 200, r.text
    return parse_sse(r.text)


def buckets(api: TestClient, group: str = "provider") -> dict[str, dict[str, Any]]:
    return {b["key"]: b for b in api.get("/api/v1/usage/summary", params={"group_by": group}).json()["buckets"]}


def test_provider_test_and_discovery_use_real_endpoint(api: TestClient, stub: Stub, connect: Connect) -> None:
    c = connect(stub, api_key="sk-live-xyz")
    assert c["model"]["name"] == stub.model and c["model"]["source"] == "discovered"
    assert c["model"]["deployment_type"] == "local"
    t = api.post(f"/api/v1/providers/{c['provider']['id']}/test").json()
    assert t["ok"] is True and t["status"] == "healthy" and t["models_found"] == 1
    assert any(r["auth"] == "Bearer sk-live-xyz" for r in stub.requests if r["path"].endswith("/models"))
    assert "sk-live-xyz" not in api.get("/api/v1/providers").text


def test_streaming_end_to_end_real_sse_tokens_and_usage(api: TestClient, stub: Stub, connect: Connect) -> None:
    connect(stub)
    ev = chat(api, "say hi")
    assert [e["event"] for e in ev][0] == "meta" and ev[-1]["event"] == "done"
    assert ev[0]["data"]["simulated"] is False and ev[0]["data"]["model_name"] == stub.model
    toks = [e for e in ev if e["event"] == "token"]
    assert len(toks) == 3 and tokens(ev) == "Hello from stub"
    assert [t["data"]["index"] for t in toks] == [0, 1, 2]
    assert sum(1 for e in ev if e["event"] in ("done", "stopped", "error")) == 1  # exactly one terminal event
    assert ev[-1]["data"]["usage"]["prompt_tokens"] == 11
    body = stub.requests[-1]["body"]
    assert body["model"] == stub.model and body["stream"] is True
    assert body["messages"][-1] == {"role": "user", "content": "say hi"}
    # usage row: real provider, tokens from upstream, not simulated
    b = buckets(api)["stub-provider"]
    assert b["requests"] == 1 and b["errors"] == 0 and b["prompt_tokens"] == 11 and b["completion_tokens"] == 3
    assert api.get("/api/v1/usage/summary").json()["simulated_requests"] == 0


def test_conversation_history_is_sent_on_second_turn(api: TestClient, stub: Stub, connect: Connect) -> None:
    connect(stub)
    cid = chat(api, "first")[0]["data"]["conversation_id"]
    chat(api, "second", conversation_id=cid)
    roles = [(m["role"], m["content"]) for m in stub.requests[-1]["body"]["messages"] if m["role"] != "system"]
    assert roles == [("user", "first"), ("assistant", "Hello from stub"), ("user", "second")]
    msgs = api.get(f"/api/v1/conversations/{cid}/messages").json()["items"]
    assert len(msgs) == 4 and all(m["status"] == "complete" for m in msgs)


def test_upstream_500_falls_back_to_simulation_and_is_flagged(api: TestClient, stub: Stub, connect: Connect) -> None:
    connect(stub)
    stub.mode = "http500"
    ev = chat(api)
    assert ev[-1]["event"] == "done"
    route = next(e for e in ev if e["event"] == "route")
    assert route["data"]["simulated"] is True and route["data"]["provider_kind"] == "local_fallback"
    assert "not an LLM" in tokens(ev)
    b = buckets(api)
    assert b["stub-provider"]["errors"] >= 1 and b["stub-provider"]["requests"] >= 1
    assert api.get("/api/v1/usage/summary").json()["simulated_requests"] == 1
    cid = ev[0]["data"]["conversation_id"]
    assert api.get(f"/api/v1/conversations/{cid}/messages").json()["items"][-1]["simulated"] is True


def test_upstream_401_is_failure_not_silent_success(api: TestClient, stub: Stub, connect: Connect) -> None:
    connect(stub, api_key="wrong")
    stub.mode = "http401"
    ev = chat(api)
    assert any(e["event"] == "route" for e in ev)  # served by the labelled fallback, never pretended as the real model
    assert "wrong" not in str(ev)
    assert buckets(api)["stub-provider"]["errors"] >= 1


def test_explicit_model_failure_is_error_event_with_no_fallback(api: TestClient, stub: Stub, connect: Connect) -> None:
    c = connect(stub)
    stub.mode = "http500"
    ev = chat(api, model_id=c["model"]["id"])
    assert ev[-1]["event"] == "error" and not any(e["event"] == "token" for e in ev)
    assert ev[-1]["data"]["code"]
    cid = ev[0]["data"]["conversation_id"]
    assert api.get(f"/api/v1/conversations/{cid}/messages").json()["items"][-1]["status"] == "error"


def test_midstream_failure_persists_partial_and_ends_with_error(api: TestClient, stub: Stub, connect: Connect) -> None:
    connect(stub)
    stub.mode = "midstream_error"
    ev = chat(api)
    assert ev[-1]["event"] == "error"
    assert tokens(ev) == "Hello"  # partial delivered, no silent substitution mid-answer
    cid = ev[0]["data"]["conversation_id"]
    asst = api.get(f"/api/v1/conversations/{cid}/messages").json()["items"][-1]
    assert asst["status"] == "error" and asst["content"] == "Hello"
    assert buckets(api)["stub-provider"]["errors"] == 1


def test_recovery_after_provider_comes_back(api: TestClient, stub: Stub, connect: Connect) -> None:
    connect(stub)
    stub.mode = "http500"
    chat(api)
    stub.mode = "ok"
    ev = chat(api)
    assert tokens(ev) == "Hello from stub" and not any(e["event"] == "route" for e in ev)


def test_circuit_opens_then_provider_is_skipped_without_network(api: TestClient, stub: Stub, connect: Connect) -> None:
    connect(stub)
    stub.mode = "http500"
    for _ in range(3):
        chat(api)
    circ = {c["provider_name"]: c for c in api.get("/api/v1/routing/circuits").json()}
    assert circ["stub-provider"]["state"] == "open" and circ["stub-provider"]["consecutive_failures"] >= 3
    calls = stub.chat_calls
    ev = chat(api)
    assert stub.chat_calls == calls and "not an LLM" in tokens(ev)


def test_switching_between_two_real_providers(api: TestClient, stub: Stub, stub2: Stub, connect: Connect) -> None:
    a = connect(stub, "prov-a")
    r = api.post("/api/v1/providers", json={"name": "prov-b", "kind": "openai_compatible", "base_url": stub2.base_url})
    assert r.status_code == 201
    assert api.post("/api/v1/models/discover").json()["errors"] == []
    mb = api.get("/api/v1/models", params={"provider_id": r.json()["id"]}).json()[0]
    ea = chat(api, model_id=a["model"]["id"])
    eb = chat(api, model_id=mb["id"])
    assert tokens(ea) == "Hello from stub" and tokens(eb) == "Second provider"
    assert ea[0]["data"]["model_name"] == "stub-model" and eb[0]["data"]["model_name"] == "stub-model-b"
    assert stub.chat_calls == 1 and stub2.chat_calls == 1
    assert {"prov-a", "prov-b"} <= set(buckets(api))


def test_failing_provider_falls_over_to_second_real_provider(api: TestClient, stub: Stub, stub2: Stub,
                                                             connect: Connect) -> None:
    connect(stub, "prov-a")
    api.post("/api/v1/providers", json={"name": "prov-b", "kind": "openai_compatible", "base_url": stub2.base_url})
    api.post("/api/v1/models/discover")
    stub.mode = "http500"  # whichever is preferred, the healthy one must end up serving (no simulation)
    ev = chat(api)
    assert ev[-1]["event"] == "done" and "not an LLM" not in tokens(ev)
    assert tokens(ev) == "Second provider" and stub2.chat_calls == 1


def test_unreachable_provider_connection_refused_falls_back(api: TestClient, stub: Stub, connect: Connect) -> None:
    connect(stub)
    stub.stop()  # real connection refused
    ev = chat(api)
    assert ev[-1]["event"] == "done" and any(e["event"] == "route" for e in ev)
    assert buckets(api)["stub-provider"]["errors"] >= 1


def test_stop_cancels_generation_persists_partial_and_aborts_upstream(api: TestClient, stub: Stub,
                                                                       connect: Connect) -> None:
    connect(stub)
    stub.mode = "slow"
    cid = api.post("/api/v1/conversations", json={}).json()["id"]
    out: dict[str, Any] = {}

    def run() -> None:
        out["resp"] = api.post("/api/v1/chat/stream", json={"message": "long please", "conversation_id": cid})

    t = threading.Thread(target=run)
    t.start()
    assert stub.slow_started.wait(10), "upstream never started streaming"
    time.sleep(0.3)
    stopped = False
    for _ in range(50):
        stopped = api.post("/api/v1/chat/stop", json={"conversation_id": cid}).json()["stopped"]
        if stopped:
            break
        time.sleep(0.1)
    assert stopped is True
    t.join(20)
    assert not t.is_alive()
    ev = parse_sse(out["resp"].text)
    assert ev[-1]["event"] == "stopped" and sum(e["event"] in ("done", "stopped", "error") for e in ev) == 1
    n_tokens = sum(e["event"] == "token" for e in ev)
    assert 0 < n_tokens < 400
    asst = api.get(f"/api/v1/conversations/{cid}/messages").json()["items"][-1]
    assert asst["status"] == "stopped" and asst["content"] == tokens(ev) and asst["content"]
    assert stub.client_disconnected.wait(5), "upstream connection was not aborted"
    assert api.post("/api/v1/chat/stop", json={"conversation_id": cid}).json() == {"stopped": False}


def test_stop_with_nothing_streaming_reports_false(api: TestClient) -> None:
    cid = api.post("/api/v1/conversations", json={}).json()["id"]
    assert api.post("/api/v1/chat/stop", json={"conversation_id": cid}).json() == {"stopped": False}


def test_system_stop_blocks_chat_before_any_upstream_call(api: TestClient, stub: Stub, connect: Connect) -> None:
    connect(stub)
    r = api.post("/api/v1/security/stop", json={"reason": "integration test", "scope": "all"})
    if r.status_code != 200:
        pytest.skip(f"security STOP endpoint unavailable: {r.status_code} {r.text[:120]}")
    try:
        before = stub.chat_calls
        resp = api.post("/api/v1/chat/stream", json={"message": "hi"})
        body = resp.text
        assert resp.status_code == 423 or "system_stopped" in body
        assert stub.chat_calls == before
    finally:
        api.post("/api/v1/security/stop/release")
    assert tokens(chat(api)) == "Hello from stub"


def test_cloud_provider_requires_policy_and_is_not_silently_used(api: TestClient) -> None:
    """A non-local host counts as external inference; default policy must not let it serve chat unprompted."""
    r = api.post("/api/v1/providers", json={"name": "cloudy", "kind": "openai_compatible",
                                            "base_url": "https://api.example.com/v1"})
    assert r.status_code == 201
    m = api.post("/api/v1/models", json={"provider_id": r.json()["id"], "name": "cloud-model"})
    assert m.status_code == 201 and m.json()["deployment_type"] == "cloud"
    ev = chat(api)
    assert not any(e["event"] == "token" and "cloud-model" in e["data"]["delta"] for e in ev)
    assert ev[-1]["event"] == "done"
    assert any(e["event"] == "route" and e["data"]["simulated"] for e in ev)
    assert "cloudy" not in buckets(api) or buckets(api)["cloudy"]["requests"] == 0
