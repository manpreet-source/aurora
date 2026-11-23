from __future__ import annotations

import json
import logging

import pytest
from aurora.contracts.observability import ReadyOut
from aurora.observability import metrics
from aurora.observability.logging import JsonFormatter, configure_logging, current_context, log_context


@pytest.fixture(autouse=True)
def _reset() -> None:
    metrics.REGISTRY.reset()


def test_module_loaded(app) -> None:
    st = {m.name: m.status for m in app.state.module_status}
    assert st["observability"] == "loaded"


def test_live_public(client) -> None:
    r = client.get("/api/v1/health/live")
    assert r.status_code == 200 and r.json() == {"status": "ok"}
    assert r.headers["x-request-id"]


def test_request_id_honoured_and_generated(client) -> None:
    assert client.get("/api/v1/health/live", headers={"X-Request-ID": "abc123"}).headers["x-request-id"] == "abc123"
    assert len(client.get("/api/v1/health/live").headers["x-request-id"]) >= 16


def test_ready(client) -> None:
    r = client.get("/api/v1/health/ready")
    assert r.status_code == 200
    out = ReadyOut.model_validate(r.json())
    names = {c.name: c.status for c in out.checks}
    assert names["database"] == "ok" and names["data_dir"] == "ok"


def test_ready_down_returns_503(client, app) -> None:
    class Broken:
        def connect(self):
            raise RuntimeError("secret-dsn-leak")
    app.state.engine = Broken()
    r = client.get("/api/v1/health/ready")
    assert r.status_code == 503
    assert r.json()["status"] == "down"
    assert "secret-dsn-leak" not in r.text


def test_ready_degraded_on_module_error(client, app) -> None:
    from aurora.main import LoadedModule
    app.state.module_status = [*app.state.module_status, LoadedModule("x", "error", "boom")]
    r = client.get("/api/v1/health/ready")
    assert r.status_code == 200 and r.json()["status"] == "degraded"


def test_protected_endpoints_require_auth(client) -> None:
    for p in ("/api/v1/health/modules", "/api/v1/metrics"):
        r = client.get(p)
        assert r.status_code == 401
        assert r.json()["error"]["code"] in ("unauthorized", "auth_unavailable")


def test_protected_endpoints_rbac(client, as_user, make_ctx) -> None:
    as_user(make_ctx(["viewer"]))
    for p in ("/api/v1/health/modules", "/api/v1/metrics"):
        r = client.get(p)
        assert r.status_code == 403 and r.json()["error"]["code"] == "permission_denied"


def test_modules_and_metrics_authed(authed_client) -> None:
    r = authed_client.get("/api/v1/health/modules")
    assert r.status_code == 200
    assert any(m["name"] == "observability" and m["status"] == "loaded" for m in r.json())
    authed_client.get("/api/v1/health/live")
    m = authed_client.get("/api/v1/metrics")
    assert m.status_code == 200 and m.headers["content-type"].startswith("text/plain")
    assert 'aurora_http_requests_total{method="GET",route="/health/live",status="200"}' in m.text
    assert "aurora_http_request_duration_seconds_bucket" in m.text


def test_no_label_explosion_on_unknown_paths(client) -> None:
    for i in range(30):
        client.get(f"/nope/{i}")
    assert metrics.REGISTRY.value("aurora_http_requests_total", method="GET", route="unmatched", status=404) == 30


def test_path_param_uses_template(app, client) -> None:
    @app.get("/zz/{item}")
    def zz(item: str) -> dict:
        return {}
    for i in range(3):
        client.get(f"/zz/{i}")
    assert metrics.REGISTRY.value("aurora_http_requests_total", method="GET", route="/zz/{item}", status=200) == 3


def test_unhandled_error_counts_500(app, client) -> None:
    @app.get("/boom")
    def boom() -> None:
        raise RuntimeError("x")
    assert client.get("/boom").status_code == 500
    assert metrics.REGISTRY.value("aurora_http_requests_total", method="GET", route="/boom", status=500) == 1


def test_request_log_has_request_id(client, caplog) -> None:
    with caplog.at_level(logging.INFO, logger="aurora.request"):
        client.get("/api/v1/health/live", headers={"X-Request-ID": "rid-42"})
    rec = next(r for r in caplog.records if r.name == "aurora.request")
    assert rec.request_id == "rid-42" and rec.status == 200 and rec.route == "/health/live"


def test_metrics_primitives_and_cap() -> None:
    metrics.inc("t_total", a="x")
    metrics.inc("t_total", 2, a="x")
    metrics.set_gauge("t_g", 3.5)
    metrics.observe("t_h", 0.02, k="v")
    out = metrics.render()
    assert 't_total{a="x"} 3' in out and "t_g 3.5" in out
    assert 't_h_bucket{k="v",le="0.025"} 1' in out and 't_h_bucket{k="v",le="0.01"} 0' in out
    assert 't_h_count{k="v"} 1' in out
    with pytest.raises(ValueError):
        metrics.REGISTRY.inc("t_total", -1)
    with pytest.raises(ValueError):
        metrics.REGISTRY.set_gauge("t_total", 1)
    for i in range(metrics.MAX_SERIES_PER_METRIC + 50):
        metrics.inc("cap_total", id=i)
    assert len(metrics.REGISTRY._metrics["cap_total"].series) <= metrics.MAX_SERIES_PER_METRIC + 1


def test_label_escaping() -> None:
    metrics.inc("esc_total", v='a"b\\c\nd')
    assert 'v="a\\"b\\\\c\\nd"' in metrics.render()


def test_json_formatter_context_and_redaction() -> None:
    configure_logging("WARNING", json_logs=True)
    lg = logging.getLogger("t.json")
    with log_context(request_id="r1", tenant_id="t1", user_id="u1"):
        rec = lg.makeRecord("t.json", logging.INFO, "f", 1, "hello %s", ("w",), None,
                            extra={"api_key": "sk-secret", "n": 1})
        assert current_context() == {"request_id": "r1", "tenant_id": "t1", "user_id": "u1"}
        rec2 = logging.getLogRecordFactory()("t.json", logging.INFO, "f", 1, "m", (), None)
    assert rec2.request_id == "r1"
    d = json.loads(JsonFormatter().format(rec))
    assert d["message"] == "hello w" and d["api_key"] == "[redacted]" and d["n"] == 1
    assert d["level"] == "INFO" and d["ts"].endswith("Z")
    assert current_context()["request_id"] is None


def test_authenticated_request_log_has_tenant_user_request_id(client, caplog) -> None:
    configure_logging()  # installs the record factory that populates tenant_id/user_id
    body = {"email": "owner@example.com", "password": "correct-horse-battery", "display_name": "Owner",
            "tenant_name": "Test Tenant"}
    assert client.post("/api/v1/auth/register", json=body).status_code == 201
    with caplog.at_level(logging.INFO, logger="aurora.request"):
        r = client.get("/api/v1/auth/me", headers={"X-Request-ID": "rid-auth"})
    assert r.status_code == 200
    rec = next(r for r in caplog.records if r.name == "aurora.request" and r.request_id == "rid-auth")
    assert rec.tenant_id and rec.user_id
