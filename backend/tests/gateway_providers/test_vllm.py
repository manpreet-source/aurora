"""vLLM provider tests against a REAL local stub HTTP server (http.server in a thread). No real vLLM is contacted."""
from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from aurora.contracts.gateway import ProviderStatus
from aurora.gateway_providers.adapters import ISOLATION_WARNING, VllmAdapter
from aurora.gateway_providers.adapters.http import ProviderError
from aurora.gateway_providers.service import build_adapter


class Stub(BaseHTTPRequestHandler):
    health_code = 200
    models_code = 200
    seen: list[tuple[str, str | None]] = []

    def do_GET(self) -> None:  # noqa: N802
        Stub.seen.append((self.path, self.headers.get("Authorization")))
        if self.path == "/health":
            self.send_response(Stub.health_code)
            self.send_header("Content-Length", "0")
            self.end_headers()
        elif self.path == "/v1/models":
            if Stub.models_code != 200:
                self.send_response(Stub.models_code)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            b = json.dumps({"data": [{"id": "meta/llama", "max_model_len": 8192}]}).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)
        elif self.path == "/redir/models":
            self.send_response(302)
            self.send_header("Location", "http://169.254.169.254/")
            self.send_header("Content-Length", "0")
            self.end_headers()
        else:
            self.send_response(404)
            self.send_header("Content-Length", "0")
            self.end_headers()

    def log_message(self, *a: object) -> None:
        pass


@pytest.fixture
def server():  # noqa: ANN201
    Stub.health_code, Stub.models_code, Stub.seen = 200, 200, []
    srv = HTTPServer(("127.0.0.1", 0), Stub)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_port}"
    srv.shutdown()
    srv.server_close()


def test_healthy_probes_health_then_models_and_warns(server: str) -> None:
    a = VllmAdapter(f"{server}/v1", "k123")
    status, detail = a.health()
    assert status == ProviderStatus.healthy and "/health ok" in detail and "1 model(s)" in detail
    assert ISOLATION_WARNING in detail
    assert [p for p, _ in Stub.seen] == ["/health", "/v1/models"]
    assert dict(Stub.seen)["/v1/models"] == "Bearer k123"
    m = a.list_models()[0]
    assert m.name == "meta/llama" and m.context_window == 8192


def test_health_endpoint_failure_is_down(server: str) -> None:
    Stub.health_code = 503
    status, detail = VllmAdapter(f"{server}/v1").health()
    assert status == ProviderStatus.down and "503" in detail and "isolation" in detail.lower()


def test_health_404_degrades_not_healthy(server: str) -> None:
    Stub.health_code = 404
    assert VllmAdapter(f"{server}/v1").health()[0] == ProviderStatus.degraded


def test_unreachable_is_down() -> None:
    status, detail = VllmAdapter("http://127.0.0.1:1/v1").health()
    assert status == ProviderStatus.down and ISOLATION_WARNING in detail


def test_models_auth_rejected_after_health_ok(server: str) -> None:
    Stub.models_code = 401
    status, detail = VllmAdapter(f"{server}/v1", "bad").health()
    assert status == ProviderStatus.down and "bad" not in detail.replace("vLLM", "")


def test_redirects_not_followed(server: str) -> None:
    a = VllmAdapter(f"{server}/redir")
    with pytest.raises(ProviderError):
        a.list_models()
    assert all(p != "/" for p, _ in Stub.seen)


def test_build_adapter_picks_vllm_by_flavor() -> None:
    from aurora.gateway_providers.models import ProviderRow
    row = ProviderRow(name="v", kind="openai_compatible", base_url="http://127.0.0.1:8000/v1", config={"flavor": "vllm"})
    assert isinstance(build_adapter(row), VllmAdapter)
    row.config = {"flavor": "ollama"}
    assert not isinstance(build_adapter(row), VllmAdapter)


def test_api_flow_warns_in_status(authed_client, server: str) -> None:  # noqa: ANN001
    r = authed_client.post("/api/v1/providers", json={"name": "vllm1", "kind": "openai_compatible",
                                                      "base_url": f"{server}/v1", "config": {"flavor": "vllm"}})
    assert r.status_code == 201 and "isolation" in r.json()["status_detail"].lower()
    t = authed_client.post(f"/api/v1/providers/{r.json()['id']}/test").json()
    assert t["ok"] and t["status"] == "healthy" and t["models_found"] == 1 and "isolation" in t["detail"].lower()
