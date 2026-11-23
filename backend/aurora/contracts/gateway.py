"""gateway_providers + gateway_routing contract: provider CRUD, adapter protocol, registry, routing, usage."""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from datetime import datetime
from enum import StrEnum
from typing import Any, Literal, Protocol, runtime_checkable

from pydantic import Field

from .common import RequestSchema, Schema

LOCAL_FALLBACK_LABEL = "local-fallback (deterministic, not an LLM)"


class ProviderKind(StrEnum):
    openai_compatible = "openai_compatible"  # OpenAI, vLLM, Ollama (/v1), LM Studio, llama.cpp server, ...
    anthropic = "anthropic"
    local_fallback = "local_fallback"  # always available, deterministic, clearly labelled, never claims intelligence


class ProviderStatus(StrEnum):
    unconfigured = "unconfigured"
    healthy = "healthy"
    degraded = "degraded"
    down = "down"


# ---- adapter protocol (used by gateway_routing; implemented in gateway_providers) -------------------------
class ChatMessage(Schema):
    role: Literal["system", "user", "assistant", "tool"]
    content: str


class CompletionRequest(Schema):
    model: str  # provider-native model name
    messages: list[ChatMessage]
    temperature: float = 0.2
    max_tokens: int = 1024
    stop: list[str] | None = None
    timeout_seconds: float = 60.0


class Usage(Schema):
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    cost_usd: float = 0.0
    latency_ms: float = 0.0


class CompletionResult(Schema):
    text: str
    finish_reason: str = "stop"  # stop | length | error | cancelled
    usage: Usage = Field(default_factory=Usage)
    model: str
    provider_kind: ProviderKind
    simulated: bool = False  # True for local_fallback: UI must show a "simulated" badge
    label: str | None = None


class CompletionChunk(Schema):
    delta: str = ""
    finish_reason: str | None = None
    usage: Usage | None = None  # present on the last chunk when known


class ModelInfo(Schema):
    name: str
    context_window: int | None = None
    capabilities: list[str] = Field(default_factory=lambda: ["chat"])
    input_cost_per_1k: float = 0.0
    output_cost_per_1k: float = 0.0


@runtime_checkable
class ProviderAdapter(Protocol):
    """Sync adapter. Must honour timeout_seconds; stream() must be closable (generator close => abort upstream)."""

    kind: ProviderKind

    def complete(self, req: CompletionRequest) -> CompletionResult: ...
    def stream(self, req: CompletionRequest) -> Iterator[CompletionChunk]: ...
    def list_models(self) -> list[ModelInfo]: ...
    def health(self) -> tuple[ProviderStatus, str]: ...


# ---- providers (gateway_providers) ------------------------------------------------------------------------
class ProviderOut(Schema):
    id: uuid.UUID
    name: str
    kind: ProviderKind
    base_url: str | None
    has_api_key: bool  # the key itself is NEVER returned
    default_model: str | None
    enabled: bool
    status: ProviderStatus
    status_detail: str = ""
    simulated: bool
    last_checked_at: datetime | None = None
    config: dict[str, Any] = Field(default_factory=dict)


class ProviderCreate(RequestSchema):
    name: str = Field(min_length=1, max_length=80)
    kind: ProviderKind
    base_url: str | None = None
    api_key: str | None = Field(default=None, repr=False)  # write-only; Fernet-encrypted at rest
    default_model: str | None = None
    config: dict[str, Any] = Field(default_factory=dict)


class ProviderUpdate(RequestSchema):
    name: str | None = None
    base_url: str | None = None
    api_key: str | None = Field(default=None, repr=False)
    default_model: str | None = None
    enabled: bool | None = None
    config: dict[str, Any] | None = None


class ProviderTestOut(Schema):
    ok: bool
    status: ProviderStatus
    detail: str
    latency_ms: float | None = None
    models_found: int | None = None


# ---- registry / routing (gateway_routing) -----------------------------------------------------------------
class ModelOut(Schema):
    id: uuid.UUID
    provider_id: uuid.UUID
    provider_name: str
    name: str  # provider-native
    display_name: str
    capabilities: list[str]
    context_window: int | None
    input_cost_per_1k: float
    output_cost_per_1k: float
    enabled: bool
    simulated: bool
    source: Literal["discovered", "manual", "builtin"]
    health: ProviderStatus
    discovered_at: datetime | None = None


class ModelCreate(RequestSchema):
    provider_id: uuid.UUID
    name: str
    display_name: str | None = None
    capabilities: list[str] = Field(default_factory=lambda: ["chat"])
    context_window: int | None = None
    input_cost_per_1k: float = 0.0
    output_cost_per_1k: float = 0.0


class ModelUpdate(RequestSchema):
    display_name: str | None = None
    enabled: bool | None = None
    capabilities: list[str] | None = None
    context_window: int | None = None
    input_cost_per_1k: float | None = None
    output_cost_per_1k: float | None = None


class DiscoveryOut(Schema):
    providers_checked: int
    models_added: int
    models_updated: int
    errors: list[dict[str, str]]  # [{provider, error}]


class RoutingStrategy(StrEnum):
    local_first = "local_first"
    cost = "cost"
    latency = "latency"
    quality = "quality"  # operator-ranked order via `preference`


class RoutingPolicyOut(Schema):
    strategy: RoutingStrategy
    default_model_id: uuid.UUID | None
    preference: list[uuid.UUID]  # ranked model ids, used by `quality` and as tie-breaker
    allow_simulated_fallback: bool  # if all real models fail, may route to local_fallback (labelled)


class RoutingPolicyUpdate(RequestSchema):
    strategy: RoutingStrategy | None = None
    default_model_id: uuid.UUID | None = None
    preference: list[uuid.UUID] | None = None
    allow_simulated_fallback: bool | None = None


class ResolveIn(RequestSchema):
    task_type: str = "chat"
    capabilities: list[str] = Field(default_factory=lambda: ["chat"])
    requested_model_id: uuid.UUID | None = None
    min_context_window: int | None = None


class RouteDecision(Schema):
    model_id: uuid.UUID
    provider_id: uuid.UUID
    provider_kind: ProviderKind
    model_name: str
    simulated: bool
    reason: str
    fallbacks: list[uuid.UUID]


class CircuitState(StrEnum):
    closed = "closed"
    open = "open"
    half_open = "half_open"


class CircuitOut(Schema):
    provider_id: uuid.UUID
    provider_name: str
    state: CircuitState
    consecutive_failures: int
    opened_at: datetime | None = None
    next_probe_at: datetime | None = None
    last_error: str | None = None


class UsageBucket(Schema):
    key: str  # model name / provider / day (ISO date) depending on group_by
    requests: int
    errors: int
    prompt_tokens: int
    completion_tokens: int
    cost_usd: float
    avg_latency_ms: float
    p95_latency_ms: float | None = None


class UsageSummary(Schema):
    since: datetime
    until: datetime
    group_by: Literal["model", "provider", "day", "none"]
    totals: UsageBucket
    buckets: list[UsageBucket]
    simulated_requests: int  # transparency: how many served by the deterministic fallback
