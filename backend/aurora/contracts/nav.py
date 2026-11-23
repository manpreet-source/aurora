"""Frontend navigation + honesty-badge vocabulary (mirrored by apps/web; the web shell must not invent others).

Every nav page is a REAL page (no StatusPage placeholders remain). A page can still show data that is simulated,
unverified or unavailable: those states are rendered with the badges below, never hidden.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class NavPage:
    slug: str  # route = /<slug>
    label: str
    modules: tuple[str, ...]  # backend modules whose routes the page consumes
    status: str = "implemented"  # every page is implemented now; honesty lives in badges, not in page status
    group: str = "core"  # core | intelligence | science | platform


NAV_PAGES: tuple[NavPage, ...] = (
    NavPage("overview", "Overview", ("system",)),
    NavPage("chat", "Intelligence Chat", ("chat_stream", "conversations", "collab")),
    NavPage("agents", "Agent Network", ("agent_registry", "agent_messages", "agent_roster", "agent_graph", "agent_analytics", "tools"), group="intelligence"),
    NavPage("research", "Research Laboratory", ("research_lab", "research_sources", "research_reports"), group="science"),
    NavPage("knowledge", "Knowledge & Memory", ("memory", "documents", "knowledge_graph", "consolidation", "embeddings"), group="intelligence"),
    NavPage("learning", "Continuous Learning", ("learning_sched", "learning_validation", "learning_reports", "eval_bench"), group="intelligence"),
    NavPage("self-improvement", "Self-Improvement", ("evo_pipeline", "evo_release", "training"), group="intelligence"),
    NavPage("models", "Model Centre", ("gateway_providers", "gateway_routing", "hf_integration")),
    NavPage("experiments", "Experiment Studio", ("experiments", "discovery"), group="science"),
    NavPage("simulator", "Reality Simulator", ("sim_core", "sim_domains"), group="science"),
    NavPage("innovation", "Innovation Lab", ("innovation", "sandbox"), group="science"),
    NavPage("quantum", "Quantum Laboratory", ("quantum", "quantum_providers"), group="science"),
    NavPage("cognitive", "Cognitive Research", ("cognitive",), group="science"),
    NavPage("robotics", "Robotics Integration", ("robotics",), group="science"),
    NavPage("security", "Security Centre", ("security", "audit", "rbac", "rls", "core_auth"), group="platform"),
    NavPage("analytics", "Analytics", ("system", "telemetry", "budgets"), group="platform"),
    NavPage("task-history", "Task History", ("tasks",), group="platform"),
    NavPage("settings", "Settings", ("system", "compute", "integrations", "notifications", "backups", "object_storage", "core_auth"), group="platform"),
)
NAV_SLUGS: tuple[str, ...] = tuple(p.slug for p in NAV_PAGES)

# Badge vocabulary. key -> (label, tone, meaning). tone in {neutral, info, caution, danger}. `caution` uses the `warm` token.
BADGES: dict[str, tuple[str, str, str]] = {
    "simulated": ("Simulated", "caution", "Produced by a stand-in (deterministic fallback model, simulator, stub). Not real-world or real-model evidence."),
    "simulation": ("Simulation", "caution", "A computed model of a system (physics, quantum, robot). Results describe the model, not reality."),
    "unverified": ("Unverified", "caution", "Implemented but never exercised against the real external system."),
    "unavailable": ("Unavailable", "danger", "Dependency missing or unreachable here (no GPU, docker, hardware, credentials, network)."),
    "not_configured": ("Not configured", "neutral", "Needs credentials or a URL that are not set."),
    "experimental": ("Experimental", "caution", "Research-grade; no production claims."),
    "non_neural": ("Non-neural", "neutral", "Local hashing/lexical method, not a learned neural model."),
    "aurora_generated": ("AURORA-generated", "info", "Produced by an AURORA agent/model; not a published or verified finding."),
    "published": ("Published", "info", "Claimed in a published source; not independently verified by AURORA."),
    "verified": ("Verified", "info", "Independently confirmed with recorded evidence."),
    "expert_attested": ("Expert-attested", "info", "Entered by a human expert; credentials are self-declared and unverified."),
    "approval_required": ("Approval required", "caution", "Needs a bound, single-use human approval."),
    "unexecuted": ("Unexecuted", "caution", "Written but never run in this environment (e.g. Postgres RLS SQL)."),
    "demo_scale": ("Demonstration scale", "neutral", "Real computation on a deliberately small problem."),
}
