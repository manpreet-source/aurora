"""Canonical backend module list. main.py discovers `aurora.<name>.router.router` for each entry."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ModuleSpec:
    name: str
    label: str
    description: str
    phase: int = 1
    maturity: str = "implemented"  # honesty ceiling once loaded: implemented|partial|simulated|research (a module may export MATURITY to lower it)


MODULES: tuple[ModuleSpec, ...] = (
    ModuleSpec("core_auth", "Authentication & users", "Login, JWT cookies, users, tenants"),
    ModuleSpec("rbac", "Roles & permissions", "Roles, permission checks, role assignment"),
    ModuleSpec("audit", "Audit log", "Append-only hash-chained audit trail"),
    ModuleSpec("observability", "Observability", "Structured logging, health, metrics, request tracing"),
    ModuleSpec("security", "Security & policy", "Policy engine, approvals, STOP, injection scanner"),
    ModuleSpec("budgets", "Budgets", "Token / cost / time limits"),
    ModuleSpec("gateway_providers", "Model providers", "OpenAI-compatible, Anthropic, deterministic fallback adapters"),
    ModuleSpec("gateway_routing", "Model routing", "Registry, discovery, routing, circuit breaker, usage"),
    ModuleSpec("conversations", "Conversations", "Persistence and search"),
    ModuleSpec("chat_stream", "Chat streaming", "SSE chat, stop/retry, feedback, export"),
    ModuleSpec("uploads", "Uploads", "Validated file uploads"),
    ModuleSpec("tasks", "Tasks", "Task model, DB-backed runner behind WorkflowEngine"),
    ModuleSpec("compute", "Compute", "Hardware detection, placement decisions, limits"),
    ModuleSpec("memory", "Knowledge memory", "Records with provenance, hybrid retrieval, poisoning guard"),
    ModuleSpec("integrations", "Integrations", "Status and tests of external dependencies"),
    ModuleSpec("intelligence", "Intelligence registry", "Module registry, lifecycle, guarded execution (no modules registered in Phase 1)", phase=2),
    # ---- Phase 2-9 modules. ORDER IS THE LAYERING RULE: a module may import `aurora.<m>.service` only from modules that
    # appear EARLIER in this tuple (plus contracts/ and the scaffold); anything else goes through aurora.registry.
    # `system` stays last. tests/test_module_layering.py enforces this statically.
    ModuleSpec("object_storage", "Object storage", "Local + S3-compatible blob store with checksums and tenant prefix (S3 unverified live)", phase=9, maturity="partial"),
    ModuleSpec("notifications", "Notifications", "In-app inbox and signed SSRF-protected webhooks", phase=9),
    ModuleSpec("telemetry", "Telemetry", "Optional OpenTelemetry, Prometheus extension, GPU metrics", phase=9, maturity="partial"),
    ModuleSpec("sandbox", "Sandbox", "Isolated code execution (subprocess best-effort; container backend unavailable without docker)", phase=7, maturity="partial"),
    ModuleSpec("embeddings", "Embeddings", "Pluggable embedding providers and rerankers with version tracking", phase=3, maturity="partial"),
    ModuleSpec("hf_integration", "Hugging Face", "Model metadata, endpoint adapter, download plans only (live unverified)", phase=3, maturity="partial"),
    ModuleSpec("rls", "Row-level security", "Generated Postgres RLS policies (never executed against Postgres)", phase=9, maturity="partial"),
    ModuleSpec("backups", "Backups", "SQLite online backup + restore verification; Postgres scripts unverified", phase=9, maturity="partial"),
    ModuleSpec("research_sources", "Research sources", "arXiv, Crossref, OpenAlex, PubMed adapters (live unverified)", phase=3, maturity="partial"),
    ModuleSpec("documents", "Documents", "Ingestion pipeline: extract, chunk, dedup, classify, embed, search with citations", phase=3),
    ModuleSpec("tools", "Tools", "Tool registry, per-agent allowlists (default deny), guarded execution", phase=2),
    ModuleSpec("collab", "Hybrid collaboration", "Five collaboration modes, feedback, expert input, review queue", phase=2),
    ModuleSpec("agent_registry", "Agent registry", "Agent definitions, versions, identities, scopes, templates", phase=2),
    ModuleSpec("agent_messages", "Agent messages", "Message bus, delegation graph with cycle detection, run limits", phase=2),
    ModuleSpec("agent_roster", "Agent roster", "The 12 roster agents with scoped permissions and real handlers", phase=2, maturity="partial"),
    ModuleSpec("agent_graph", "Agent workflows", "Bounded LangGraph supervisor workflow as a task kind", phase=2, maturity="partial"),
    ModuleSpec("agent_analytics", "Agent analytics", "Per-agent metrics from real executions", phase=2),
    ModuleSpec("sim_core", "Simulation core", "Scenario engine with required assumptions, seeded reproducible runs", phase=7, maturity="simulated"),
    ModuleSpec("sim_domains", "Simulation domains", "Physics, math, economics, logistics, energy, environment plugins", phase=7, maturity="simulated"),
    ModuleSpec("experiments", "Experiments", "Registry, runs, immutable records, datasets, progress", phase=6),
    ModuleSpec("research_lab", "Research laboratory", "Projects, papers, hypotheses with verification-status separation", phase=3),
    ModuleSpec("research_reports", "Research reports", "Reports from stored records with citation integrity and PDF export", phase=3),
    ModuleSpec("knowledge_graph", "Knowledge graph", "Entities, relationships, evidence, traversal (SQL; Neo4j interface only)", phase=3, maturity="partial"),
    ModuleSpec("consolidation", "Memory consolidation", "Near-duplicate and contradiction detection, freshness, poisoning review", phase=3, maturity="partial"),
    ModuleSpec("learning_validation", "Learning validation", "Knowledge validation pipeline and leakage detection", phase=4),
    ModuleSpec("learning_sched", "Learning scheduler", "Durable scheduler; jobs run through the task engine", phase=4),
    ModuleSpec("eval_bench", "Evaluation", "Benchmark suites, runner, baselines, regression gate", phase=4),
    ModuleSpec("learning_reports", "Learning reports", "Daily/weekly/monthly reports from real data", phase=4),
    ModuleSpec("training", "Training", "Dataset validation, jobs, registry; demonstration-scale numpy trainer only", phase=5, maturity="partial"),
    ModuleSpec("evo_pipeline", "Self-improvement pipeline", "Observation to monitoring state machine with gates", phase=5, maturity="partial"),
    ModuleSpec("evo_release", "Staged release", "Approved config-level releases with rollback", phase=5, maturity="partial"),
    ModuleSpec("discovery", "Scientific discovery", "Discovery lifecycle orchestrator with review gates", phase=6, maturity="research"),
    ModuleSpec("innovation", "Innovation lab", "Idea lifecycle; code only via sandbox; human-approved release records", phase=7, maturity="research"),
    ModuleSpec("quantum", "Quantum", "Numpy statevector simulator (simulation only)", phase=8, maturity="simulated"),
    ModuleSpec("quantum_providers", "Quantum providers", "Qiskit/aer adapter, IBM adapter unavailable, VQE demo", phase=8, maturity="simulated"),
    ModuleSpec("cognitive", "Cognitive research", "Observable self-assessment and calibration; no consciousness claims", phase=8, maturity="research"),
    ModuleSpec("robotics", "Robotics", "Adapter registry and simulated robot; real adapters unavailable", phase=8, maturity="simulated"),
    ModuleSpec("system", "System", "Overview state, modules, settings"),
)

# Nav-level capabilities shown in /system/modules. A capability whose name is also a MODULES name is represented by that
# module row. For the others the row is "planned"/"research" while none of its backing modules is loaded, and "active" +
# maturity "partial" (see the individual module rows for specifics) as soon as one is.
PLANNED: tuple[tuple[str, str, str], ...] = (
    ("agents", "Agents", "planned"),
    ("research", "Research", "planned"),
    ("learning", "Learning", "research"),
    ("self_improvement", "Self-improvement", "research"),
    ("experiments", "Experiments", "planned"),
    ("simulator", "Simulator", "planned"),
    ("innovation", "Innovation", "research"),
    ("quantum", "Quantum", "research"),
    ("cognitive", "Cognitive", "research"),
    ("robotics", "Robotics", "research"),
)
CAPABILITY_MODULES: dict[str, tuple[str, ...]] = {
    "agents": ("agent_registry", "agent_roster", "agent_graph", "agent_messages"),
    "research": ("research_lab", "research_sources", "research_reports"),
    "learning": ("learning_sched", "learning_validation", "learning_reports"),
    "self_improvement": ("evo_pipeline", "evo_release", "training"),
    "experiments": ("experiments",),
    "simulator": ("sim_core", "sim_domains"),
    "innovation": ("innovation",),
    "quantum": ("quantum",),
    "cognitive": ("cognitive",),
    "robotics": ("robotics",),
}
