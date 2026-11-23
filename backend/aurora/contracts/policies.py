"""Default security policies for Phase 2-9 actions (merged into security.service.BUILTIN_POLICIES; seeded lazily per tenant).

The policy engine is default-DENY (no matching policy -> deny) and `task.run.*` falls back to require_approval, so every
action family a new module uses MUST appear here. Most specific pattern wins (more literal characters), ties go to the
most restrictive decision. RBAC permissions are checked separately and always also required. `locked=True` policies
cannot be loosened or disabled through the API (the evolution/robotics/network kill-switches stay deny/approval).

Action naming rule for builders: `<family>.<verb>[.<qualifier>]`, lowercase, regex ^[a-z0-9_][a-z0-9_.:\\-]{0,159}$.
Task kinds are authorised as `task.run.<kind>`; tools as `tool.invoke.<name>` (the tool must ALSO be registered in
`security.service.tool_allowlist` -- unknown tools are denied whatever the policies say; HIGH+ allowlisted tools force approval).
"""

from __future__ import annotations

from .common import RiskLevel
from .security import Decision

L, M, H, C = RiskLevel.low, RiskLevel.medium, RiskLevel.high, RiskLevel.critical
ALLOW, APPROVE, DENY = Decision.allow, Decision.require_approval, Decision.deny

