from __future__ import annotations

import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from aurora.compute import service
from aurora.compute.executors import (
    CloudGpuExecutor,
    ComputeExecutor,
    ExecutorError,
    ExecutorUnavailable,
    JobLimits,
    JobSpec,
    JobState,
    LocalExecutor,
    select_executor,
)
from aurora.contracts.compute import PlacementDecision, PlacementTarget

PY = sys.executable


def spec(code: str, runtime: float = 10, **kw) -> JobSpec:
    return JobSpec([PY, "-I", "-c", code], JobLimits(runtime, **kw.pop("lim", {})), **kw)


def decision(t: PlacementTarget) -> PlacementDecision:
    return PlacementDecision(target=t, reason="r", requires_approval=False, constraints={}, cloud_available=False)


def test_local_runs_and_meters() -> None:
    ex = LocalExecutor(cost_per_second_usd=0.5)
    assert isinstance(ex, ComputeExecutor)
    jid = ex.submit(spec("print('hi'); sum(range(3_000_000))"))
    st = ex.wait(jid, 20)
    assert st.state == JobState.succeeded and st.exit_code == 0 and st.stdout.strip() == "hi"
    assert st.meter.wall_seconds > 0 and st.meter.cpu_seconds is not None and st.meter.spend_usd > 0
    assert ex.meter(jid).wall_seconds == st.meter.wall_seconds


def test_local_nonzero_exit_is_failed() -> None:
    ex = LocalExecutor()
    st = ex.wait(ex.submit(spec("import sys; sys.stderr.write('boom'); sys.exit(3)")), 20)
    assert st.state == JobState.failed and st.exit_code == 3 and "boom" in st.stderr


def test_max_runtime_auto_stops() -> None:
    ex = LocalExecutor()
    st = ex.wait(ex.submit(spec("import time; time.sleep(30)", runtime=0.3)), 20)
    assert st.state == JobState.stopped_limit and "max runtime" in st.reason
    assert st.meter.wall_seconds < 5


def test_max_spend_auto_stops() -> None:
    ex = LocalExecutor(cost_per_second_usd=10.0)
    st = ex.wait(ex.submit(spec("import time; time.sleep(30)", runtime=60, lim={"max_spend_usd": 1.0})), 20)
    assert st.state == JobState.stopped_limit and "max spend" in st.reason and st.meter.wall_seconds < 5


def test_runtime_ceiling_clamps_request() -> None:
    ex = LocalExecutor(max_runtime_ceiling=0.3)
    st = ex.wait(ex.submit(spec("import time; time.sleep(30)", runtime=3600)), 20)
    assert st.state == JobState.stopped_limit


def test_cancel_kills_process() -> None:
    ex = LocalExecutor()
    jid = ex.submit(spec("import time; time.sleep(30)"))
    assert ex.status(jid).state == JobState.running
    st = ex.cancel(jid)
    assert st.state == JobState.cancelled


