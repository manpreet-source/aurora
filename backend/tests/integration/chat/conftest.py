"""Fixtures: a real local HTTP stub of an OpenAI-compatible server + helpers wiring it through the real stack.

The stack under test is real: chat_stream -> gateway_routing -> gateway_providers (OpenAI-compatible adapter over
real sockets) -> stub server. Only auth is overridden (authed_client).
"""

from __future__ import annotations

import json
import threading
import time
from collections.abc import Callable, Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

import pytest
from aurora.gateway_routing import circuit, invoke
from fastapi.testclient import TestClient


class Stub:
    """Scriptable OpenAI-compatible server. `mode`: ok | http500 | http401 | midstream_error | slow."""

    def __init__(self, model: str = "stub-model", reply: tuple[str, ...] = ("Hello", " from", " stub")) -> None:
        self.model, self.reply, self.mode = model, reply, "ok"
        self.requests: list[dict[str, Any]] = []
        self.chat_calls = 0
        self.slow_delay = 0.05
        self.client_disconnected = threading.Event()
        self.slow_started = threading.Event()
        self._srv: ThreadingHTTPServer | None = None

    @property
    def base_url(self) -> str:
        assert self._srv is not None
        return f"http://127.0.0.1:{self._srv.server_address[1]}/v1"

    def start(self) -> Stub:
        stub = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a: Any) -> None:  # silence
                pass

            def _send(self, code: int, body: dict[str, Any]) -> None:
                raw = json.dumps(body).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def do_GET(self) -> None:  # noqa: N802
                if self.path.endswith("/models"):
                    stub.requests.append({"path": self.path, "auth": self.headers.get("Authorization")})
                    self._send(200, {"object": "list", "data": [{"id": stub.model, "object": "model"}]})
                else:
                    self._send(404, {"error": "nope"})

            def do_POST(self) -> None:  # noqa: N802
                n = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(n) or b"{}")
                stub.requests.append({"path": self.path, "auth": self.headers.get("Authorization"), "body": body})
                stub.chat_calls += 1
                if stub.mode == "http500":
                    return self._send(500, {"error": {"message": "boom"}})
                if stub.mode == "http401":
                    return self._send(401, {"error": {"message": "bad key"}})
                if not body.get("stream"):
                    return self._send(200, {"model": stub.model, "choices": [
                        {"message": {"role": "assistant", "content": "".join(stub.reply)}, "finish_reason": "stop"}],
                        "usage": {"prompt_tokens": 11, "completion_tokens": 7, "total_tokens": 18}})
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.end_headers()
                try:
                    self._stream(body)
                except (BrokenPipeError, ConnectionResetError):
                    stub.client_disconnected.set()

            def _ev(self, obj: dict[str, Any] | str) -> None:
                data = obj if isinstance(obj, str) else json.dumps(obj)
                self.wfile.write(f"data: {data}\n\n".encode())
                self.wfile.flush()

            def _stream(self, body: dict[str, Any]) -> None:
                parts = list(stub.reply)
                if stub.mode == "slow":
                    parts = [f"t{i} " for i in range(400)]
                for i, p in enumerate(parts):
                    if stub.mode == "midstream_error" and i == 1:
                        self.wfile.write(b"data: {not json\n\n")
                        self.wfile.flush()
                        return
                    self._ev({"model": stub.model, "choices": [{"index": 0, "delta": {"content": p}}]})
                    if stub.mode == "slow":
                        stub.slow_started.set()
                        time.sleep(stub.slow_delay)
                self._ev({"model": stub.model, "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}]})
                self._ev({"model": stub.model, "choices": [],
                          "usage": {"prompt_tokens": 11, "completion_tokens": len(parts), "total_tokens": 11 + len(parts)}})
                self._ev("[DONE]")

        self._srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self._srv.daemon_threads = True
        threading.Thread(target=self._srv.serve_forever, daemon=True).start()
        return self

    def stop(self) -> None:
        if self._srv:
            self._srv.shutdown()
            self._srv.server_close()


@pytest.fixture
def stub() -> Iterator[Stub]:
    s = Stub().start()
    yield s
    s.stop()


@pytest.fixture
def stub2() -> Iterator[Stub]:
    s = Stub(model="stub-model-b", reply=("Second", " provider")).start()
    yield s
    s.stop()


@pytest.fixture(autouse=True)
def _fast_retries(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setattr(invoke, "_sleep", lambda s: None)
    circuit.reset_all()
    yield
    circuit.reset_all()


@pytest.fixture
def api(authed_client: TestClient) -> TestClient:
    if authed_client.get("/api/v1/providers").status_code != 200 or \
            authed_client.get("/api/v1/conversations").status_code != 200:
        pytest.skip("real gateway/conversations modules not available")
    return authed_client


Connect = Callable[..., dict[str, Any]]


@pytest.fixture
def connect(api: TestClient) -> Connect:
    """Create an openai_compatible provider for a stub, discover its models; returns {provider, model}."""

    def _connect(s: Stub, name: str = "stub-provider", api_key: str | None = None, **extra: Any) -> dict[str, Any]:
        body: dict[str, Any] = {"name": name, "kind": "openai_compatible", "base_url": s.base_url, **extra}
        if api_key:
            body["api_key"] = api_key
        r = api.post("/api/v1/providers", json=body)
        assert r.status_code == 201, r.text
        prov = r.json()
        d = api.post("/api/v1/models/discover")
        assert d.status_code == 200 and d.json()["errors"] == [], d.text
        models = api.get("/api/v1/models", params={"provider_id": prov["id"]}).json()
        assert [m["name"] for m in models] == [s.model]
        return {"provider": prov, "model": models[0]}

    return _connect
