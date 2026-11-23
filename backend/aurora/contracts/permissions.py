"""Phase 2-9 permission catalogue + default role grants (single source of truth, merged into contracts.rbac).

Naming: `<area>:<verb>`. Rules:
* Approval is ALWAYS a separate permission from proposing/requesting (`evolution:approve` vs `evolution:propose`,
  `innovation:approve` vs `innovation:write`, `robotics:actuate` vs `robotics:manage`, `backups:restore` vs `backups:create`).
* No built-in role other than the wildcard `owner` and the catalogue-wide `admin` holds both sides of such a pair, and
  services additionally enforce requester != approver regardless of role (separation of duties).
* `rbac_ext` seeds/validates this catalogue; every `Route.perm` in routes*.py must exist here or in rbac.PERMISSIONS.
"""

from __future__ import annotations

EXT_PERMISSIONS: dict[str, str] = {
    "intelligence:execute": "Execute registered intelligence modules (guarded; still subject to policy/budget/STOP)",
    # agents
    "agents:read": "View agent definitions, runs, messages, analytics",
    "agents:manage": "Create/edit/enable/disable agent definitions, scopes and collaboration rules",
    "agents:run": "Start agent runs and supervisor workflows",
    # tools
    "tools:read": "View tool registry, allowlists and execution log",
    "tools:manage": "Edit tool settings and per-agent allowlists",
    "tools:execute": "Execute tools directly (each execution still passes policy/approval)",
    # collaboration
    "collab:read": "View collaboration modes, proposals, feedback, review queue",
    "collab:write": "Create proposals, give feedback, submit expert knowledge",
    "collab:review": "Decide proposals and resolve review-queue items",
    # research
    "research:read": "View research projects, papers, hypotheses, reports, source status",
    "research:write": "Create/edit research projects, papers, notes, hypotheses",
    "research:source": "Query external research sources (arXiv, Crossref, OpenAlex, PubMed)",
    "research:report": "Generate and export research reports",
    # knowledge / documents / embeddings / consolidation
    "knowledge:read": "View the knowledge graph",
    "knowledge:write": "Create/edit/extract graph entities and relationships",
    "documents:read": "Search and read ingested documents",
    "documents:write": "Ingest and delete documents",
    "embeddings:read": "View embedding providers/stats; embed and rerank text",
    "embeddings:manage": "Start re-embedding jobs",
    "consolidation:read": "View duplicates, contradictions, poisoning review queue, runs",
    "consolidation:manage": "Run consolidation, resolve duplicates/contradictions, decide poisoning reviews",
    # learning / evaluation
    "learning:read": "View learning jobs, runs, validation results and reports",
    "learning:manage": "Create/edit/pause/resume learning jobs and validation policy",
    "learning:run": "Run a learning job now; generate learning reports",
    "learning:review": "Submit knowledge candidates for validation",
    "eval:read": "View benchmark suites, runs, baselines",
    "eval:run": "Run benchmarks and regression gates",
    "eval:manage": "Create baselines and reload suites",
    # evolution / training
    "evolution:read": "View observations, proposals, evidence, releases",
    "evolution:propose": "Scan for observations and create/advance improvement proposals",
    "evolution:review": "Record security reviews on improvement proposals",
    "evolution:approve": "Approve an improvement proposal (never your own)",
    "evolution:release": "Start a staged release of an approved config-level candidate",
    "evolution:rollback": "Roll back a release",
    "training:read": "View datasets, training jobs, model registry",
    "training:run": "Create datasets and run training jobs (demonstration scale)",
    "training:manage": "Change model stages, run regression tests, roll back registry versions",
    # experiments / discovery
    "experiments:read": "View experiments, runs, datasets, progress",
    "experiments:write": "Create/edit experiments and datasets",
    "experiments:run": "Run and reproduce experiments; complete them",
    "discovery:read": "View discovery projects",
    "discovery:run": "Start discovery projects",
    "discovery:review": "Decide discovery review gates",
    # simulation / sandbox / innovation
    "sim:read": "View simulation domains, scenarios, runs",
    "sim:run": "Create scenarios and run simulations",
    "sim:manage": "Delete scenarios/runs",
    "sandbox:read": "View sandbox runs, logs, capabilities",
    "sandbox:run": "Execute code in the sandbox (high risk; policy-gated)",
    "sandbox:manage": "Delete sandbox runs/artifacts",
    "innovation:read": "View innovation ideas and artifacts",
    "innovation:write": "Create ideas/artifacts, advance non-review stages, run prototypes",
    "innovation:approve": "Human review decision for release (never your own idea)",
    # quantum / cognitive / robotics
    "quantum:read": "View quantum capabilities, circuits, jobs, providers",
    "quantum:run": "Create circuits and run simulator jobs / demos",
    "quantum:manage": "Delete circuits/jobs",
    "cognitive:read": "View self-assessment, calibration, error recognition, research registry",
    "cognitive:run": "Run uncertainty/knowledge-limit/trace-summary analyses; add registry entries",
    "robotics:read": "View robotics adapters, devices, profiles, command log",
    "robotics:manage": "Create devices and profiles",
    "robotics:actuate": "Issue actuation commands (always HIGH risk; bound approval required)",
    # platform
    "storage:read": "View object storage status and objects",
    "storage:manage": "Write/delete objects, verify checksums",
    "backups:read": "View backups",
    "backups:create": "Create and verify backups",
    "backups:restore": "Restore from a backup (scratch or in-place with approval)",
    "backups:manage": "Delete backups and change retention",
    "notifications:manage": "Manage notification webhooks",
    "hf:read": "Search Hugging Face model metadata",
    "hf:manage": "Create download plans; check endpoints",
}

# Reads a plain `viewer` must NOT get (logs, raw content, infrastructure, operational detail).
VIEWER_EXCLUDED_READS: frozenset[str] = frozenset({
    "backups:read", "sandbox:read", "tools:read", "storage:read", "documents:read", "collab:read", "robotics:read",
    "evolution:read", "training:read", "learning:read",
})

ANALYST_EXTRA: frozenset[str] = frozenset({
    "intelligence:execute", "agents:run", "tools:execute", "collab:write", "research:write", "research:source",
    "research:report", "knowledge:write", "documents:write", "experiments:write", "experiments:run", "sim:run",
    "quantum:run", "cognitive:run", "innovation:write", "evolution:propose", "learning:review", "embeddings:read",
})

OPERATOR_EXTRA: frozenset[str] = frozenset({
    "agents:manage", "tools:manage", "collab:review", "embeddings:manage", "consolidation:manage", "learning:manage",
    "learning:run", "eval:run", "eval:manage", "evolution:review", "evolution:rollback", "training:run",
    "training:manage", "discovery:run", "discovery:review", "sim:manage", "sandbox:run", "storage:manage",
    "backups:create", "hf:manage", "notifications:manage", "quantum:manage", "robotics:manage",
})

# Deliberately NOT granted to analyst/operator (only admin = all catalogued permissions, and owner = '*'):
APPROVER_ONLY: frozenset[str] = frozenset({
    "evolution:approve", "evolution:release", "innovation:approve", "robotics:actuate", "backups:restore",
    "backups:manage", "sandbox:manage",
})

# Pairs (proposer-side, approver-side). No non-wildcard role may hold both members of a pair.
SEPARATED_PAIRS: tuple[tuple[str, str], ...] = (
    ("evolution:propose", "evolution:approve"),
    ("evolution:propose", "evolution:release"),
    ("innovation:write", "innovation:approve"),
    ("robotics:manage", "robotics:actuate"),
    ("backups:create", "backups:restore"),
)
