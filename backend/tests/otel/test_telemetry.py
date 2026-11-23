from __future__ import annotations

import json
from pathlib import Path

import pytest
from aurora.contracts.common import Availability
from aurora.contracts.telemetry import GpuMetricsOut, TelemetryStatusOut
from aurora.telemetry import gpu, hooks, service, tracing
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter


@pytest.fixture(autouse=True)
def _clean():
    tracing.reset()
    yield
    tracing.reset()


def test_module_loaded(app) -> None:
    assert {m.name: m.status for m in app.state.module_status}["telemetry"] == "loaded"


def test_status_noop_when_unset(authed_client) -> None:
    r = authed_client.get("/api/v1/telemetry/status")
    assert r.status_code == 200
    out = TelemetryStatusOut.model_validate(r.json())
    assert out.otel.enabled is False and out.otel.spans_started == 0 and out.otel.exporter == "none"
    assert out.dashboards_validated is False
    assert set(out.span_kinds) == {"http.request", "task.run", "agent.run", "model.call"}


def test_requires_auth_and_permission(client, as_user, make_ctx) -> None:
    for p in ("status", "gpu", "metrics"):
        assert client.get(f"/api/v1/telemetry/{p}").status_code in (401, 403)
    as_user(make_ctx(["viewer"], permissions=set()))
    assert client.get("/api/v1/telemetry/status").status_code == 403


def test_gpu_unavailable_without_binary(monkeypatch) -> None:
    monkeypatch.setattr(gpu.shutil, "which", lambda _n: None)
    out = gpu.collect()
    assert out.availability == Availability.unavailable and out.devices == []


def test_gpu_parse_stub_output(tmp_path: Path) -> None:
    fake = tmp_path / "nvidia-smi"
    fake.write_text("#!/bin/sh\necho '0, Fake GPU, 8192, 1024, 37'\n")
    fake.chmod(0o755)
    out = gpu.collect(str(fake))
    assert out.availability == Availability.available
    d = out.devices[0]
    assert (d.name, d.memory_total_mb, d.memory_used_mb, d.utilization_percent) == ("Fake GPU", 8192, 1024, 37.0)
    text = service.extension_text(out)
    assert 'aurora_gpu_utilization_percent{index="0",name="Fake GPU"} 37.0' in text


def test_gpu_route_and_metrics_text(authed_client) -> None:
    g = GpuMetricsOut.model_validate(authed_client.get("/api/v1/telemetry/gpu").json())
    assert g.availability in (Availability.available, Availability.unavailable)
    r = authed_client.get("/api/v1/telemetry/metrics")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/plain")
    assert "aurora_gpu_available" in r.text


def test_span_noop_when_disabled() -> None:
    with tracing.span("task.run") as sp:
        assert sp is None
    assert tracing.status()["spans_started"] == 0


def test_spans_recorded_with_in_memory_exporter() -> None:
    exp = InMemorySpanExporter()
    tracing.configure(enabled=True, span_exporter=exp)
    with tracing.span("model.call", task_type="chat"):
        pass
    with pytest.raises(ValueError), tracing.span("agent.run", agent_key="x"):
        raise ValueError("boom")
    names = [s.name for s in exp.get_finished_spans()]
    assert names == ["model.call", "agent.run"]
    assert exp.get_finished_spans()[1].status.status_code.name == "ERROR"
    assert tracing.status()["spans_started"] == 2 and tracing.status()["enabled"] is True


def test_http_span_via_middleware(client) -> None:
    exp = InMemorySpanExporter()
    tracing.configure(enabled=True, span_exporter=exp)
    assert client.get("/api/v1/health/live").status_code == 200
    spans = [s for s in exp.get_finished_spans() if s.attributes.get("aurora.span_kind") == "http.request"]
    assert spans and spans[0].attributes["http.status_code"] == 200


def test_wrap_is_idempotent_and_passthrough() -> None:
    class C:
        def f(self, x: int) -> int:
            return x + 1

    assert hooks._wrap(C, "f", "task.run") is True
    assert hooks._wrap(C, "f", "task.run") is False
    exp = InMemorySpanExporter()
    tracing.configure(enabled=True, span_exporter=exp)
    assert C().f(1) == 2 and len(exp.get_finished_spans()) == 1


def test_infra_files_marked_unvalidated() -> None:
    d = Path(__file__).resolve().parents[3] / "infrastructure" / "monitoring"
    assert "UNVALIDATED" in json.loads((d / "grafana-aurora.json").read_text())["_note"]
    assert "UNVALIDATED" in (d / "otel-collector-config.yaml").read_text()
