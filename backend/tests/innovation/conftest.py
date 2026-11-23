"""Local stubs for innovation tests. StubSandbox is a test double, NOT the real sandbox: it never executes code."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from aurora import registry
from aurora.contracts.sandbox import (
    GuaranteeReport,
    IsolationLevel,
    RunTestSummary,
    SandboxBackendName,
    SandboxRequest,
    SandboxResult,
    SandboxRunStatus,
)


class StubSandbox:
    def __init__(self) -> None:
        self.calls: list[SandboxRequest] = []
        self.status = SandboxRunStatus.succeeded
        self.tests: RunTestSummary | None = RunTestSummary(total=3, passed=3)

    def run(self, db, ctx, request: SandboxRequest, *, approval_id=None) -> SandboxResult:  # noqa: ANN001
        self.calls.append(request)
        g = GuaranteeReport(scrubbed_env=True, temp_workspace=True, cpu_time_limit=False, memory_limit=False,
                            wall_timeout=True, network_disabled=False, filesystem_isolated=False,
                            process_isolated=False, notes=["test stub: nothing was executed"])
        return SandboxResult(status=self.status, backend=SandboxBackendName.subprocess,
                             isolation_requested=IsolationLevel.best_effort, guarantees=g, exit_code=0,
                             tests=self.tests)


@pytest.fixture
def sandbox_stub() -> Iterator[StubSandbox]:
    s = StubSandbox()
    registry.register_service("sandbox", s)
    yield s
    registry.unregister_service("sandbox")
