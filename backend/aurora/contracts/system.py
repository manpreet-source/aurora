"""system contract: overview state (dashboard), modules, settings."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import Field, model_serializer

from .common import Maturity, RequestSchema, Schema

OVERVIEW_SECTIONS = ("tasks", "conversations", "memory", "models", "security", "compute", "budgets",
                     "usage_24h", "audit", "integrations")
# Phase 2-9 sections. Each is OPTIONAL: absent from the JSON when its module is not loaded (not listed in `unavailable`);
# present-but-failed contributors are listed in `unavailable` and omitted. Contributors register via
# registry.register_overview_contributor(<key>, fn(db, ctx) -> dict) and return a dict valid for the section model.
OVERVIEW_OPTIONAL_SECTIONS = ("agents", "research", "knowledge_graph", "documents", "learning", "evaluation", "evolution",
                              "training", "experiments", "simulation", "sandbox", "innovation", "quantum", "cognitive",
                              "robotics", "notifications", "backups", "storage")


class ModuleStatusOut(Schema):
    name: str
    label: str
    phase: int
    maturity: Maturity
    status: Literal["active", "degraded", "planned", "research", "error", "skipped"]
    detail: str = ""


class SystemInfo(Schema):
    status: Literal["ok", "degraded", "down"]
    version: str
    environment: str
    uptime_seconds: float
    database: str  # "sqlite" | "postgresql" ...
    python: str


class TasksSection(Schema):
    counts_by_status: dict[str, int]
    running: int
    recent: list[dict] = Field(default_factory=list)  # [{id, title, kind, status, updated_at}] max 8


class ConversationsSection(Schema):
    total: int
    last_activity_at: datetime | None = None


class MemorySection(Schema):
    records: int
    unverified: int
    quarantined: int
    # Phase 3 additions (None = the owning module is absent; never a made-up zero)
    duplicates_open: int | None = None
    contradictions_open: int | None = None
    embedding_model: str | None = None
    neural_embeddings: bool | None = None

    @model_serializer(mode="wrap")
    def _omit_absent_extras(self, handler: Any) -> dict[str, Any]:
        data = handler(self)
        for key in ("duplicates_open", "contradictions_open", "embedding_model", "neural_embeddings"):
            if data.get(key) is None:
                data.pop(key, None)
        return data


class ModelsSection(Schema):
    providers_total: int
    providers_healthy: int
    models_enabled: int
    circuits_open: int
    simulated_only: bool  # True when the only usable provider is the deterministic fallback


class SecuritySection(Schema):
    stop_active: bool
    pending_approvals: int
    blocked_24h: int
    findings_24h: int


class ComputeSection(Schema):
    cpu_percent: float
    ram_percent: float
    accelerator: str
    active_leases: int
    cloud_enabled: bool


class BudgetsSection(Schema):
    tokens_used_today: int
    cost_usd_today: float
    budgets_at_risk: int  # >=80% of a hard limit


class UsageSection(Schema):
    requests: int
    tokens: int
    cost_usd: float
    errors: int
    simulated_requests: int


class AuditSection(Schema):
    chain_valid: bool | None  # None = not checked / unavailable
    events_total: int
    last_event_at: datetime | None = None


class IntegrationsSection(Schema):
    connected: int
    not_configured: int
    unavailable: int
    degraded_or_error: int


class AgentsSection(Schema):
    defined: int
    enabled: int
    runs_24h: int
    running: int
    failed_24h: int


class ResearchSection(Schema):
    projects: int
    papers: int
    hypotheses: int
    aurora_generated_hypotheses: int
    reports: int
    sources_live_verified: int  # normally 0: live access is unverified unless a live smoke test ran


class KnowledgeGraphSection(Schema):
    entities: int
    relationships: int


class DocumentsSection(Schema):
    documents: int
    chunks: int
    rejected: int
    embedding_model: str | None = None


class LearningSection(Schema):
    jobs: int
    active_jobs: int
    runs_24h: int
    failed_24h: int
    records_rejected_24h: int
    last_run_at: datetime | None = None


class EvaluationSection(Schema):
    runs: int
    last_run_at: datetime | None = None
    last_overall: float | None = None  # from executed items only
    last_run_simulated: bool | None = None  # True: answered by the deterministic fallback -> not capability evidence


class EvolutionSection(Schema):
    open_proposals: int
    pending_approvals: int
    active_releases: int
    rolled_back_30d: int


class TrainingSection(Schema):
    datasets: int
    jobs: int
    models: int
    active_model: str | None = None


class ExperimentsSection(Schema):
    total: int
    ongoing: int
    completed: int
    failed: int
    reproducible: int


class SimulationSection(Schema):
    scenarios: int
    runs_24h: int
    mode: Literal["simulation"] = "simulation"


class SandboxSection(Schema):
    runs_24h: int
    refused_24h: int
    container_backend_available: bool
    strict_isolation_available: bool


class InnovationSection(Schema):
    ideas: int
    in_human_review: int
    approved_releases: int


class QuantumSection(Schema):
    jobs_24h: int
    mode: Literal["simulation"] = "simulation"
    hardware_available: bool = False


class CognitiveSection(Schema):
    graded_records: int
    ece: float | None = None  # None when too few graded records


class RoboticsSection(Schema):
    devices: int
    commands_24h: int
    simulated_only: bool = True


class NotificationsSection(Schema):
    unread: int  # the caller's own


class BackupsSection(Schema):
    count: int
    last_backup_at: datetime | None = None
    last_verified_at: datetime | None = None


class StorageSection(Schema):
    backend: str
    objects: int


class OverviewAlert(Schema):
    severity: Literal["info", "warning", "critical"]
    message: str
    href: str | None = None


class OverviewState(Schema):
    """GET /api/v1/overview/state. A section is None (and listed in `unavailable`) if its module is not loaded
    or failed; the UI must render that honestly rather than inventing numbers."""

    generated_at: datetime
    system: SystemInfo
    modules: list[ModuleStatusOut]
    tasks: TasksSection | None = None
    conversations: ConversationsSection | None = None
    memory: MemorySection | None = None
    models: ModelsSection | None = None
    security: SecuritySection | None = None
    compute: ComputeSection | None = None
    budgets: BudgetsSection | None = None
    usage_24h: UsageSection | None = None
    audit: AuditSection | None = None
    integrations: IntegrationsSection | None = None
    agents: AgentsSection | None = None
    research: ResearchSection | None = None
    knowledge_graph: KnowledgeGraphSection | None = None
    documents: DocumentsSection | None = None
    learning: LearningSection | None = None
    evaluation: EvaluationSection | None = None
    evolution: EvolutionSection | None = None
    training: TrainingSection | None = None
    experiments: ExperimentsSection | None = None
    simulation: SimulationSection | None = None
    sandbox: SandboxSection | None = None
    innovation: InnovationSection | None = None
    quantum: QuantumSection | None = None
    cognitive: CognitiveSection | None = None
    robotics: RoboticsSection | None = None
    notifications: NotificationsSection | None = None
    backups: BackupsSection | None = None
    storage: StorageSection | None = None
    alerts: list[OverviewAlert] = Field(default_factory=list)
    unavailable: list[str] = Field(default_factory=list)
    honesty_notes: list[str] = Field(default_factory=list)  # e.g. "Only the deterministic local fallback is configured"

    @model_serializer(mode="wrap")
    def _omit_absent_optional_sections(self, handler: Any) -> dict[str, Any]:
        data = handler(self)
        for key in OVERVIEW_OPTIONAL_SECTIONS:
            if data.get(key) is None:
                data.pop(key, None)
        return data


class TenantSettings(Schema):
    default_model_id: uuid.UUID | None = None
    theme: Literal["dark"] = "dark"
    chat_temperature: float = 0.2
    chat_max_tokens: int = 1024
    memory_default_retention_days: int | None = None
    require_approval_for_high_risk: bool = True
    audit_retention_days: int = 365  # informational; audit rows are never deleted by the app
    allow_cloud_compute: bool = False


class SettingsUpdate(RequestSchema):
    default_model_id: uuid.UUID | None = None
    chat_temperature: float | None = Field(default=None, ge=0, le=2)
    chat_max_tokens: int | None = Field(default=None, ge=1, le=32_000)
    memory_default_retention_days: int | None = Field(default=None, ge=1)
    require_approval_for_high_risk: bool | None = None
    allow_cloud_compute: bool | None = None


class UsagePoint(Schema):
    day: str
    requests: int
    tokens: int
    cost_usd: float


class VersionOut(Schema):
    version: str
    environment: str
    python: str
    commit: str | None = None
