"""Fixtures: local stubs for every dependency (registry, tool gateway, sandbox, simulation, research source).
Nothing here talks to a real model, network or external system."""

from __future__ import annotations

import uuid
from collections.abc import Callable, Iterator
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any

import pytest
from aurora import registry
from aurora.agent_roster import ports, service
from aurora.contracts.agent_registry import AgentConfig, AgentCreate
from aurora.contracts.common import AuthContext
from aurora.contracts.protocols import (
    PLUGIN_RESEARCH_SOURCE,
    PLUGIN_SIM_DOMAIN,
    SERVICE_SANDBOX,
    SERVICE_SIMULATION,
    SERVICE_TOOL_GATEWAY,
)
from aurora.contracts.research_sources import SourceRecord, SourceSearchResult
from aurora.contracts.sandbox import GuaranteeReport, SandboxResult
from aurora.contracts.sim_core import SimDomainOut, SimDomainResult
from aurora.contracts.tools import ToolResult, ToolStatus
from sqlalchemy.orm import Session


class FakeRegistry:
    """Stand-in for agent_registry (get/create/enable)."""

    def __init__(self) -> None:
        self.defs: dict[tuple[uuid.UUID, str], SimpleNamespace] = {}

    def get(self, db: Session, ctx: AuthContext, key: str) -> SimpleNamespace | None:
        return self.defs.get((ctx.tenant_id, key))

    def create(self, db: Session, ctx: AuthContext, body: AgentCreate, builtin: bool = False) -> SimpleNamespace:
        d = SimpleNamespace(id=uuid.uuid4(), key=body.key, status="draft", scopes=list(body.scopes),
                            tool_allowlist=list(body.tool_allowlist), config=body.config, builtin=builtin)
        self.defs[(ctx.tenant_id, body.key)] = d
        return d

    def enable(self, db: Session, ctx: AuthContext, d: SimpleNamespace) -> SimpleNamespace:
        d.status = "enabled"
        return d


class FakeGateway:
    """ToolGateway stand-in: scripted per tool, records calls (agent_key and run_id included)."""

    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []
        self.handlers: dict[str, Callable[[dict[str, Any]], ToolResult]] = {
            "calculator": lambda a: ToolResult(status=ToolStatus.succeeded,
                                               output={"expression": a["expression"], "result": _calc(a["expression"])}),
            "web_fetch": lambda a: ToolResult(status=ToolStatus.succeeded,
                                              output={"url": a["url"], "status": 200, "text": "fetched page text"}),
        }

    def execute(self, db: Session, ctx: AuthContext, tool: str, args: dict[str, Any], *,
                agent_key: str | None = None, run_id: uuid.UUID | None = None,
                approval_id: uuid.UUID | None = None) -> ToolResult:
        self.calls.append({"tool": tool, "args": args, "agent_key": agent_key, "run_id": run_id})
        h = self.handlers.get(tool)
        if h is None:
            return ToolResult(status=ToolStatus.denied, error="unknown tool")
        return h(args)


def _calc(expr: str) -> float:
    a, op, b = expr.split()
    x, y = float(a), float(b)
    return {"+": x + y, "*": x * y, "-": x - y}[op]


class FakeSandbox:
    def __init__(self) -> None:
        self.requests: list[Any] = []

    def run(self, db: Session, ctx: AuthContext, request: Any, **kw: Any) -> SandboxResult:
        self.requests.append(request)
        g = GuaranteeReport(scrubbed_env=True, temp_workspace=True, cpu_time_limit=True, memory_limit=False,
                            wall_timeout=True, network_disabled=False, filesystem_isolated=False,
                            process_isolated=True, notes=["stub"])
        return SandboxResult(status="succeeded", backend="subprocess", isolation_requested="best_effort",
                             guarantees=g, exit_code=0, stdout="ok\n")


class FakeDomain:
    def describe(self) -> SimDomainOut:
        return SimDomainOut(name="math.test", label="t", category="math", availability="simulation", parameters=[],
                            assumptions="toy assumptions", analytic_checks=[])

    def validate_params(self, params: dict[str, Any]) -> dict[str, Any]:
        if "n" not in params:
            raise ValueError("n required")
        return params


class FakeSim:
    def simulate(self, domain: str, params: dict[str, Any], seed: int = 0) -> SimDomainResult:
        return SimDomainResult(summary={"total": params["n"] * 2, "seed": seed}, series={"x": [1.0, 2.0, 5.0]})


class FakeSource:
    def __init__(self, abstract: str = "Graphene shows high mobility.") -> None:
        self.abstract = abstract

    def search(self, query: str, *, limit: int = 10, year_from: int | None = None, **kw: Any) -> SourceSearchResult:
        rec = SourceRecord(source="arxiv", external_id="2401.00001", title="Graphene mobility", authors=["A. Author"],
                           abstract=self.abstract, doi="10.1/abc", url="https://arxiv.org/abs/2401.00001",
                           attribution="arXiv", retrieved_at=datetime.now(UTC))
        return SourceSearchResult(records=[rec])


@pytest.fixture
def fake_registry() -> Iterator[FakeRegistry]:
    fr = FakeRegistry()
    ports.set_registry_adapter(fr)
    yield fr
    ports.set_registry_adapter(None)


@pytest.fixture
def gateway() -> Iterator[FakeGateway]:
    gw = FakeGateway()
    registry.register_service(SERVICE_TOOL_GATEWAY, gw)
    yield gw
    registry.unregister_service(SERVICE_TOOL_GATEWAY)


@pytest.fixture
def sandbox_svc() -> Iterator[FakeSandbox]:
    sb = FakeSandbox()
    registry.register_service(SERVICE_SANDBOX, sb)
    yield sb
    registry.unregister_service(SERVICE_SANDBOX)


@pytest.fixture
def sim_svc() -> Iterator[FakeSim]:
    sim = FakeSim()
    registry.register_service(SERVICE_SIMULATION, sim)
    registry.register_plugin(PLUGIN_SIM_DOMAIN, "math.test", FakeDomain())
    yield sim
    registry.unregister_service(SERVICE_SIMULATION)
    registry.unregister_plugin(PLUGIN_SIM_DOMAIN, "math.test")


@pytest.fixture
def source() -> Iterator[FakeSource]:
    s = FakeSource()
    registry.register_plugin(PLUGIN_RESEARCH_SOURCE, "arxiv", s)
    yield s
    registry.unregister_plugin(PLUGIN_RESEARCH_SOURCE, "arxiv")


@pytest.fixture
def tdb(db: Session, owner_ctx: AuthContext) -> Session:
    db.info["tenant_id"] = owner_ctx.tenant_id
    return db


@pytest.fixture
def seeded(tdb: Session, owner_ctx: AuthContext, fake_registry: FakeRegistry) -> FakeRegistry:
    service.seed(tdb, owner_ctx)
    return fake_registry


@pytest.fixture
def run(tdb: Session, owner_ctx: AuthContext, seeded: FakeRegistry) -> Callable[..., Any]:
    def _run(key: str, text: str, **kw: Any) -> Any:
        return service.RUNTIME.invoke(tdb, owner_ctx, key, text, **kw)
    return _run


def narrow(fr: FakeRegistry, ctx: AuthContext, key: str, *, scopes: list[str] | None = None,
           max_tool_calls: int | None = None, status: str | None = None) -> None:
    d = fr.defs[(ctx.tenant_id, key)]
    if scopes is not None:
        d.scopes = scopes
    if max_tool_calls is not None:
        d.config = AgentConfig(max_tool_calls=max_tool_calls)
    if status:
        d.status = status
