"""Local stubs for evo_pipeline tests. They are test doubles, NOT real eval_bench / sandbox / tool gateway."""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from datetime import timedelta
from typing import Any

import pytest
from aurora import registry
from aurora.clock import utcnow
from aurora.contracts.common import Page
from aurora.contracts.eval_bench import (
    CompareRunsOut,
    EvalRunCreate,
    EvalRunOut,
    RunState,
    SuiteCategory,
    SuiteDelta,
    SuiteScore,
)
from aurora.contracts.sandbox import (
    GuaranteeReport,
    IsolationLevel,
    SandboxBackendName,
    SandboxRequest,
    SandboxResult,
    SandboxRunStatus,
)
from aurora.contracts.tools import ToolStatus


class StubEval:
    """In-memory eval port: scores are set by the test, `compare` does real arithmetic on them."""

    def __init__(self) -> None:
        self.runs: dict[uuid.UUID, EvalRunOut] = {}
        self.override = True
        self.started: list[tuple[EvalRunCreate, dict[str, Any] | None]] = []
        self.next_scores: list[float] = []

    def add(self, score: float | None, *, simulated: bool = False, label: str = "manual", state: RunState = RunState.completed,
            suite: str = "reasoning-basic", version: str = "1") -> EvalRunOut:
        rid = uuid.uuid4()
        ss = SuiteScore(suite_key=suite, category=SuiteCategory.reasoning, total=10, executed=10 if score is not None else 0,
                        passed=0, failed=0, errors=0, score=score, version=version)
        run = EvalRunOut(id=rid, label=label, state=state, task_id=None, model_label=None, simulated=simulated,
                         scores=[ss], overall=score, seed=0, created_by=uuid.uuid4(), created_at=utcnow())
        self.runs[rid] = run
        return run

    def supports_candidate_override(self) -> bool:
        return self.override

    def start_run(self, db, ctx, body: EvalRunCreate, *, candidate=None) -> EvalRunOut:  # noqa: ANN001
        self.started.append((body, candidate))
        return self.add(self.next_scores.pop(0) if self.next_scores else 0.5, label=body.label)

    def get_run(self, db, ctx, run_id):  # noqa: ANN001, ANN201
        return self.runs.get(run_id)

    def compare(self, db, ctx, a, b) -> CompareRunsOut:  # noqa: ANN001
        ra, rb = self.runs[a], self.runs[b]
        deltas = []
        for sa in ra.scores:
            sb = next((x for x in rb.scores if x.suite_key == sa.suite_key), None)
            d = None if sb is None or sa.score is None or sb.score is None else round(sb.score - sa.score, 6)
            deltas.append(SuiteDelta(suite_key=sa.suite_key, score_a=sa.score, score_b=sb.score if sb else None,
                                     delta=d, regressed_items=[], improved_items=[]))
        same = all(x.version == y.version for x in ra.scores for y in rb.scores if x.suite_key == y.suite_key)
        return CompareRunsOut(run_a=a, run_b=b, deltas=deltas, comparable=same, notes=[])

    def list_runs(self, db, ctx, *, limit: int) -> list[EvalRunOut]:  # noqa: ANN001
        return list(self.runs.values())


class StubSandbox:
    def __init__(self) -> None:
        self.calls: list[SandboxRequest] = []
        self.status = SandboxRunStatus.succeeded

    def run(self, db, ctx, request: SandboxRequest, *, approval_id=None) -> SandboxResult:  # noqa: ANN001
        self.calls.append(request)
        g = GuaranteeReport(scrubbed_env=True, temp_workspace=True, cpu_time_limit=False, memory_limit=False,
                            wall_timeout=True, network_disabled=False, filesystem_isolated=False,
                            process_isolated=False, notes=["test stub"])
        return SandboxResult(status=self.status, backend=SandboxBackendName.subprocess,
                             isolation_requested=IsolationLevel.best_effort, guarantees=g, exit_code=0)


class StubTools:
    def __init__(self) -> None:
        self.items: list[Any] = []

    def list_executions(self, db, *, limit, cursor, tool, status, agent_key, run_id, ctx):  # noqa: ANN001, ANN201
        return Page(items=[e for e in self.items if e.status == status], next_cursor=None)


@pytest.fixture
def ev() -> Iterator[StubEval]:
    s = StubEval()
    registry.register_service("eval_port", s)
    yield s
    registry.unregister_service("eval_port")


@pytest.fixture
def sandbox_stub() -> Iterator[StubSandbox]:
    s = StubSandbox()
    registry.register_service("sandbox", s)
    yield s
    registry.unregister_service("sandbox")


@pytest.fixture
def tools_stub() -> Iterator[StubTools]:
    s = StubTools()
    registry.register_service("tool_gateway", s)
    yield s
    registry.unregister_service("tool_gateway")


def tool_exec(status: ToolStatus, error: str = "boom") -> Any:
    from aurora.contracts.common import RiskLevel
    from aurora.contracts.tools import ToolExecutionOut

    return ToolExecutionOut(id=uuid.uuid4(), tool="web.fetch", agent_key="researcher", run_id=None, status=status,
                            args_hash="x", args_preview={}, output_preview=None, error=error,
                            risk_level=RiskLevel.low, duration_ms=1.0, created_by=uuid.uuid4(),
                            created_at=utcnow() - timedelta(minutes=1))
