"""Cross-module Protocols (Phase 2-9 seams).

Producers implement a Protocol and register it through `aurora.registry`:
    registry.register_service(SERVICE_*, impl)       # exactly one provider
    registry.register_plugin(PLUGIN_*, name, impl)   # many providers
Consumers call `registry.get_service(...)` / `get_plugin(...)` lazily and MUST treat None as "capability absent" and
report that honestly (never substitute fake output). No module imports another module's router/models; direct imports
are limited to `aurora.<earlier-module>.service` per the module order in aurora/modules.py (see CONTRACT.md section 15).
DB-taking methods receive an already tenant-scoped `Session` (from `get_tenant_db`/`emit.session()`) and an `AuthContext`.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable, Sequence
from typing import Any, Protocol, runtime_checkable

from pydantic import Field
from sqlalchemy.orm import Session

from .agent_roster import InvokeOut
from .common import AuthContext, Availability, Schema
from .evo_release import ConfigTarget
from .intelligence import CancellationToken
from .notifications import NotificationEnvelope
from .object_storage import Namespace, StorageObjectOut
from .quantum import Circuit, QuantumResult
from .research_sources import SourceHealth, SourceRecord, SourceSearchResult
from .sandbox import SandboxRequest, SandboxResult
from .sim_core import SimDomainOut, SimDomainResult, SimRunOut
from .tools import ToolResult

# ---- registry names -------------------------------------------------------------------------------------------
SERVICE_AGENT_RUNTIME = "agent_runtime"  # provider: agent_roster
SERVICE_TOOL_GATEWAY = "tool_gateway"  # provider: tools
SERVICE_EMBEDDINGS = "embeddings"  # provider: embeddings (EmbeddingService)
SERVICE_SANDBOX = "sandbox"  # provider: sandbox
SERVICE_SIMULATION = "simulation_engine"  # provider: sim_core
SERVICE_OBJECT_STORE = "object_store"  # provider: object_storage
SERVICE_NOTIFICATIONS = "notification_sink"  # provider: notifications
SERVICE_ACTIVE_CONFIG = "active_config"  # provider: evo_release (ActiveConfigReader)
SERVICE_NAMES: tuple[str, ...] = (
    SERVICE_AGENT_RUNTIME, SERVICE_TOOL_GATEWAY, SERVICE_EMBEDDINGS, SERVICE_SANDBOX, SERVICE_SIMULATION,
    SERVICE_OBJECT_STORE, SERVICE_NOTIFICATIONS, SERVICE_ACTIVE_CONFIG,
)

PLUGIN_EMBEDDING_PROVIDER = "embedding_provider"
PLUGIN_RERANKER = "reranker"
PLUGIN_RESEARCH_SOURCE = "research_source"  # providers: research_sources (arxiv, crossref, openalex, pubmed)
PLUGIN_SANDBOX_BACKEND = "sandbox_backend"
PLUGIN_SIM_DOMAIN = "sim_domain"  # providers: sim_domains
PLUGIN_QUANTUM_BACKEND = "quantum_backend"  # providers: quantum (numpy), quantum_providers (qiskit_aer, ibm)
PLUGIN_ROBOTICS_ADAPTER = "robotics_adapter"
PLUGIN_TRAINER = "trainer"  # providers: training
PLUGIN_BENCHMARK_SUITE = "benchmark_suite"  # code-defined suites in addition to datasets/evaluation/*.jsonl
PLUGIN_CONFIG_TARGET = "config_release_target"  # providers: evo_release
PLUGIN_EXPERIMENT_EXECUTOR = "experiment_executor"  # providers: experiments (+ any module)
PLUGIN_TOOL = "tool"  # extra tools registered by other modules
PLUGIN_LEARNING_WORKFLOW = "learning_workflow"  # LearningWorkflowSpec, consumed by learning_sched
PLUGIN_KINDS: tuple[str, ...] = (
    PLUGIN_EMBEDDING_PROVIDER, PLUGIN_RERANKER, PLUGIN_RESEARCH_SOURCE, PLUGIN_SANDBOX_BACKEND, PLUGIN_SIM_DOMAIN,
    PLUGIN_QUANTUM_BACKEND, PLUGIN_ROBOTICS_ADAPTER, PLUGIN_TRAINER, PLUGIN_BENCHMARK_SUITE, PLUGIN_CONFIG_TARGET,
    PLUGIN_EXPERIMENT_EXECUTOR, PLUGIN_TOOL, PLUGIN_LEARNING_WORKFLOW,
)

# Event names for registry.emit(...) (payload always has `tenant_id`; ids as strings; never secrets).
EVENTS: tuple[str, ...] = (
    "task.failed", "approval.requested", "approval.decided", "security.finding", "learning.report_created",
    "evolution.proposal_created", "review.requested", "backup.completed", "agent.run_finished", "release.rolled_back",
)


# ---- agents / tools ---------------------------------------------------------------------------------------------
@runtime_checkable
class AgentRuntime(Protocol):
    """Provider: agent_roster. Invoked by agent_graph, evo_pipeline (observations), discovery, innovation."""

    def invoke(self, db: Session, ctx: AuthContext, agent_key: str, input_text: str, *,
               context: dict[str, Any] | None = None, run_id: uuid.UUID | None = None,
               model_id: uuid.UUID | None = None, cancel: CancellationToken | None = None) -> InvokeOut: ...


@runtime_checkable
class ToolGateway(Protocol):
    """Provider: tools. The ONLY way agents/tasks execute tools: allowlist (default deny) + policy + approval + log."""

    def execute(self, db: Session, ctx: AuthContext, tool: str, args: dict[str, Any], *,
                agent_key: str | None = None, run_id: uuid.UUID | None = None,
                approval_id: uuid.UUID | None = None) -> ToolResult: ...


@runtime_checkable
class ToolExecutor(Protocol):
    """An individual tool (plugin kind `tool` for extras; built-ins live in aurora.tools)."""

    name: str
    description: str
    input_schema: dict[str, Any]
    risk_level: str
    egress: bool

    def execute(self, db: Session, ctx: AuthContext, args: dict[str, Any]) -> Any: ...


# ---- embeddings -------------------------------------------------------------------------------------------------
@runtime_checkable
class EmbeddingProvider(Protocol):
    name: str
    kind: str
    model: str
    version: str
    neural: bool

    @property
    def dim(self) -> int | None: ...
    def availability(self) -> Availability: ...
    def embed(self, texts: Sequence[str]) -> list[list[float]]: ...  # raises Unavailable when it cannot


@runtime_checkable
class Reranker(Protocol):
    name: str
    neural: bool

    def rerank(self, query: str, candidates: Sequence[str]) -> list[float]: ...  # one score per candidate, same order


@runtime_checkable
class EmbeddingService(Protocol):
    """Provider: embeddings (service `embeddings`). Records (model, dim, version) with every stored vector."""

    def embed(self, db: Session, ctx: AuthContext, texts: Sequence[str], *,
              provider: str | None = None) -> tuple[list[list[float]], dict[str, Any]]: ...  # (vectors, {provider,model,dim,version,neural})
    def rerank(self, query: str, candidates: Sequence[str], *, reranker: str | None = None) -> list[float]: ...
    def default_provider_name(self) -> str: ...


# ---- research ---------------------------------------------------------------------------------------------------
@runtime_checkable
class ResearchSource(Protocol):
    """Adapters in aurora.research_sources (part A: arxiv, crossref + base/router; part B: openalex, pubmed)."""

    name: str

    def search(self, query: str, *, limit: int = 10, year_from: int | None = None,
               year_to: int | None = None) -> SourceSearchResult: ...  # never raises for network errors: returns a status
    def get(self, external_id: str) -> SourceRecord | None: ...
    def health(self) -> SourceHealth: ...


# ---- sandbox ----------------------------------------------------------------------------------------------------
@runtime_checkable
class Sandbox(Protocol):
    """Provider: sandbox (service `sandbox`). Generated/untrusted code runs ONLY here, never in the API process."""

    def run(self, db: Session, ctx: AuthContext, request: SandboxRequest, *,
            approval_id: uuid.UUID | None = None) -> SandboxResult: ...


@runtime_checkable
class SandboxBackend(Protocol):
    name: str

    def availability(self) -> Availability: ...
    def execute(self, request: SandboxRequest, workdir: str) -> SandboxResult: ...


# ---- simulation -------------------------------------------------------------------------------------------------
@runtime_checkable
class SimDomain(Protocol):
    """Domain plugin (kind `sim_domain`). Pure computation: deterministic given (params, seed)."""

    name: str

    def describe(self) -> SimDomainOut: ...
    def validate_params(self, params: dict[str, Any]) -> dict[str, Any]: ...  # returns normalised params or raises ValueError
    def run(self, params: dict[str, Any], seed: int) -> SimDomainResult: ...


@runtime_checkable
class SimulationEngine(Protocol):
    """Provider: sim_core (service `simulation_engine`)."""

    def run_scenario(self, db: Session, ctx: AuthContext, scenario_id: uuid.UUID, *, seed: int = 0,
                     overrides: dict[str, Any] | None = None) -> SimRunOut: ...
    def simulate(self, domain: str, params: dict[str, Any], seed: int = 0) -> SimDomainResult: ...  # ephemeral, no DB


# ---- quantum ----------------------------------------------------------------------------------------------------
@runtime_checkable
class QuantumBackend(Protocol):
    name: str
    mode: str  # "simulation" | "hardware"

    def availability(self) -> Availability: ...
    def max_qubits(self) -> int | None: ...
    def run(self, circuit: Circuit, *, shots: int, seed: int, return_statevector: bool = False) -> QuantumResult: ...


# ---- robotics ---------------------------------------------------------------------------------------------------
@runtime_checkable
class RoboticsAdapter(Protocol):
    name: str
    kind: str  # simulated | real
    supported_actions: tuple[str, ...]

    def availability(self) -> Availability: ...
    def connect(self, connection: dict[str, Any]) -> dict[str, Any]: ...  # returns initial state; raises Unavailable
    def get_state(self, state: dict[str, Any]) -> dict[str, Any]: ...
    def execute(self, state: dict[str, Any], action: str, params: dict[str, Any],
                limits: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]: ...  # (new_state, result)


# ---- storage / notifications -----------------------------------------------------------------------------------
@runtime_checkable
class ObjectStore(Protocol):
    """Provider: object_storage. Keys are tenant-prefixed; every object has a sha256 verified on read."""

    def put(self, db: Session, tenant_id: uuid.UUID, namespace: Namespace, name: str, data: bytes, *,
            content_type: str = "application/octet-stream", created_by: uuid.UUID | None = None) -> StorageObjectOut: ...
    def get(self, db: Session, tenant_id: uuid.UUID, object_id: uuid.UUID) -> bytes: ...  # raises NotFound / checksum error
    def delete(self, db: Session, tenant_id: uuid.UUID, object_id: uuid.UUID) -> None: ...


@runtime_checkable
class NotificationSink(Protocol):
    """Provider: notifications. Best-effort: must never raise into the producer."""

    def notify(self, db: Session, tenant_id: uuid.UUID, envelope: NotificationEnvelope) -> int: ...  # recipients created


# ---- training / evaluation -------------------------------------------------------------------------------------
class TrainResult(Schema):
    model_bytes: bytes = b""
    metrics: dict[str, Any] = Field(default_factory=dict)  # real, measured on the provided splits
    epochs_run: int = 0
    simulated: bool = False


@runtime_checkable
class TrainerPlugin(Protocol):
    name: str
    requires_gpu: bool
    config_schema: dict[str, Any]

    def availability(self) -> Availability: ...
    def train(self, train: list[dict[str, Any]], validation: list[dict[str, Any]], test: list[dict[str, Any]],
              config: dict[str, Any], *, on_epoch: Callable[[int, dict[str, float], bytes], None] | None = None,
              cancel: CancellationToken | None = None) -> TrainResult: ...
    def evaluate(self, model_bytes: bytes, items: list[dict[str, Any]]) -> dict[str, float]: ...


class ItemCheck(Schema):
    verdict: str  # passed | failed | error | skipped (ItemVerdict values)
    detail: str = ""


@runtime_checkable
class BenchmarkSuite(Protocol):
    """Code-defined suite (kind `benchmark_suite`); JSONL dataset suites are loaded by eval_bench itself."""

    key: str
    category: str
    version: str

    def items(self) -> list[dict[str, Any]]: ...  # each has `id` and `prompt`
    def check(self, item: dict[str, Any], output: str) -> ItemCheck: ...


# ---- release ---------------------------------------------------------------------------------------------------
@runtime_checkable
class ConfigReleaseTarget(Protocol):
    """Applies a versioned config value to routing/prompt settings. MUST refuse any key under FORBIDDEN_TARGET_PREFIXES."""

    target: ConfigTarget

    def validate(self, key: str, value: dict[str, Any]) -> list[str]: ...  # error strings; empty = ok
    def read(self, db: Session, ctx: AuthContext, key: str) -> dict[str, Any] | None: ...
    def apply(self, db: Session, ctx: AuthContext, key: str, value: dict[str, Any]) -> None: ...


@runtime_checkable
class ActiveConfigReader(Protocol):
    """Provider: evo_release. Consumers (agent_roster prompts, gateway routing) may ask for an active override."""

    def get(self, db: Session, tenant_id: uuid.UUID, target: ConfigTarget, key: str) -> dict[str, Any] | None: ...


class LearningWorkflowSpec(Schema):
    key: str
    label: str
    cadence_hint: str  # daily | weekly | monthly | manual
    task_kind: str
    description: str
    default_params: dict[str, Any] = Field(default_factory=dict)
