"""eval_bench fixtures: file-backed SQLite (task worker threads), eval.run kind adoption, fake sandbox (local stub)."""

from __future__ import annotations

import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from aurora import registry
from aurora.config import Settings
from aurora.contracts.sandbox import (
    GuaranteeReport,
    IsolationLevel,
    RunTestSummary,
    SandboxBackendName,
    SandboxRequest,
    SandboxResult,
    SandboxRunStatus,
)
from aurora.eval_bench import suites
from aurora.eval_bench.task_kinds import KINDS
from aurora.tasks import kinds as task_kinds
from fastapi.testclient import TestClient

TERMINAL = {"succeeded", "failed", "cancelled"}


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(_env_file=None, env="test", database_url=f"sqlite:///{tmp_path / 'eval.db'}",
                    data_dir=tmp_path / "data", datasets_dir=tmp_path / "ds",
                    secret_key="test-secret-key-0123456789-abcdefghijklmnop", log_level="WARNING", strict_modules=False)


@pytest.fixture(autouse=True)
def _kind_and_registry() -> Iterator[None]:
    """Adopt eval.run the way task_wiring will (only if not already adopted); isolate sandbox/suite globals."""
    added = False
    if task_kinds.get_kind("eval.run") is None:
        s = KINDS[0]
        task_kinds.register_task_kind(task_kinds.TaskKind(kind=s.kind, handler=s.handler, description=s.description,
                                                          input_schema=s.input_schema, risk_level=s.risk_level,
                                                          maturity=s.maturity, input_model=s.input_model))
        added = True
    yield
    registry.unregister_service("sandbox")
    registry.unregister_service("agent_runtime")
    if added:
        task_kinds.unregister_task_kind("eval.run")
    suites.configure(None)
    suites._suites.clear()


def wait_task(client: TestClient, task_id: str, timeout: float = 20.0) -> dict[str, Any]:
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        t = client.get(f"/api/v1/tasks/{task_id}").json()
        if t["status"] in TERMINAL:
            return t
        time.sleep(0.05)
    raise AssertionError("task did not finish")


@pytest.fixture
def start_run(authed_client: TestClient) -> Callable[..., dict[str, Any]]:
    def _go(suite_keys: list[str], **extra: Any) -> dict[str, Any]:
        r = authed_client.post("/api/v1/eval/runs", json={"suite_keys": suite_keys, **extra})
        assert r.status_code == 202, r.text
        run = r.json()
        wait_task(authed_client, run["task_id"])
        return authed_client.get(f"/api/v1/eval/runs/{run['id']}").json()
    return _go


@pytest.fixture
def answers() -> dict[str, str]:
    """prompt -> a correct answer, derived from the dataset `expected` fields (checker-specific formatting)."""
    out: dict[str, str] = {}
    for s in suites.all_suites().values():
        for it in s.items:
            kind, exp = it["checker"]["kind"], it.get("expected")
            if kind == "set_match":
                text = ", ".join(exp)
            elif kind == "tool_trace":
                import json
                text = json.dumps([{"tool": e["tool"], "args": e.get("args", {}) or ({"query": "x"} if e["tool"] == "search" else {})}
                                   for e in exp])
            elif kind == "unit_tests":
                text = "```python\n# correct\n```"
            else:
                text = f"Answer: {exp}"
            out[it["prompt"]] = text
    return out


class FakeSandbox:
    """Local stub of the Sandbox contract. It NEVER executes code: it answers from a marker in the submitted source."""

    def __init__(self) -> None:
        self.requests: list[SandboxRequest] = []
        self.status = SandboxRunStatus.succeeded

    def run(self, db: Any, ctx: Any, request: SandboxRequest, *, approval_id: Any = None) -> SandboxResult:
        self.requests.append(request)
        status = SandboxRunStatus.succeeded if "# correct" in request.code else self.status
        if "# correct" not in request.code and self.status == SandboxRunStatus.succeeded:
            status = SandboxRunStatus.failed
        g = GuaranteeReport(scrubbed_env=True, temp_workspace=True, cpu_time_limit=True, memory_limit=False,
                            wall_timeout=True, network_disabled=False, filesystem_isolated=False, process_isolated=True)
        n = 1
        return SandboxResult(status=status, backend=SandboxBackendName.subprocess,
                             isolation_requested=IsolationLevel.best_effort, guarantees=g,
                             tests=RunTestSummary(total=n, passed=int(status == SandboxRunStatus.succeeded),
                                                  failed=int(status == SandboxRunStatus.failed)),
                             refused_reason="stub refusal" if status == SandboxRunStatus.refused else None)


@pytest.fixture
def fake_sandbox() -> FakeSandbox:
    sb = FakeSandbox()
    registry.register_service("sandbox", sb)
    return sb