def test_output_cap_and_env_isolation(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AURORA_SECRET_KEY", "leakme")
    ex = LocalExecutor()
    st = ex.wait(ex.submit(spec("import os; print(os.environ.get('AURORA_SECRET_KEY'))")), 20)
    assert st.stdout.strip() == "None"
    st = ex.wait(ex.submit(spec("print('x'*5000)", lim={"max_output_bytes": 100})), 20)
    assert st.state != JobState.succeeded or len(st.stdout) <= 100


def test_bad_start_and_validation() -> None:
    ex = LocalExecutor()
    st = ex.wait(ex.submit(JobSpec(["/nonexistent/binary"], JobLimits(5))), 20)
    assert st.state == JobState.failed
    with pytest.raises(ValueError):
        ex.submit(JobSpec([], JobLimits(5)))
    with pytest.raises(ValueError):
        JobLimits(0)
    with pytest.raises(KeyError):
        ex.status("nope")


# ---- cloud: unavailable unless configured ----
def test_cloud_unconfigured_reports_exactly_what_is_missing() -> None:
    c = CloudGpuExecutor.from_env({})
    av = c.availability()
    assert not av.available and len(av.missing) == 3
    with pytest.raises(ExecutorUnavailable) as e:
        c.submit(spec("pass"))
    assert "AURORA_CLOUD_GPU_ENDPOINT" in str(e.value) and "AURORA_CLOUD_GPU_API_KEY" in str(e.value)
    partial = CloudGpuExecutor.from_env({"AURORA_CLOUD_GPU_ENDPOINT": "http://x", "AURORA_CLOUD_GPU_PRICE_PER_HOUR_USD": "abc"})
    assert partial.availability().missing[0].startswith("AURORA_CLOUD_GPU_API_KEY")
    assert len(partial.availability().missing) == 2


def test_cloud_available_derives_from_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for k in ("AURORA_CLOUD_GPU_ENDPOINT", "AURORA_CLOUD_GPU_API_KEY", "AURORA_CLOUD_GPU_PRICE_PER_HOUR_USD"):
        monkeypatch.delenv(k, raising=False)
    assert service.cloud_executor_available() is False
    monkeypatch.setenv("AURORA_CLOUD_GPU_ENDPOINT", "http://127.0.0.1:1")
    monkeypatch.setenv("AURORA_CLOUD_GPU_API_KEY", "k")
    monkeypatch.setenv("AURORA_CLOUD_GPU_PRICE_PER_HOUR_USD", "2.5")
    assert service.cloud_executor_available() is True


def test_selection_follows_placement() -> None:
    assert isinstance(select_executor(decision(PlacementTarget.local)), LocalExecutor)
    with pytest.raises(ExecutorUnavailable):
        select_executor(decision(PlacementTarget.cloud), cloud=CloudGpuExecutor.from_env({}))
    with pytest.raises(ExecutorError):
        select_executor(decision(PlacementTarget.deny))
    with pytest.raises(ExecutorError):
        select_executor(decision(PlacementTarget.queue))
    ok = CloudGpuExecutor("http://h", "k", 1.0)
    assert select_executor(decision(PlacementTarget.cloud), cloud=ok) is ok


class _Stub(BaseHTTPRequestHandler):
    seen: list[tuple[str, str, str | None, dict | None]] = []

    def _send(self, code: int, obj: dict) -> None:
        b = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_POST(self) -> None:  # noqa: N802
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        _Stub.seen.append(("POST", self.path, self.headers.get("Authorization"), body))
        self._send(201, {"id": "j1"})

    def do_GET(self) -> None:  # noqa: N802
        _Stub.seen.append(("GET", self.path, None, None))
        self._send(200, {"state": "succeeded", "exit_code": 0, "wall_seconds": 1800, "stdout": "ok"})

    def do_DELETE(self) -> None:  # noqa: N802
        _Stub.seen.append(("DELETE", self.path, None, None))
        self._send(200, {})

    def log_message(self, *a: object) -> None:
        pass


def test_cloud_configured_against_local_stub_clamps_runtime_to_spend() -> None:
    srv = HTTPServer(("127.0.0.1", 0), _Stub)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        c = CloudGpuExecutor(f"http://127.0.0.1:{srv.server_port}", "sekret", 2.0)  # $2/h
        jid = c.submit(JobSpec(["train"], JobLimits(7200, max_spend_usd=1.0)))
        assert jid == "j1"
        _, _, auth, body = _Stub.seen[0]
        assert auth == "Bearer sekret" and body["max_runtime_seconds"] == pytest.approx(1800)
        st = c.status(jid)
        assert st.state == JobState.succeeded and st.meter.spend_usd == pytest.approx(1.0)
        assert c.cancel(jid).state == JobState.succeeded and _Stub.seen[-2][0] == "DELETE"
        with pytest.raises(ValueError):
            c.submit(JobSpec(["x"], JobLimits(10)))  # no spend cap
    finally:
        srv.shutdown()
        srv.server_close()


def test_local_stdin_does_not_block_runtime_limit() -> None:
    ex = LocalExecutor()
    jid = ex.submit(JobSpec(["/bin/sleep", "30"], JobLimits(max_runtime_seconds=1), stdin=b"x" * 1_000_000))
    st = ex.wait(jid, timeout=6)
    assert st.state.value == "stopped_limit"


def test_local_shutdown_kills_live_jobs_and_refuses_new() -> None:
    ex = LocalExecutor()
    jid = ex.submit(JobSpec(["/bin/sleep", "30"], JobLimits(max_runtime_seconds=60)))
    ex.shutdown()
    assert ex.status(jid).state.value == "cancelled"
    with pytest.raises(ExecutorError):
        ex.submit(JobSpec(["/bin/true"], JobLimits(max_runtime_seconds=5)))


def test_local_concurrency_cap() -> None:
    ex = LocalExecutor(max_concurrent=1)
    jid = ex.submit(JobSpec(["/bin/sleep", "30"], JobLimits(max_runtime_seconds=60)))
    try:
        with pytest.raises(ExecutorError):
            ex.submit(JobSpec(["/bin/true"], JobLimits(max_runtime_seconds=5)))
    finally:
        ex.cancel(jid)


def test_cloud_failures_map_to_executor_error() -> None:
    import httpx

    def boom(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectTimeout("t")

    def bad(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"<html>")

    def lst(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=[1])

    for h in (boom, bad, lst):
        c = CloudGpuExecutor("http://x", "k", 1.0, transport=httpx.MockTransport(h))
        with pytest.raises(ExecutorError):
            c.status("j")
        with pytest.raises(ExecutorError):
            c.submit(JobSpec(["x"], JobLimits(max_runtime_seconds=5, max_spend_usd=1)))
