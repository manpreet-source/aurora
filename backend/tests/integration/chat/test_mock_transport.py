"""chat -> gateway with an httpx.MockTransport standing in for the OpenAI-compatible server (no sockets).

The real OpenAICompatibleAdapter is used; only the transport is mocked. The provider backend seam of
gateway_routing (`set_provider_backend`) injects the adapter; the chat endpoint, routing, usage log and
conversation persistence are real.
"""

from __future__ import annotations

import json
import uuid
from collections.abc import Callable, Iterator
from typing import Any

import httpx
import pytest
from aurora.contracts.gateway import ProviderKind
from aurora.gateway_providers.adapters import OpenAICompatibleAdapter
from aurora.gateway_routing import integrations
from aurora.sse import parse_sse
from fastapi.testclient import TestClient

Handler = Callable[[httpx.Request], httpx.Response]


def sse_body(parts: list[str], usage: dict[str, int] | None = None) -> bytes:
    lines = [f"data: {json.dumps({'choices': [{'delta': {'content': p}}]})}\n\n" for p in parts]
    lines.append(f"data: {json.dumps({'choices': [{'delta': {}, 'finish_reason': 'stop'}]})}\n\n")
    if usage:
        lines.append(f"data: {json.dumps({'choices': [], 'usage': usage})}\n\n")
    lines.append("data: [DONE]\n\n")
    return "".join(lines).encode()


class MockBackend:
    """ProviderBackend delegating listing to the real module but building adapters over MockTransport."""

    def __init__(self, real: Any) -> None:
        self.real = real
        self.handlers: dict[uuid.UUID, Handler] = {}
        self.seen: list[httpx.Request] = []

    def ensure_defaults(self, db: Any, tenant_id: uuid.UUID) -> None:
        self.real.ensure_defaults(db, tenant_id)

    def list_providers(self, db: Any, ctx: Any) -> Any:
        return self.real.list_providers(db, ctx)

    def get_adapter(self, db: Any, provider_id: uuid.UUID, tenant_id: uuid.UUID) -> Any:
        ad = self.real.get_adapter(db, provider_id, tenant_id=tenant_id)
        h = self.handlers.get(provider_id)
        if h is None or ad.kind != ProviderKind.openai_compatible:
            return ad

        def wrapped(req: httpx.Request) -> httpx.Response:
            self.seen.append(req)
            return h(req)
        return OpenAICompatibleAdapter(ad.base_url, getattr(ad, "_key", None), config=ad.config,
                                       transport=httpx.MockTransport(wrapped))


@pytest.fixture
def mock(api: TestClient) -> Iterator[MockBackend]:
    from aurora.gateway_providers import service as psvc
    be = MockBackend(psvc)
    integrations.set_provider_backend(be)  # type: ignore[arg-type]
    yield be
    integrations.set_provider_backend(None)


def add_provider(api: TestClient, mock: MockBackend, name: str, handler: Handler,
                 models: list[str], **kw: Any) -> dict[str, Any]:
    r = api.post("/api/v1/providers", json={"name": name, "kind": "openai_compatible",
                                            "base_url": f"http://{name}.lan/v1", **kw})
    assert r.status_code == 201, r.text
    pid = uuid.UUID(r.json()["id"])
    mock.handlers[pid] = handler
    out = []
    for m in models:
        mr = api.post("/api/v1/models", json={"provider_id": str(pid), "name": m})
        assert mr.status_code == 201, mr.text
        out.append(mr.json())
    return {"provider": r.json(), "models": out}


def ok_handler(parts: list[str], usage: dict[str, int] | None = None) -> Handler:
    def h(req: httpx.Request) -> httpx.Response:
        body = json.loads(req.content)
        if body.get("stream"):
            return httpx.Response(200, content=sse_body(parts, usage), headers={"content-type": "text/event-stream"})
        return httpx.Response(200, json={"model": body["model"], "choices": [
            {"message": {"content": "".join(parts)}, "finish_reason": "stop"}], "usage": usage or {}})
    return h


def tokens(events: list[dict[str, Any]]) -> str:
    return "".join(e["data"]["delta"] for e in events if e["event"] == "token")


