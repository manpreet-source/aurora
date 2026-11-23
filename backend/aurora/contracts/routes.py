"""Machine-readable route table (single source of truth). docs/CONTRACT.md section 6 is generated from it by
scripts/gen_contract_routes.py; tests/test_contract_conformance.py checks the running app against it.

All paths are relative to the /api/v1 prefix. `public=True` means no auth; `perm=None` and not public means any authenticated user.
Mutating cookie-authenticated requests need X-CSRF-Token. `idem=True` honours Idempotency-Key.
"""

from __future__ import annotations

from . import audit as au
from . import auth as a
from . import budgets as b
from . import compute as c
from . import conversations as cv
from . import gateway as g
from . import integrations as ig
from . import memory as m
from . import observability as ob
from . import rbac as r
from . import security as s
from . import system as sy
from . import tasks as t
from .common import Ok, Page
from .intelligence import IntelligenceModuleOut
from .routes_base import R, Route
from .routes_p2_agents import ROUTES as P2_ROUTES
from .routes_p3_knowledge import ROUTES as P3_ROUTES
from .routes_p4_learning import ROUTES as P4_ROUTES
from .routes_p5_p6 import ROUTES as P56_ROUTES
from .routes_p7_p8 import ROUTES as P78_ROUTES
from .routes_p9_platform import ROUTES as P9_ROUTES