# (name, action_pattern, risk, decision, locked, description)
EXT_BUILTIN_POLICIES: tuple[tuple[str, str, RiskLevel, Decision, bool, str], ...] = (
    # ---- task kinds (the contract names: agent.workflow, documents.ingest, embeddings.reembed, consolidation.run,
    #      knowledge_graph.extract, learning.*, eval.run, evo.*, training.run, experiments.run, discovery.run,
    #      simulation.run, quantum.run, backups.create, research.*, cognitive.*)
    ("task-agent", "task.run.agent.*", M, ALLOW, False, "Agent workflows (bounded, budgeted, STOP-checked)"),
    ("task-documents", "task.run.documents.*", L, ALLOW, False, "Document ingestion"),
    ("task-embeddings", "task.run.embeddings.*", M, ALLOW, False, "Re-embedding jobs"),
    ("task-consolidation", "task.run.consolidation.*", M, ALLOW, False, "Memory consolidation (dry-run by default)"),
    ("task-knowledge-graph", "task.run.knowledge_graph.*", L, ALLOW, False, "Knowledge graph extraction"),
    ("task-learning", "task.run.learning.*", M, ALLOW, False, "Scheduled learning workflows"),
    ("task-eval", "task.run.eval.*", M, ALLOW, False, "Benchmark runs"),
    ("task-evo", "task.run.evo.*", M, ALLOW, False, "Improvement-pipeline scans/experiments/monitoring (never deploy)"),
    ("task-training", "task.run.training.*", M, ALLOW, False, "Demonstration-scale training"),
    ("task-experiments", "task.run.experiments.*", M, ALLOW, False, "Experiment runs"),
    ("task-discovery", "task.run.discovery.*", M, ALLOW, False, "Discovery lifecycle (human review gates)"),
    ("task-simulation", "task.run.simulation.*", L, ALLOW, False, "Simulation runs"),
    ("task-quantum", "task.run.quantum.*", L, ALLOW, False, "Quantum simulator jobs"),
    ("task-backups", "task.run.backups.*", M, ALLOW, False, "Backup creation/verification"),
    ("task-research", "task.run.research.*", L, ALLOW, False, "Research report generation"),
    ("task-cognitive", "task.run.cognitive.*", L, ALLOW, False, "Calibration/assessment jobs"),
    # ---- sandbox: action = sandbox.run.<purpose>; purpose in {manual, eval, innovation, evolution, training}
    ("sandbox-run-eval", "sandbox.run.eval", M, ALLOW, False, "Benchmark coding items (bundled datasets; static analysis first)"),
    ("sandbox-run-other", "sandbox.run.*", H, APPROVE, False, "Executing code in the sandbox needs bound approval"),
    ("sandbox-container-only", "sandbox.strict.*", H, APPROVE, False, "Strict-isolation runs"),
    # ---- external network (each also needs the host on the relevant egress allowlist; SSRF guard always applies)
    ("net-research", "network.external.research.*", M, ALLOW, False, "Allowlisted scholarly APIs (arXiv, Crossref, OpenAlex, PubMed)"),
    ("net-hf-metadata", "network.external.hf.metadata", M, ALLOW, False, "Hugging Face Hub metadata (read-only)"),
    ("net-webhook", "network.external.webhook", M, ALLOW, False, "Admin-configured, SSRF-guarded, HMAC-signed webhooks"),
    ("hf-download-plan", "hf.download.plan", M, ALLOW, False, "Create a download PLAN (no bytes are fetched)"),
    ("hf-download-deny", "hf.download", C, DENY, True, "Model downloads are not executed by AURORA"),
    # ---- resource families (RBAC is the primary gate; these make default-deny explicit)
    ("agents-family", "agents.*", M, ALLOW, False, "Agent definitions/runs"),
    ("tools-family", "tools.*", M, ALLOW, False, "Tool registry/allowlist management"),
    ("collab-family", "collab.*", M, ALLOW, False, "Proposals, feedback, expert input, review"),
    ("research-family", "research.*", L, ALLOW, False, "Research lab records"),
    ("knowledge-family", "knowledge.*", L, ALLOW, False, "Knowledge graph"),
    ("documents-family", "documents.*", L, ALLOW, False, "Document records"),
    ("embeddings-family", "embeddings.*", M, ALLOW, False, "Embedding providers/stats"),
    ("consolidation-family", "consolidation.*", M, ALLOW, False, "Consolidation decisions"),
    ("consolidation-purge", "consolidation.purge", H, APPROVE, False, "Purging memory records"),
    ("learning-family", "learning.*", M, ALLOW, False, "Learning jobs/validation/reports"),
    ("eval-family", "eval.*", M, ALLOW, False, "Evaluation suites/runs/baselines"),
    ("experiments-family", "experiments.*", M, ALLOW, False, "Experiments"),
    ("discovery-family", "discovery.*", M, ALLOW, False, "Discovery projects/gates"),
    ("simulation-family", "simulation.*", L, ALLOW, False, "Scenarios/runs"),
    ("quantum-family", "quantum.*", L, ALLOW, False, "Quantum circuits/jobs/demos"),
    ("cognitive-family", "cognitive.*", L, ALLOW, False, "Cognitive analyses"),
    ("innovation-family", "innovation.*", M, ALLOW, False, "Idea lifecycle (non-release)"),
    ("innovation-release", "innovation.release", H, APPROVE, True, "Human-approved release RECORD; deploys nothing"),
    ("storage-family", "storage.*", M, ALLOW, False, "Object storage"),
    ("notifications-family", "notifications.*", L, ALLOW, False, "Notification preferences/webhook records"),
    ("auth-ext-family", "auth.*", M, ALLOW, False, "MFA/session/reset administration (core_auth gates itself)"),
    # ---- training / evolution / release (separation of duties is enforced by the services on top of these)
    ("training-family", "training.*", M, ALLOW, False, "Datasets/jobs/registry"),
    ("training-promote", "training.promote", H, APPROVE, True, "Registry `active` pointer / rollback"),
    ("evolution-family", "evolution.*", M, ALLOW, False, "Observations/proposals/reviews"),
    ("evolution-approve", "evolution.approve", H, APPROVE, True, "Approve an improvement proposal"),
    ("evolution-release", "evolution.release", H, APPROVE, True, "Start a staged config release"),
    ("evolution-rollback", "evolution.rollback", M, ALLOW, False, "Rollback is always permitted (safety-increasing)"),
    ("evolution-self-modify", "evolution.modify_security", C, DENY, True, "Security policy/permission/approval config is never modifiable"),
    # ---- robotics / backups
    ("robotics-read", "robotics.manage", M, ALLOW, False, "Devices/profiles"),
    ("robotics-actuate", "robotics.actuate", H, APPROVE, True, "EVERY actuation command is HIGH risk and needs a bound approval"),
    ("backup-create", "backup.create", M, ALLOW, False, "Create/verify backups"),
    ("backup-restore", "backup.restore", H, APPROVE, True, "Restore (in-place also needs STOP engaged)"),
    ("backup-delete", "backup.delete", H, APPROVE, False, "Delete backups / apply retention"),
)
