"""Phase 2 route tables: agent_registry, agent_messages, agent_roster, agent_graph, agent_analytics, tools, collab.

Router note (all route files): declare STATIC paths before parametrised ones in the FastAPI router (e.g. `/agents/templates`
before `/agents/{id}`), otherwise the parametrised route captures the static segment.
"""

from __future__ import annotations

from . import agent_analytics as aa
from . import agent_graph as ag
from . import agent_messages as am
from . import agent_registry as ar
from . import agent_roster as ro
from . import collab as co
from . import tools as tl
from .common import Page
from .routes_base import R, Route

ROUTES: tuple[Route, ...] = (
    # ---- tools ---------------------------------------------------------------------------------------------
    R("tools", "GET", "/tools", "Tool registry (built-ins + plugin tools)", perm="tools:read", resp=list[tl.ToolOut]),
    R("tools", "GET", "/tools/allowlists", "All per-agent allowlists (default deny)", perm="tools:read", resp=list[tl.AllowlistOut]),
    R("tools", "GET", "/tools/allowlists/{agent_key}", "One agent's allowlist", perm="tools:read", resp=tl.AllowlistOut),
    R("tools", "PUT", "/tools/allowlists/{agent_key}", "Replace an agent's allowlist (unknown tools rejected; audited)", perm="tools:manage", req=tl.AllowlistIn, resp=tl.AllowlistOut),
    R("tools", "GET", "/tools/executions", "Execution log (newest first)", perm="tools:read", resp=Page[tl.ToolExecutionOut], query="limit,cursor,tool,status,agent_key,run_id"),
    R("tools", "GET", "/tools/executions/{id}", "One execution", perm="tools:read", resp=tl.ToolExecutionOut),
    R("tools", "PATCH", "/tools/{name}", "Enable/disable, set timeout (cannot lower risk or remove approval)", perm="tools:manage", req=tl.ToolUpdate, resp=tl.ToolOut),
    R("tools", "POST", "/tools/{name}/execute", "Execute a tool through the gateway (policy, approval, scan, log). 409 approval_required when needed", perm="tools:execute", req=tl.ToolExecuteIn, resp=tl.ToolResult),
    # ---- collab --------------------------------------------------------------------------------------------
    R("collab", "GET", "/collab/modes", "The five collaboration modes", perm="collab:read", resp=list[co.ModeOut]),
    R("collab", "GET", "/collab/settings", "Default + per-domain mode", perm="collab:read", resp=co.CollabSettingsOut),
    R("collab", "PUT", "/collab/settings", "Set modes (audited; cannot loosen security policy)", perm="collab:review", req=co.CollabSettingsIn, resp=co.CollabSettingsOut),
    R("collab", "POST", "/collab/proposals", "Create a proposal; mode enforced via security policy/approval", perm="collab:write", req=co.ProposalCreate, resp=co.ProposalOut, status=201, idem=True),
    R("collab", "GET", "/collab/proposals", "List proposals", perm="collab:read", resp=Page[co.ProposalOut], query="limit,cursor,status,mode,domain"),
    R("collab", "GET", "/collab/proposals/{id}", "Get proposal", perm="collab:read", resp=co.ProposalOut),
    R("collab", "POST", "/collab/proposals/{id}/decision", "Human decision (approver != proposer)", perm="collab:review", req=co.ProposalDecisionIn, resp=co.ProposalOut),
    R("collab", "POST", "/collab/proposals/{id}/execute", "Execute an approved proposal (consumes the bound approval once)", perm="collab:write", resp=co.ProposalOut),
    R("collab", "POST", "/collab/feedback", "Human feedback on an output (feeds calibration when correctness set)", perm="collab:write", req=co.FeedbackIn, resp=co.FeedbackOut, status=201),
    R("collab", "GET", "/collab/feedback", "List feedback", perm="collab:read", resp=Page[co.FeedbackOut], query="limit,cursor,target_type,target_id"),
    R("collab", "POST", "/collab/expert-knowledge", "Expert input -> memory as `expert_attested` (guarded, labelled, never source-verified)", perm="collab:write", req=co.ExpertInputIn, resp=co.ExpertInputOut, status=201),
    R("collab", "GET", "/collab/review-queue", "Research/knowledge review queue", perm="collab:read", resp=Page[co.ReviewItemOut], query="limit,cursor,status,kind"),
    R("collab", "POST", "/collab/review-queue/{id}/resolve", "Resolve a review item (resolver != requester)", perm="collab:review", req=co.ReviewResolveIn, resp=co.ReviewItemOut),
    # ---- agent_registry ------------------------------------------------------------------------------------
    R("agent_registry", "GET", "/agents", "List agent definitions", perm="agents:read", resp=Page[ar.AgentOut], query="limit,cursor,status,q"),
    R("agent_registry", "POST", "/agents", "Create agent (new unique identity; scopes explicit, validated)", perm="agents:manage", req=ar.AgentCreate, resp=ar.AgentOut, status=201, idem=True),
    R("agent_registry", "GET", "/agents/templates", "Validated agent templates", perm="agents:read", resp=list[ar.AgentTemplateOut]),
    R("agent_registry", "POST", "/agents/templates/{key}/instantiate", "Create an agent from a template", perm="agents:manage", req=ar.InstantiateIn, resp=ar.AgentOut, status=201),
    R("agent_registry", "GET", "/agents/collaboration-rules", "Assembled collaboration rules + static delegation cycles", perm="agents:read", resp=ar.CollaborationRulesOut),
    R("agent_registry", "POST", "/agents/validate", "Dry-run validate a definition", perm="agents:manage", req=ar.AgentCreate, resp=ar.ValidateOut),
    R("agent_registry", "GET", "/agents/{id}", "Get agent", perm="agents:read", resp=ar.AgentOut),
    R("agent_registry", "PATCH", "/agents/{id}", "Edit agent (creates a new immutable version)", perm="agents:manage", req=ar.AgentUpdate, resp=ar.AgentOut),
    R("agent_registry", "GET", "/agents/{id}/versions", "Version history", perm="agents:read", resp=list[ar.AgentVersionOut]),
    R("agent_registry", "POST", "/agents/{id}/enable", "Enable (rejected if delegation cycle would result)", perm="agents:manage", resp=ar.AgentOut),
    R("agent_registry", "POST", "/agents/{id}/disable", "Disable", perm="agents:manage", resp=ar.AgentOut),
    R("agent_registry", "DELETE", "/agents/{id}", "Retire agent (soft; identity never reused)", perm="agents:manage", status=204),
    # ---- agent_messages ------------------------------------------------------------------------------------
    R("agent_messages", "GET", "/agent-runs", "List agent runs", perm="agents:read", resp=Page[am.AgentRunOut], query="limit,cursor,status,agent"),
    R("agent_messages", "GET", "/agent-runs/{id}", "Get run (limits + counters)", perm="agents:read", resp=am.AgentRunOut),
    R("agent_messages", "GET", "/agent-runs/{id}/messages", "Run messages, oldest first", perm="agents:read", resp=Page[am.AgentMessageOut], query="limit,cursor"),
    R("agent_messages", "GET", "/agent-runs/{id}/graph", "Delegation graph incl. rejected cycles", perm="agents:read", resp=am.DelegationGraphOut),
    R("agent_messages", "POST", "/agent-runs/{id}/cancel", "Cancel a run (cooperative)", perm="agents:run", resp=am.AgentRunOut),
    R("agent_messages", "GET", "/agent-runs/{id}/conflicts", "Conflicting-output review items", perm="agents:read", resp=list[am.ConflictOut]),
    R("agent_messages", "POST", "/agent-conflicts/{id}/resolve", "Resolve a conflict (human)", perm="collab:review", req=am.ConflictResolveIn, resp=am.ConflictOut),
    R("agent_messages", "POST", "/agent-messages/validate", "Validate an envelope without sending", perm="agents:read", req=am.AgentMessage, resp=am.ValidateMessageOut),
    # ---- agent_roster --------------------------------------------------------------------------------------
    R("agent_roster", "GET", "/agent-roster", "The 12 roster agents + seeded/enabled state", perm="agents:read", resp=list[ro.RosterEntryOut]),
    R("agent_roster", "POST", "/agent-roster/seed", "Seed roster into the registry (idempotent)", perm="agents:manage", resp=ro.SeedOut),
    R("agent_roster", "POST", "/agent-roster/{key}/invoke", "Invoke one roster agent (single bounded run)", perm="agents:run", req=ro.InvokeIn, resp=ro.InvokeOut),
    # ---- agent_graph ---------------------------------------------------------------------------------------
    R("agent_graph", "POST", "/agent-workflows", "Start supervisor workflow (task kind agent.workflow)", perm="agents:run", req=ag.WorkflowCreate, resp=ag.WorkflowOut, status=201, idem=True),
    R("agent_graph", "GET", "/agent-workflows", "List workflows", perm="agents:read", resp=Page[ag.WorkflowOut], query="limit,cursor,status"),
    R("agent_graph", "GET", "/agent-workflows/{id}", "Get workflow", perm="agents:read", resp=ag.WorkflowOut),
    R("agent_graph", "GET", "/agent-workflows/{id}/checkpoints", "Persisted checkpoints", perm="agents:read", resp=list[ag.CheckpointOut]),
    R("agent_graph", "POST", "/agent-workflows/{id}/resume", "Resume past a human-approval interrupt (bound approval)", perm="agents:run", req=ag.WorkflowResumeIn, resp=ag.WorkflowOut),
    R("agent_graph", "POST", "/agent-workflows/{id}/cancel", "Cancel workflow", perm="agents:run", resp=ag.WorkflowOut),
    # ---- agent_analytics -----------------------------------------------------------------------------------
    R("agent_analytics", "GET", "/agent-analytics/agents", "Per-agent metrics from real executions (empty when none)", perm="agents:read", resp=aa.AgentStatsList, query="since,until"),
    R("agent_analytics", "GET", "/agent-analytics/agents/{key}", "One agent's metrics", perm="agents:read", resp=aa.AgentStatsOut, query="since,until"),
    R("agent_analytics", "POST", "/agent-analytics/compare", "Compare agents", perm="agents:read", req=aa.CompareIn, resp=aa.CompareOut),
)