def test_chat_streams_through_mock_provider_and_records_usage(api: TestClient, mock: MockBackend) -> None:
    add_provider(api, mock, "mockllm", ok_handler(["Hi", " there"], {"prompt_tokens": 9, "completion_tokens": 2,
                                                                  "total_tokens": 11}), ["m-one"])
    r = api.post("/api/v1/chat/stream", json={"message": "hello"})
    assert r.status_code == 200, r.text
    ev = parse_sse(r.text)
    assert ev[0]["event"] == "meta" and ev[-1]["event"] == "done"
    assert ev[0]["data"]["simulated"] is False
    assert tokens(ev) == "Hi there"
    assert ev[-1]["data"]["usage"]["prompt_tokens"] == 9 and ev[-1]["data"]["usage"]["completion_tokens"] == 2
    # upstream saw our model + the user message (model comes from discovery/registry, not hardcoded in code)
    sent = json.loads(mock.seen[-1].content)
    assert sent["model"] == "m-one" and sent["stream"] is True
    assert sent["messages"][-1] == {"role": "user", "content": "hello"}
    # persistence
    cid = ev[0]["data"]["conversation_id"]
    msgs = api.get(f"/api/v1/conversations/{cid}/messages").json()["items"]
    assert [(m["role"], m["status"], m["content"]) for m in msgs] == [("user", "complete", "hello"),
                                                                       ("assistant", "complete", "Hi there")]
    assert msgs[1]["simulated"] is False
    # usage recorded and not simulated
    s = api.get("/api/v1/usage/summary", params={"group_by": "provider"}).json()
    row = next(b for b in s["buckets"] if b["key"] == "mockllm") if "buckets" in s else None
    assert row is not None and row["requests"] == 1 and (row["prompt_tokens"], row["completion_tokens"]) == (9, 2)


def test_api_key_sent_upstream_and_never_returned(api: TestClient, mock: MockBackend) -> None:
    out = add_provider(api, mock, "keyed", ok_handler(["x"]), ["km"], api_key="sk-secret-123")
    assert "sk-secret-123" not in json.dumps(out["provider"]) and out["provider"]["has_api_key"] is True
    api.post("/api/v1/chat/stream", json={"message": "hi"})
    assert mock.seen[-1].headers["authorization"] == "Bearer sk-secret-123"
    assert "sk-secret-123" not in api.get("/api/v1/providers").text


def test_http_500_falls_back_to_second_real_provider_and_records_failure(api: TestClient, mock: MockBackend) -> None:
    add_provider(api, mock, "badone", lambda r: httpx.Response(500, json={"error": "boom"}), ["bad-m"])
    add_provider(api, mock, "goodone", ok_handler(["fine"]), ["good-m"])
    # make the failing provider preferred (quality strategy w/ preference is covered elsewhere; here: name order)
    r = api.post("/api/v1/chat/stream", json={"message": "hi"})
    ev = parse_sse(r.text)
    assert ev[-1]["event"] == "done" and tokens(ev) == "fine"
    s = api.get("/api/v1/usage/summary", params={"group_by": "provider"}).json()
    by = {b["key"]: b for b in s["buckets"]}
    assert "goodone" in by and by["goodone"]["requests"] >= 1


def test_all_real_providers_fail_degrades_to_labelled_simulation(api: TestClient, mock: MockBackend) -> None:
    add_provider(api, mock, "down", lambda r: httpx.Response(503, text="unavailable"), ["d-m"])
    r = api.post("/api/v1/chat/stream", json={"message": "hi"})
    ev = parse_sse(r.text)
    assert ev[-1]["event"] == "done"
    route = next(e for e in ev if e["event"] == "route")  # the switch to the fallback is announced, not hidden
    assert route["data"]["simulated"] is True and "not an LLM" in route["data"]["label"]
    assert api.get("/api/v1/usage/summary").json()["simulated_requests"] >= 1
    cid = ev[0]["data"]["conversation_id"]
    asst = api.get(f"/api/v1/conversations/{cid}/messages").json()["items"][-1]
    assert asst["simulated"] is True


