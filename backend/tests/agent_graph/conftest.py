"""agent_graph fixtures: real app + real DbWorkflowEngine, a scripted STUB AgentRuntime (never a model)."""

from __future__ import annotations

import threading
import time
import uuid
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from aurora import registry
from aurora.agent_graph.task_kinds import KINDS
from aurora.config import Settings
from aurora.contracts.agent_roster import InvokeOut
from aurora.contracts.protocols import SERVICE_AGENT_RUNTIME
from aurora.tasks.kinds import TaskKind, register_task_kind, unregister_task_kind
from fastapi.testclient import TestClient

BASE = "/api/v1/agent-workflows"
DONE = {"succeeded", "failed", "cancelled", "limit_exceeded"}


class StubRuntime:
    """Scripted stand-in for the roster runtime. Every output is flagged simulated=True."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, str, dict[str, Any]]] = []
        self.plan: list[dict[str, Any]] | None = [
            {"id": "a", "agent": "researcher", "instruction": "find facts", "depends_on": []},
            {"id": "b", "agent": "data_analyst", "instruction": "analyse", "depends_on": ["a"]}]
        self.fail_agents: set[str] = set()
        self.block: threading.Event | None = None  # when set, worker calls wait on it
        self.entered = threading.Event()
        self.cancel_seen = False

    def invoke(self, db: Any, ctx: Any, agent_key: str, input_text: str, *, context: dict[str, Any] | None = None,
               run_id: uuid.UUID | None = None, model_id: uuid.UUID | None = None, cancel: Any = None) -> InvokeOut:
        self.calls.append((agent_key, input_text, context or {}))
        if self.block is not None and agent_key not in {"planning"}:
            self.entered.set()
            while not self.block.wait(0.02):
                if cancel is not None and cancel.is_cancelled:
                    self.cancel_seen = True
                    cancel.raise_if_cancelled()
        if agent_key in self.fail_agents:
            raise RuntimeError("boom from stub agent")
        output: dict[str, Any] = {"summary": f"{agent_key} done", "confidence": 0.5}
        if agent_key == "planning" and self.plan is not None:
            output["plan"] = self.plan
        return InvokeOut(agent_key=agent_key, run_id=uuid.uuid4(), status="succeeded", output=output, tool_calls=1,
                         simulated=True, provider_label="test stub (scripted, not an LLM)")


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(_env_file=None, env="test", database_url=f"sqlite:///{tmp_path / 'ag.db'}",
                    data_dir=tmp_path / "data", secret_key="test-secret-key-0123456789-abcdefghijklmnop",
                    log_level="WARNING", strict_modules=False)


@pytest.fixture
def runtime() -> Iterator[StubRuntime]:
    rt = StubRuntime()
    registry.register_service(SERVICE_AGENT_RUNTIME, rt)
    for k in KINDS:  # task_wiring (not mine) adopts KINDS in production; tests register the same spec explicitly
        register_task_kind(TaskKind(kind=k.kind, handler=k.handler, description=k.description,  # type: ignore[arg-type]
                                    input_schema=k.input_schema, risk_level=k.risk_level, maturity=k.maturity,
                                    input_model=k.input_model))
    yield rt
    registry.unregister_service(SERVICE_AGENT_RUNTIME)
    for k in KINDS:
        unregister_task_kind(k.kind)


@pytest.fixture
def wait(authed_client: TestClient) -> Callable[..., dict[str, Any]]:
    def _wait(wid: str, statuses: set[str] | None = None, timeout: float = 15.0) -> dict[str, Any]:
        want = statuses or DONE
        end = time.monotonic() + timeout
        last: dict[str, Any] = {}
        while time.monotonic() < end:
            r = authed_client.get(f"{BASE}/{wid}")
            assert r.status_code == 200, r.text
            last = r.json()
            if last["status"] in want:
                return last
            time.sleep(0.05)
        raise AssertionError(f"workflow never reached {want}: {last}")
    return _wait