CORE_ROUTES: tuple[Route, ...] = (
    # ---- core_auth -------------------------------------------------------------------------------------------
    R("core_auth", "POST", "/auth/register", "Create tenant + owner (if allow_registration)", req=a.RegisterIn, resp=a.SessionOut, status=201, public=True),
    R("core_auth", "POST", "/auth/login", "Login; sets httpOnly cookies", req=a.LoginIn, resp=a.SessionOut, public=True),
    R("core_auth", "POST", "/auth/refresh", "Rotate refresh token (cookie), new access cookie", resp=a.SessionOut, public=True),
    R("core_auth", "POST", "/auth/logout", "Revoke session, clear cookies", status=204, public=True),
    R("core_auth", "GET", "/auth/me", "Current identity + permissions", resp=a.MeOut),
    R("core_auth", "POST", "/auth/password", "Change own password (revokes other sessions)", req=a.PasswordChangeIn, status=204),
    R("core_auth", "GET", "/users", "List users", perm="users:read", resp=Page[a.UserOut], query="limit,cursor,q"),
    R("core_auth", "POST", "/users", "Create user in tenant", perm="users:manage", req=a.UserCreate, resp=a.UserOut, status=201, idem=True),
    R("core_auth", "GET", "/users/{id}", "Get user", perm="users:read", resp=a.UserOut),
    R("core_auth", "PATCH", "/users/{id}", "Update/deactivate user", perm="users:manage", req=a.UserUpdate, resp=a.UserOut),
    # ---- rbac ------------------------------------------------------------------------------------------------
    R("rbac", "GET", "/rbac/permissions", "Permission catalogue", perm="rbac:read", resp=list[r.PermissionOut]),
    R("rbac", "GET", "/rbac/roles", "Built-in + custom roles", perm="rbac:read", resp=list[r.RoleOut]),
    R("rbac", "POST", "/rbac/roles", "Create custom role", perm="rbac:manage", req=r.RoleCreate, resp=r.RoleOut, status=201),
    R("rbac", "PATCH", "/rbac/roles/{id}", "Edit custom role", perm="rbac:manage", req=r.RoleUpdate, resp=r.RoleOut),
    R("rbac", "DELETE", "/rbac/roles/{id}", "Delete custom role (not in use)", perm="rbac:manage", status=204),
    R("rbac", "GET", "/rbac/users/{user_id}/roles", "User roles", perm="rbac:read", resp=r.UserRolesOut),
    R("rbac", "PUT", "/rbac/users/{user_id}/roles", "Replace user roles (cannot remove last owner)", perm="rbac:manage", req=r.UserRolesIn, resp=r.UserRolesOut),
    # ---- audit -----------------------------------------------------------------------------------------------
    R("audit", "GET", "/audit/events", "Query audit log (newest first)", perm="audit:read", resp=Page[au.AuditEventOut], query="limit,cursor,actor_id,action,resource_type,resource_id,outcome,since,until"),
    R("audit", "GET", "/audit/verify", "Verify the tenant hash chain", perm="audit:read", resp=au.AuditVerifyOut),
    # ---- observability ---------------------------------------------------------------------------------------
    R("observability", "GET", "/health/live", "Liveness", resp=ob.LiveOut, public=True),
    R("observability", "GET", "/health/ready", "Readiness with dependency checks", resp=ob.ReadyOut, public=True),
    R("observability", "GET", "/health/modules", "Loaded/skipped backend modules", perm="observability:read", resp=list[ob.ModuleHealthOut]),
    R("observability", "GET", "/metrics", "Prometheus text exposition (text/plain)", perm="observability:read"),
    # ---- security --------------------------------------------------------------------------------------------
    R("security", "GET", "/security/overview", "Security summary", perm="security:read", resp=s.SecurityOverview),
    R("security", "GET", "/security/policies", "List policies", perm="security:read", resp=list[s.PolicyOut]),
    R("security", "POST", "/security/policies", "Create policy", perm="security:manage", req=s.PolicyCreate, resp=s.PolicyOut, status=201),
    R("security", "PATCH", "/security/policies/{id}", "Edit policy", perm="security:manage", req=s.PolicyUpdate, resp=s.PolicyOut),
    R("security", "POST", "/security/evaluate", "Evaluate an action against policy (creates approval if needed); per-process limit 120/min per tenant+user, 429 rate_limited", perm="security:read", req=s.EvaluateIn, resp=s.DecisionOut),
    R("security", "GET", "/security/approvals", "List approvals", perm="security:read", resp=Page[s.ApprovalOut], query="limit,cursor,status"),
    R("security", "GET", "/security/approvals/{id}", "Get approval", perm="security:read", resp=s.ApprovalOut),
    R("security", "POST", "/security/approvals/{id}/decide", "Approve/reject (requester cannot self-approve high+)", perm="security:approve", req=s.ApprovalDecisionIn, resp=s.ApprovalOut),
    R("security", "GET", "/security/stop", "STOP state", perm="security:read", resp=s.StopStateOut),
    R("security", "POST", "/security/stop", "Engage STOP", perm="security:stop", req=s.StopIn, resp=s.StopStateOut),
    R("security", "POST", "/security/stop/release", "Release STOP", perm="security:stop", resp=s.StopStateOut),
    R("security", "POST", "/security/scan", "Injection scan of text; per-process limit 60/min per tenant+user, 429 rate_limited", perm="security:read", req=s.ScanIn, resp=s.ScanOut),
    R("security", "GET", "/security/findings", "Recorded scan findings", perm="security:read", resp=Page[s.FindingRecordOut], query="limit,cursor,verdict"),
    # ---- budgets ---------------------------------------------------------------------------------------------
    R("budgets", "GET", "/budgets", "List budgets with usage", perm="budgets:read", resp=list[b.BudgetOut]),
    R("budgets", "POST", "/budgets", "Create budget", perm="budgets:manage", req=b.BudgetCreate, resp=b.BudgetOut, status=201),
    R("budgets", "PATCH", "/budgets/{id}", "Edit budget", perm="budgets:manage", req=b.BudgetUpdate, resp=b.BudgetOut),
    R("budgets", "DELETE", "/budgets/{id}", "Delete budget", perm="budgets:manage", status=204),
    R("budgets", "POST", "/budgets/check", "Dry-run budget check", perm="budgets:read", req=b.BudgetCheckIn, resp=b.BudgetCheckOut),
    # ---- gateway_providers -----------------------------------------------------------------------------------
    R("gateway_providers", "GET", "/providers", "List providers (no secrets)", perm="providers:read", resp=list[g.ProviderOut]),
    R("gateway_providers", "POST", "/providers", "Create provider", perm="providers:manage", req=g.ProviderCreate, resp=g.ProviderOut, status=201, idem=True),
    R("gateway_providers", "GET", "/providers/{id}", "Get provider", perm="providers:read", resp=g.ProviderOut),
    R("gateway_providers", "PATCH", "/providers/{id}", "Update provider", perm="providers:manage", req=g.ProviderUpdate, resp=g.ProviderOut),
    R("gateway_providers", "DELETE", "/providers/{id}", "Delete provider (not the local fallback)", perm="providers:manage", status=204),
    R("gateway_providers", "POST", "/providers/{id}/test", "Live connectivity test", perm="providers:manage", resp=g.ProviderTestOut),
    # ---- gateway_routing -------------------------------------------------------------------------------------
    R("gateway_routing", "GET", "/models", "Model registry", perm="models:read", resp=list[g.ModelOut], query="provider_id,enabled,capability"),
    R("gateway_routing", "POST", "/models", "Register model manually", perm="models:manage", req=g.ModelCreate, resp=g.ModelOut, status=201),
    R("gateway_routing", "PATCH", "/models/{id}", "Edit model", perm="models:manage", req=g.ModelUpdate, resp=g.ModelOut),
    R("gateway_routing", "DELETE", "/models/{id}", "Remove model", perm="models:manage", status=204),
    R("gateway_routing", "POST", "/models/{id}/test", "Non-spending connectivity test of one model (additive)", perm="models:manage", resp=g.ProviderTestOut),
    R("gateway_routing", "POST", "/models/discover", "Discover models from all enabled providers", perm="models:manage", resp=g.DiscoveryOut),
    R("gateway_routing", "GET", "/routing/policy", "Routing policy", perm="models:read", resp=g.RoutingPolicyOut),
    R("gateway_routing", "PUT", "/routing/policy", "Update routing policy", perm="models:manage", req=g.RoutingPolicyUpdate, resp=g.RoutingPolicyOut),
    R("gateway_routing", "POST", "/routing/resolve", "Explain which model would serve a request", perm="models:read", req=g.ResolveIn, resp=g.RouteDecision),
    R("gateway_routing", "GET", "/routing/circuits", "Circuit breaker states", perm="models:read", resp=list[g.CircuitOut]),
    R("gateway_routing", "GET", "/usage/summary", "Usage aggregates", perm="budgets:read", resp=g.UsageSummary, query="since,until,group_by=model|provider|day|none"),
    R("gateway_routing", "GET", "/usage/timeseries", "Daily usage points", perm="budgets:read", resp=list[sy.UsagePoint], query="days=1..90"),
    # ---- conversations ---------------------------------------------------------------------------------------
    R("conversations", "GET", "/conversations", "List own conversations", perm="chat:use", resp=Page[cv.ConversationOut], query="limit,cursor,archived,pinned,q(title)"),
    R("conversations", "POST", "/conversations", "Create conversation", perm="chat:use", req=cv.ConversationCreate, resp=cv.ConversationOut, status=201, idem=True),
    R("conversations", "GET", "/conversations/search", "Full-text search messages (own)", perm="chat:use", resp=Page[cv.SearchHit], query="q (required),limit,cursor"),
    R("conversations", "GET", "/conversations/{id}", "Get conversation", perm="chat:use", resp=cv.ConversationOut),
    R("conversations", "PATCH", "/conversations/{id}", "Rename/pin/archive", perm="chat:use", req=cv.ConversationUpdate, resp=cv.ConversationOut),
    R("conversations", "DELETE", "/conversations/{id}", "Soft delete", perm="chat:use", status=204),
    R("conversations", "GET", "/conversations/{id}/messages", "Messages, oldest first", perm="chat:use", resp=Page[cv.MessageOut], query="limit,cursor (cursor pages forward in time)"),
    # ---- chat_stream -----------------------------------------------------------------------------------------
    R("chat_stream", "POST", "/chat/stream", "Send message, stream assistant reply (SSE)", perm="chat:use", req=cv.ChatStreamIn, sse=True),
    R("chat_stream", "POST", "/chat/stop", "Stop an in-flight generation", perm="chat:use", req=cv.ChatStopIn, resp=cv.ChatStopOut),
    R("chat_stream", "POST", "/chat/messages/{id}/retry", "Regenerate an assistant message (SSE)", perm="chat:use", sse=True),
    R("chat_stream", "POST", "/chat/messages/{id}/feedback", "Thumbs up/down + comment", perm="chat:use", req=cv.FeedbackIn, resp=cv.FeedbackOut),
    R("chat_stream", "GET", "/chat/conversations/{id}/export", "Export conversation (attachment)", perm="chat:use", query="format=json|markdown"),
    # ---- uploads ---------------------------------------------------------------------------------------------
    R("uploads", "POST", "/uploads", "Multipart upload (fields: file, purpose?)", perm="chat:use", resp=cv.UploadOut, status=201),
    R("uploads", "GET", "/uploads", "List own uploads", perm="chat:use", resp=Page[cv.UploadOut], query="limit,cursor,purpose"),
    R("uploads", "GET", "/uploads/{id}", "Upload metadata", perm="chat:use", resp=cv.UploadOut),
    R("uploads", "GET", "/uploads/{id}/content", "Download (attachment, nosniff)", perm="chat:use"),
    R("uploads", "DELETE", "/uploads/{id}", "Delete upload + file", perm="chat:use", status=204),
    # ---- tasks -----------------------------------------------------------------------------------------------
    R("tasks", "GET", "/tasks/kinds", "Registered task kinds", perm="tasks:read", resp=list[t.TaskKindOut]),
    R("tasks", "GET", "/tasks/stats", "Aggregates", perm="tasks:read", resp=t.TaskStats),
    R("tasks", "POST", "/tasks", "Submit task (202)", perm="tasks:create", req=t.TaskCreate, resp=t.TaskOut, status=202, idem=True),
    R("tasks", "GET", "/tasks", "List tasks", perm="tasks:read", resp=Page[t.TaskOut], query="limit,cursor,status,kind,q"),
    R("tasks", "GET", "/tasks/{id}", "Task + steps", perm="tasks:read", resp=t.TaskDetail),
    R("tasks", "POST", "/tasks/{id}/cancel", "Cancel (cooperative)", perm="tasks:create", resp=t.TaskOut),
    R("tasks", "POST", "/tasks/{id}/resume", "Resume paused/interrupted/failed from checkpoint", perm="tasks:create", resp=t.TaskOut),
    R("tasks", "GET", "/tasks/{id}/events", "Event log", perm="tasks:read", resp=list[t.TaskEventOut], query="after_seq,limit"),
    R("tasks", "GET", "/tasks/{id}/events/stream", "Live events (SSE, Last-Event-ID resume)", perm="tasks:read", sse=True),
    # ---- compute ---------------------------------------------------------------------------------------------
    R("compute", "GET", "/compute/hardware", "Detected hardware", perm="compute:read", resp=c.HardwareOut),
    R("compute", "GET", "/compute/status", "Live utilisation", perm="compute:read", resp=c.ComputeStatusOut),
    R("compute", "GET", "/compute/limits", "Limits", perm="compute:read", resp=c.ComputeLimits),
    R("compute", "PUT", "/compute/limits", "Update limits", perm="compute:manage", req=c.ComputeLimitsUpdate, resp=c.ComputeLimits),
    R("compute", "POST", "/compute/decide", "Local/cloud/queue/deny placement", perm="compute:read", req=c.WorkloadIn, resp=c.PlacementDecision),
    # ---- memory ----------------------------------------------------------------------------------------------
    R("memory", "POST", "/memory/records", "Create record (poisoning guard may quarantine)", perm="memory:write", req=m.MemoryCreate, resp=m.MemoryRecordOut, status=201, idem=True),
    R("memory", "GET", "/memory/records", "List records", perm="memory:read", resp=Page[m.MemoryRecordOut], query="limit,cursor,kind,verification,status,tag,q"),
    R("memory", "GET", "/memory/records/{id}", "Get record", perm="memory:read", resp=m.MemoryRecordOut),
    R("memory", "PATCH", "/memory/records/{id}", "Edit (re-scans content)", perm="memory:write", req=m.MemoryUpdate, resp=m.MemoryRecordOut),
    R("memory", "DELETE", "/memory/records/{id}", "Delete", perm="memory:write", status=204),
    R("memory", "POST", "/memory/records/{id}/verify", "Set verification state", perm="memory:manage", req=m.VerifyIn, resp=m.MemoryRecordOut),
    R("memory", "POST", "/memory/records/{id}/release", "Release from quarantine", perm="memory:manage", resp=m.MemoryRecordOut),
    R("memory", "POST", "/memory/search", "Hybrid retrieval", perm="memory:read", req=m.SearchIn, resp=list[m.SearchHitOut]),
    R("memory", "GET", "/memory/stats", "Counts", perm="memory:read", resp=m.MemoryStats),
    R("memory", "POST", "/memory/purge-expired", "Purge expired records", perm="memory:manage", resp=Ok),
    # ---- integrations ----------------------------------------------------------------------------------------
    R("integrations", "GET", "/integrations", "All integrations with honest status", perm="integrations:read", resp=list[ig.IntegrationOut]),
    R("integrations", "GET", "/integrations/{key}", "One integration", perm="integrations:read", resp=ig.IntegrationOut),
    R("integrations", "POST", "/integrations/{key}/test", "Run live test", perm="integrations:test", resp=ig.IntegrationTestOut),
    # ---- intelligence --------------------------------------------------------------------------------------
    R("intelligence", "GET", "/intelligence/modules", "Registered intelligence modules (empty in Phase 1)", perm="system:read", resp=list[IntelligenceModuleOut]),
    # ---- system ----------------------------------------------------------------------------------------------
    R("system", "GET", "/overview/state", "Dashboard state", perm="system:read", resp=sy.OverviewState),
    R("system", "GET", "/system/modules", "Module registry with maturity", perm="system:read", resp=list[sy.ModuleStatusOut]),
    R("system", "GET", "/system/version", "Version", perm="system:read", resp=sy.VersionOut),
    R("system", "GET", "/system/analytics/query", "Usage/task analytics query (additive; query: dataset,group_by,since,until)", perm="system:read", query="dataset,group_by,since,until"),
    R("system", "GET", "/system/analytics/export", "Analytics export as CSV/JSON (additive; query: dataset,group_by,format,since,until)", perm="system:read", query="dataset,group_by,format,since,until"),
    R("system", "GET", "/settings", "Tenant settings", perm="settings:read", resp=sy.TenantSettings),
    R("system", "PATCH", "/settings", "Update tenant settings", perm="settings:manage", req=sy.SettingsUpdate, resp=sy.TenantSettings),
)


ROUTES: tuple[Route, ...] = CORE_ROUTES + P2_ROUTES + P3_ROUTES + P4_ROUTES + P56_ROUTES + P78_ROUTES + P9_ROUTES


def routes_for(module: str) -> tuple[Route, ...]:
    return tuple(r for r in ROUTES if r.module == module)