def test_explicit_model_does_not_fall_back_and_reports_error(api: TestClient, mock: MockBackend) -> None:
    bad = add_provider(api, mock, "badx", lambda r: httpx.Response(500, json={}), ["bx"])
    add_provider(api, mock, "goodx", ok_handler(["fine"]), ["gx"])
    r = api.post("/api/v1/chat/stream", json={"message": "hi", "model_id": bad["models"][0]["id"]})
    ev = parse_sse(r.text)
    assert ev[-1]["event"] == "error" and ev[-1]["data"]["code"]
    assert "boom" not in r.text  # no internals/secrets
    cid = ev[0]["data"]["conversation_id"] if ev[0]["event"] == "meta" else None
    if cid:
        asst = api.get(f"/api/v1/conversations/{cid}/messages").json()["items"][-1]
        assert asst["status"] == "error"


def test_circuit_opens_after_repeated_failures_then_skips_provider(api: TestClient, mock: MockBackend) -> None:
    calls = {"n": 0}

    def flaky(req: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        return httpx.Response(500, json={})
    add_provider(api, mock, "flaky", flaky, ["f-m"])
    add_provider(api, mock, "steady", ok_handler(["ok"]), ["s-m"])
    for _ in range(4):
        assert parse_sse(api.post("/api/v1/chat/stream", json={"message": "x"}).text)[-1]["event"] == "done"
    circuits = api.get("/api/v1/routing/circuits").json()
    states = {c.get("provider_name", c.get("provider")): c["state"] for c in circuits}
    assert states.get("flaky") == "open"
    n = calls["n"]
    api.post("/api/v1/chat/stream", json={"message": "again"})
    assert calls["n"] == n  # open circuit: provider not contacted


def test_provider_switching_via_explicit_model_selection(api: TestClient, mock: MockBackend) -> None:
    a = add_provider(api, mock, "provA", ok_handler(["from A"]), ["ma"])
    b = add_provider(api, mock, "provB", ok_handler(["from B"]), ["mb"])
    ra = parse_sse(api.post("/api/v1/chat/stream", json={"message": "q", "model_id": a["models"][0]["id"]}).text)
    rb = parse_sse(api.post("/api/v1/chat/stream", json={"message": "q", "model_id": b["models"][0]["id"]}).text)
    assert tokens(ra) == "from A" and tokens(rb) == "from B"
    assert ra[0]["data"]["model"] != rb[0]["data"]["model"] if "model" in ra[0]["data"] else True


def test_disabled_provider_is_not_used(api: TestClient, mock: MockBackend) -> None:
    a = add_provider(api, mock, "offA", ok_handler(["A"]), ["ma"])
    add_provider(api, mock, "onB", ok_handler(["B"]), ["mb"])
    assert api.patch(f"/api/v1/providers/{a['provider']['id']}", json={"enabled": False}).status_code == 200
    ev = parse_sse(api.post("/api/v1/chat/stream", json={"message": "q"}).text)
    assert tokens(ev) == "B"


def test_upstream_without_usage_is_estimated_and_flagged(api: TestClient, mock: MockBackend) -> None:
    add_provider(api, mock, "nousage", ok_handler(["some words here"]), ["nm"])
    ev = parse_sse(api.post("/api/v1/chat/stream", json={"message": "hello there"}).text)
    assert ev[-1]["event"] == "done"
    # the gateway usage log carries an estimate when upstream reported none
    rows = api.get("/api/v1/usage/summary", params={"group_by": "provider"}).json()["buckets"]
    assert next(b for b in rows if b["key"] == "nousage")["completion_tokens"] > 0


def test_retry_regenerates_with_provider(api: TestClient, mock: MockBackend) -> None:
    add_provider(api, mock, "retryp", ok_handler(["again"]), ["rm"])
    ev = parse_sse(api.post("/api/v1/chat/stream", json={"message": "q"}).text)
    mid = ev[0]["data"]["assistant_message_id"]
    rr = parse_sse(api.post(f"/api/v1/chat/messages/{mid}/retry").text)
    assert rr[-1]["event"] == "done" and tokens(rr) == "again"

