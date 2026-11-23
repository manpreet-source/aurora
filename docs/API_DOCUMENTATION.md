# Aurora API Documentation

Status: reconciled with the code on 2026-11-19. The code in `backend/aurora/contracts/routes.py` is authoritative: **439 routes across 54 modules** (the original Phase 1 contract had 110 routes; the rest are Phase 2-9 modules and Phase 1 module extensions). Sections 4 and 4.1 are the hand-written Phase 1 reference; section 4.2 is **generated from `contracts/routes.py`** (module, method, path, permission, flags, summary, schema names) and covers every route not listed in sections 4/4.1. Request/response field names are not reproduced here; use the OpenAPI spec: `GET /api/v1/openapi.json` (interactive docs at `/docs`, non-production only) or `docs/CONTRACT.md` and `docs/contract.generated.d.ts`.

Labels: **implemented** = route exists, is registered, and has automated tests against SQLite and local stubs. A route being implemented does **not** mean its capability works against a live external service: see the per-module status in `docs/INTELLIGENCE_MODULES.md` (implemented-verified-live / with-stub / interface-only / unavailable). Routes for unavailable dependencies answer 503 `unavailable` or return `availability=unavailable`; they never return fabricated data. Nothing is deployed.

## 1. Basics

| Item | Value |
|---|---|
| Base URL | `http://127.0.0.1:8000/api/v1` (API). The web app (port 3000) proxies `/api/v1/*` so cookies are same-origin. |
| Format | JSON, UTF-8. Datetimes ISO-8601 UTC. IDs are UUID strings. Money is float USD (`cost_usd`), tokens are ints. |
| Tenancy | One tenant per request, taken from the JWT. Clients never send a tenant id. |
| Request bodies | Unknown fields are rejected (`422 validation_error`). Responses may gain fields; clients must ignore unknown ones. |
| Request id | Every response has `X-Request-ID` (inbound header honoured, 64 chars max). |
| Liveness | `GET /healthz` (scaffold) and `GET /api/v1/health/live`. |

## 2. Authentication [implemented]

```mermaid
sequenceDiagram
  participant C as Client
  participant A as API
  C->>A: POST /auth/login {email,password}
  A-->>C: 200 SessionOut + Set-Cookie aurora_access, aurora_refresh, aurora_csrf
  C->>A: POST /chat/stream (cookies + X-CSRF-Token)
  A-->>C: 401 when access token expired
  C->>A: POST /auth/refresh (refresh cookie)
  A-->>C: new access cookie, rotated refresh cookie
  Note over A: Reuse of a rotated refresh token revokes the whole session family
```

* Passwords: Argon2id, minimum 10 characters. Login is constant-time for unknown emails.
* Access token: JWT HS256, 15 min, claims `sub, tid, sid, iss=aurora, iat, exp, jti`. Roles and permissions are not in the token; they are loaded per request (cache 30 s or less), so role changes and deactivation apply immediately.
* Cookies: `aurora_access` (httpOnly), `aurora_refresh` (httpOnly, `Path=/api/v1/auth`, opaque, SHA-256 stored), `aurora_csrf` (readable). `SameSite=Lax`; `Secure` when `AURORA_COOKIE_SECURE`.
* CSRF: cookie-authenticated POST/PUT/PATCH/DELETE must send `X-CSRF-Token` equal to the `aurora_csrf` cookie. Requests using `Authorization: Bearer <access JWT>` are exempt (scripts, tests).
* Registration: `POST /auth/register` only when `AURORA_ALLOW_REGISTRATION=true`; creates a tenant plus an `owner`.
* Login throttling: 5 failures per 15 min per account+IP gives `429 rate_limited` with `Retry-After`. Per-process limiters also apply to `POST /security/scan` (60/min) and `POST /security/evaluate` (120/min) per tenant+user (429 `rate_limited`). Research-source adapters have their own outbound rate limiter. No other route is rate limited; apply general limits at the proxy.
* MFA: optional TOTP (`/auth/mfa/*`; login accepts `mfa_code`; 401 `mfa_required` / `mfa_invalid`) with single-use recovery codes. Password reset (`/auth/password/forgot|reset`) returns 202 always; the token is delivered as an in-app notification only (no email exists). Session listing/revocation and lockout review are available (section 4.2). SSO is not available.

## 3. Conventions

### Errors

Every non-2xx JSON body:

```json
{"error": {"code": "not_found", "message": "Conversation not found", "details": null, "request_id": "9f2c..."}}
```

| Status | Codes |
|---|---|
| 400 | `bad_request` |
| 401 | `unauthorized`, `auth_unavailable` |
| 403 | `forbidden`, `permission_denied`, `policy_denied`, `tenant_mismatch` |
| 404 | `not_found` |
| 409 | `conflict`, `approval_required` (`details.approval_id`), `idempotency_key_reuse` |
| 413 / 415 | `payload_too_large`, `unsupported_media_type` |
| 422 | `validation_error` (`details.errors[{loc,msg,type}]`), `injection_blocked` |
| 423 | `system_stopped` |
| 429 | `rate_limited`, `budget_exceeded` |
| 500 | `internal_error` (no internals leaked) |
| 501 | `not_implemented` |
| 502 / 503 | `upstream_error`, `unavailable` |

### Pagination

Lists accept `?limit=1..200` (default 50) and `?cursor=<opaque>`; they return `{"items": [...], "next_cursor": "<opaque>|null"}`. Order is newest first (`created_at DESC, id DESC`), except message lists, which are oldest first. Small sets (roles, policies, providers, models) return plain arrays.

### Idempotency

Routes marked below accept `Idempotency-Key` (128 chars max). Same key and same body within 24 h replays the stored response with `Idempotent-Replayed: true`. Same key and a different body returns `409 idempotency_key_reuse`.

### Authorization

Each route lists a required permission (`resource:verb`). `owner` holds `*`. Default grants and the catalogue are in `contracts/rbac.py` and `GET /rbac/permissions`. Conversations, uploads, non-shared memory and tasks are per-user unless the caller has the matching `*:read_all`, `tasks:manage` or `memory:manage` permission. The model is never an authority on permissions; policy decisions come from the security module.

## 4. Route reference

All paths are prefixed `/api/v1`. All routes below are **[implemented]** (present in `contracts/routes.py` and registered; this document does not claim they were exercised against live providers). Routes added late are in section 4.1. "any user" means authenticated; "public" means no auth. Schema names refer to `backend/aurora/contracts/`.

### Auth and users (core_auth)

| Method | Path | Auth | Body / Response |
|---|---|---|---|
| POST | `/auth/register` | public | RegisterIn / SessionOut 201 |
| POST | `/auth/login` | public | LoginIn / SessionOut |
| POST | `/auth/refresh` | public (refresh cookie) | - / SessionOut |
| POST | `/auth/logout` | public | - / 204 |
| GET | `/auth/me` | any user | MeOut (identity and permissions) |
| POST | `/auth/password` | any user | PasswordChangeIn / 204 (revokes other sessions) |
| GET | `/users` | `users:read` | Page[UserOut]; `limit,cursor,q` |
| POST | `/users` | `users:manage` | UserCreate / UserOut 201; Idempotency-Key |
| GET | `/users/{id}` | `users:read` | UserOut |
| PATCH | `/users/{id}` | `users:manage` | UserUpdate / UserOut (also deactivates) |

### RBAC

| Method | Path | Auth | Body / Response |
|---|---|---|---|
| GET | `/rbac/permissions` | `rbac:read` | list[PermissionOut] |
| GET | `/rbac/roles` | `rbac:read` | list[RoleOut] (built-in + custom) |
| POST | `/rbac/roles` | `rbac:manage` | RoleCreate / RoleOut 201 |
| PATCH | `/rbac/roles/{id}` | `rbac:manage` | RoleUpdate / RoleOut |
| DELETE | `/rbac/roles/{id}` | `rbac:manage` | 204 (custom, unused roles only) |
| GET | `/rbac/users/{user_id}/roles` | `rbac:read` | UserRolesOut |
| PUT | `/rbac/users/{user_id}/roles` | `rbac:manage` | UserRolesIn / UserRolesOut (cannot remove last owner) |

### Audit

| Method | Path | Auth | Notes |
|---|---|---|---|
| GET | `/audit/events` | `audit:read` | Page[AuditEventOut]; filters `actor_id, action, resource_type, resource_id, outcome, since, until` |
| GET | `/audit/verify` | `audit:read` | AuditVerifyOut; verifies the per-tenant hash chain |

The log is append-only with a per-tenant hash chain; there are no update or delete routes. Secrets and full message bodies are never recorded (hash and size only).

### Observability

| Method | Path | Auth | Notes |
|---|---|---|---|
| GET | `/health/live` | public | LiveOut |
| GET | `/health/ready` | public | ReadyOut; db check, module status, data dir writable |
| GET | `/health/modules` | `observability:read` | list[ModuleHealthOut] |
| GET | `/metrics` | `observability:read` | Prometheus text, in-process metrics |

### Security

| Method | Path | Auth | Body / Response |
|---|---|---|---|
| GET | `/security/overview` | `security:read` | SecurityOverview |
| GET / POST | `/security/policies` | `security:read` / `security:manage` | list[PolicyOut] / PolicyCreate -> PolicyOut 201 |
| PATCH | `/security/policies/{id}` | `security:manage` | PolicyUpdate / PolicyOut |
| POST | `/security/evaluate` | `security:read` | EvaluateIn / DecisionOut (may create an approval) |
| GET | `/security/approvals` | `security:read` | Page[ApprovalOut]; `status` |
| GET | `/security/approvals/{id}` | `security:read` | ApprovalOut |
| POST | `/security/approvals/{id}/decide` | `security:approve` | ApprovalDecisionIn / ApprovalOut; requester cannot self-approve high or critical |
| GET | `/security/stop` | `security:read` | StopStateOut |
| POST | `/security/stop` | `security:stop` | StopIn / StopStateOut (engage tenant-wide STOP) |
| POST | `/security/stop/release` | `security:stop` | StopStateOut |
| POST | `/security/scan` | `security:read` | ScanIn / ScanOut (rule-based injection scan, no network) |
| GET | `/security/findings` | `security:read` | Page[FindingRecordOut]; `verdict` |

### Budgets

| Method | Path | Auth | Body / Response |
|---|---|---|---|
| GET | `/budgets` | `budgets:read` | list[BudgetOut] with usage |
| POST | `/budgets` | `budgets:manage` | BudgetCreate / BudgetOut 201 |
| PATCH | `/budgets/{id}` | `budgets:manage` | BudgetUpdate / BudgetOut |
| DELETE | `/budgets/{id}` | `budgets:manage` | 204 |
| POST | `/budgets/check` | `budgets:read` | BudgetCheckIn / BudgetCheckOut (dry run) |

### Providers (gateway_providers)

Provider API keys are Fernet-encrypted at rest and never returned (`has_api_key` only). `base_url` must be http/https; link-local and cloud-metadata ranges (for example `169.254.0.0/16`) are rejected; localhost and private LAN are allowed for local vLLM or Ollama.

| Method | Path | Auth | Body / Response |
|---|---|---|---|
| GET | `/providers` | `providers:read` | list[ProviderOut] |
| POST | `/providers` | `providers:manage` | ProviderCreate / ProviderOut 201; Idempotency-Key |
| GET | `/providers/{id}` | `providers:read` | ProviderOut |
| PATCH | `/providers/{id}` | `providers:manage` | ProviderUpdate / ProviderOut |
| DELETE | `/providers/{id}` | `providers:manage` | 204 (not the local fallback) |
| POST | `/providers/{id}/test` | `providers:manage` | ProviderTestOut (live connectivity test) |

Adapters: `openai_compatible` (OpenAI, vLLM, Ollama `/v1`, LM Studio), `anthropic` (Messages API), `local_fallback`. The fallback is deterministic and not an LLM; it is labelled "local-fallback (deterministic, not an LLM)" and every message or usage row it produces carries `simulated=true`.

### Models and routing (gateway_routing)

| Method | Path | Auth | Body / Response |
|---|---|---|---|
| GET | `/models` | `models:read` | list[ModelOut]; `provider_id, enabled, capability` |
| POST | `/models` | `models:manage` | ModelCreate / ModelOut 201 |
| PATCH / DELETE | `/models/{id}` | `models:manage` | ModelUpdate / ModelOut; 204 |
| POST | `/models/discover` | `models:manage` | DiscoveryOut; discovers from enabled providers (model IDs are never hardcoded) |
| GET / PUT | `/routing/policy` | `models:read` / `models:manage` | RoutingPolicyOut / RoutingPolicyUpdate; policies `local_first` (default), `cost`, `latency`, `quality` |
| POST | `/routing/resolve` | `models:read` | ResolveIn / RouteDecision (explains the choice) |
| GET | `/routing/circuits` | `models:read` | list[CircuitOut]; 3 consecutive failures open a breaker for 30 s, then one half-open probe |
| GET | `/usage/summary` | `budgets:read` | UsageSummary; `since, until, group_by=model\|provider\|day\|none` |
| GET | `/usage/timeseries` | `budgets:read` | list[UsagePoint]; `days=1..90` |

### Conversations

Per-user ownership; delete is soft.

| Method | Path | Auth | Body / Response |
|---|---|---|---|
| GET | `/conversations` | `chat:use` | Page[ConversationOut]; `archived, pinned, q` |
| POST | `/conversations` | `chat:use` | ConversationCreate / ConversationOut 201; Idempotency-Key |
| GET | `/conversations/search` | `chat:use` | Page[SearchHit]; `q` required. Search is a case-insensitive substring match (`LIKE`, input escaped; no FTS index). Snippets are HTML-escaped except `<mark>`; clients must not render them as raw HTML |
| GET | `/conversations/{id}` | `chat:use` | ConversationOut |
| PATCH | `/conversations/{id}` | `chat:use` | ConversationUpdate (rename, pin, archive) |
| DELETE | `/conversations/{id}` | `chat:use` | 204 |
| GET | `/conversations/{id}/messages` | `chat:use` | Page[MessageOut], oldest first; the cursor pages forward in time |

### Chat streaming

| Method | Path | Auth | Body / Response |
|---|---|---|---|
| POST | `/chat/stream` | `chat:use` | ChatStreamIn / SSE |
| POST | `/chat/stop` | `chat:use` | ChatStopIn / ChatStopOut |
| POST | `/chat/messages/{id}/retry` | `chat:use` | - / SSE; regenerates as a new assistant message with `parent_id` |
| POST | `/chat/messages/{id}/feedback` | `chat:use` | FeedbackIn / FeedbackOut |
| GET | `/chat/conversations/{id}/export` | `chat:use` | attachment; `format=json\|markdown` |

Generation pipeline: STOP check, injection scan of user text, budget check, history load, optional memory context and attachment text (both delimited and labelled as untrusted data), then `gateway_routing.stream`. The assistant message is persisted incrementally. Feedback is stored; it does not change model weights.

### Uploads

| Method | Path | Auth | Notes |
|---|---|---|---|
| POST | `/uploads` | `chat:use` | Multipart (`file`, `purpose?`) / UploadOut 201 |
| GET | `/uploads` | `chat:use` | Page[UploadOut]; `purpose` |
| GET | `/uploads/{id}` | `chat:use` | UploadOut |
| GET | `/uploads/{id}/content` | `chat:use` | Attachment with `X-Content-Type-Options: nosniff` |
| DELETE | `/uploads/{id}` | `chat:use` | 204 |

Size cap `max_upload_mb`; extension and type allowlist; magic-byte sniffing (the claimed type is ignored); sanitized filenames; SHA-256; an injection scan that rejects `blocked` content with 422 and never stores it. Errors: 413, 415, 422.

### Tasks

Phase 1 runs a DB-backed `DbWorkflowEngine` behind a `WorkflowEngine` interface (Temporal is planned as a replacement; one system controls a lifecycle at a time).

| Method | Path | Auth | Body / Response |
|---|---|---|---|
| GET | `/tasks/kinds` | `tasks:read` | list[TaskKindOut]. Built-in: `system.noop`, `llm.complete` |
| GET | `/tasks/stats` | `tasks:read` | TaskStats |
| POST | `/tasks` | `tasks:create` | TaskCreate / TaskOut **202**; Idempotency-Key |
| GET | `/tasks` | `tasks:read` | Page[TaskOut]; `status, kind, q` |
| GET | `/tasks/{id}` | `tasks:read` | TaskDetail (task and steps) |
| POST | `/tasks/{id}/cancel` | `tasks:create` | TaskOut (cooperative cancel) |
| POST | `/tasks/{id}/resume` | `tasks:create` | TaskOut (from checkpoint; paused, interrupted or failed) |
| GET | `/tasks/{id}/events` | `tasks:read` | list[TaskEventOut]; `after_seq, limit` |
| GET | `/tasks/{id}/events/stream` | `tasks:read` | SSE; supports `Last-Event-ID` |

```mermaid
stateDiagram-v2
  [*] --> queued
  queued --> running: claim (atomic UPDATE)
  running --> succeeded
  running --> failed
  running --> cancelled: cooperative cancel
  running --> interrupted: recover() after restart
  interrupted --> queued: resume
  failed --> queued: resume
```

Simplified; the full transition table is `contracts/tasks.TRANSITIONS`. A task start checks STOP, security policy `task.run.<kind>`, budget and compute lease.

### Compute

| Method | Path | Auth | Body / Response |
|---|---|---|---|
| GET | `/compute/hardware` | `compute:read` | HardwareOut |
| GET | `/compute/status` | `compute:read` | ComputeStatusOut |
| GET / PUT | `/compute/limits` | `compute:read` / `compute:manage` | ComputeLimits / ComputeLimitsUpdate |
| POST | `/compute/decide` | `compute:read` | WorkloadIn / PlacementDecision |

Confidential data never leaves local. No cloud executor exists in Phase 1, so `cloud_available=false`.

### Memory (UI name: Knowledge)

| Method | Path | Auth | Body / Response |
|---|---|---|---|
| POST | `/memory/records` | `memory:write` | MemoryCreate / MemoryRecordOut 201; Idempotency-Key |
| GET | `/memory/records` | `memory:read` | Page[MemoryRecordOut]; `kind, verification, status, tag, q` |
| GET | `/memory/records/{id}` | `memory:read` | MemoryRecordOut |
| PATCH | `/memory/records/{id}` | `memory:write` | MemoryUpdate (re-scans content) |
| DELETE | `/memory/records/{id}` | `memory:write` | 204 |
| POST | `/memory/records/{id}/verify` | `memory:manage` | VerifyIn / MemoryRecordOut |
| POST | `/memory/records/{id}/release` | `memory:manage` | Release from quarantine |
| POST | `/memory/search` | `memory:read` | SearchIn / list[SearchHitOut] |
| GET | `/memory/stats` | `memory:read` | MemoryStats |
| POST | `/memory/purge-expired` | `memory:manage` | Ok |

Retrieval is hybrid: keyword score plus cosine over deterministic hashed char-n-gram embeddings (`local-hash-v1`, not neural), min-max fused 0.5/0.5. Quarantined, expired and deleted records are excluded from search. The poisoning guard quarantines scanner hits, and unverified model or tool-sourced content is never active with high trust. Saving memory does not change model weights.

### Integrations

| Method | Path | Auth | Notes |
|---|---|---|---|
| GET | `/integrations` | `integrations:read` | list[IntegrationOut] with honest status (`unavailable`, `not_configured`, `planned`) |
| GET | `/integrations/{key}` | `integrations:read` | IntegrationOut |
| POST | `/integrations/{key}/test` | `integrations:test` | IntegrationTestOut; live probe, audited |

### System and settings

| Method | Path | Auth | Notes |
|---|---|---|---|
| GET | `/overview/state` | `system:read` | OverviewState. A failing section is `null` and named in `unavailable`; numbers are never invented |
| GET | `/system/modules` | `system:read` | list[ModuleStatusOut] with maturity; loaded modules report `implemented`, or `partial` for gateway_providers, memory, compute (stand-ins or limits); `simulated` is not emitted at module level (`implemented, partial, simulated, planned, research`) |
| GET | `/system/version` | `system:read` | VersionOut |
| GET / PATCH | `/settings` | `settings:read` / `settings:manage` | TenantSettings / SettingsUpdate |

### 4.1 Additional routes (also implemented)

| Method | Path | Auth | Notes |
|---|---|---|---|
| PATCH | `/models/{id}` | `models:manage` | ModelUpdate / ModelOut |
| DELETE | `/models/{id}` | `models:manage` | 204 |
| POST | `/models/{id}/test` | `models:manage` | Non-spending connectivity test of one model |
| GET | `/routing/policy` | `models:read` | RoutingPolicyOut |
| PUT | `/routing/policy` | `models:manage` | RoutingPolicyUpdate / RoutingPolicyOut |
| GET | `/security/policies` | `security:read` | list[PolicyOut] |
| POST | `/security/policies` | `security:manage` | PolicyCreate / PolicyOut 201 |
| GET | `/compute/limits` | `compute:read` | ComputeLimits |
| PUT | `/compute/limits` | `compute:manage` | ComputeLimitsUpdate / ComputeLimits |
| GET | `/settings` | `settings:read` | TenantSettings. Values are stored and audited but **not applied** by chat, memory or security (see KNOWN_LIMITATIONS section 4) |
| PATCH | `/settings` | `settings:manage` | SettingsUpdate / TenantSettings |
| GET | `/system/analytics/query` | `system:read` | Usage/task analytics; query `dataset,group_by,since,until` |
| GET | `/system/analytics/export` | `system:read` | CSV/JSON export; query `dataset,group_by,format,since,until` |

(Some of these also appear in the grouped tables above where the table lists a combined `GET / POST` row.)

**Analytics permissions:** both analytics routes require `system:read`; `dataset=usage` additionally requires `budgets:read`
(403 `permission_denied`, `details.required=["budgets:read"]` if missing). `dataset=tasks` needs only `system:read`.

### 4.2 Phase 2-9 modules and extensions (generated from `contracts/routes.py`)

Conventions for these routes (`CONTRACT.md` 15.8): static paths are declared before parametrised ones; `201` creates; `202` plus a task reference means asynchronous work (poll `GET /tasks/{id}` or the task SSE stream); raw downloads (`.../export`, `.../download`, `.../artifacts/{name}`, `.../content`) send `Content-Disposition: attachment` and `X-Content-Type-Options: nosniff`; lists use `Page[T]` (cursor) unless small and bounded; mutating routes require auth + the listed permission + tenant filtering, and record an audit event; policy-gated actions answer `409 approval_required` (`details.approval_id`) when a bound approval is needed. Every response that can contain simulated or unverified data carries the flag fields from its schema (`simulated`, `availability`, `mode="simulation"`, `neural`, `verification`); the UI must render the badge.

Flags column: `public` = no auth; `Idempotency-Key` = header supported; `SSE` = event stream; a number = non-200 success status; `raw/ext` = route registered outside the generated schema set (raw download, text, or auth extension).

#### core_auth (additional routes not listed in section 4)

| Method | Path | Permission | Flags | Request / response |
|---|---|---|---|---|
| GET | `/auth/mfa` | authenticated user (own data) | raw/ext | Own MFA status (MfaStatusOut) |
| POST | `/auth/mfa/enroll` | authenticated user (own data) | 201, raw/ext | Begin TOTP enrolment (inactive until verified) (MfaEnrollOut) |
| POST | `/auth/mfa/verify` | authenticated user (own data) | raw/ext | Verify first code -> MFA enabled; returns recovery codes once (MfaVerifyIn / MfaVerifyOut) |
| POST | `/auth/mfa/disable` | authenticated user (own data) | 204, raw/ext | Disable MFA (password + code) (MfaDisableIn) |
| POST | `/auth/mfa/recovery-codes` | authenticated user (own data) | raw/ext | Regenerate recovery codes (needs a valid TOTP code) (MfaVerifyIn / RecoveryCodesOut) |
| POST | `/auth/password/forgot` | public | public, 202, raw/ext | Request reset (always 202; no user enumeration; delivered via notifications, no real email) (ForgotPasswordIn / Ok) |
| POST | `/auth/password/reset` | public | public, 204, raw/ext | Reset with single-use expiring token (ResetPasswordIn) |
| GET | `/auth/sessions` | authenticated user (own data) | raw/ext | Own sessions (list) |
| DELETE | `/auth/sessions/{id}` | authenticated user (own data) | 204, raw/ext | Revoke own session |
| GET | `/users/{id}/sessions` | `users:manage` | raw/ext | A user's sessions (list) |
| POST | `/users/{id}/sessions/revoke-all` | `users:manage` | 204, raw/ext | Revoke all of a user's sessions |
| GET | `/auth/lockouts` | `users:manage` | raw/ext | Accounts/IPs currently throttled (review) (list) |
| POST | `/auth/lockouts/{id}/clear` | `users:manage` | 204, raw/ext | Clear a lockout (audited) |

#### intelligence (additional routes not listed in section 4)

| Method | Path | Permission | Flags | Request / response |
|---|---|---|---|---|
| GET | `/intelligence/modules` | `system:read` |  | Registered intelligence modules (empty in Phase 1) (list) |

#### object_storage

Local + S3-compatible blob store with checksums and tenant prefix (S3 unverified live). Spec maturity ceiling: `partial`.

| Method | Path | Permission | Flags | Request / response |
|---|---|---|---|---|
| GET | `/storage/status` | `storage:read` |  | Backend status (S3 = unverified) (StorageStatusOut) |
| GET | `/storage/objects` | `storage:read` |  | List objects (tenant prefix) (Page[StorageObjectOut]) |
| POST | `/storage/objects` | `storage:manage` | 201 | Put object (base64) (PutObjectIn / StorageObjectOut) |
| POST | `/storage/verify` | `storage:manage` |  | Verify checksums of stored objects (StorageVerifyOut) |
| GET | `/storage/objects/{id}` | `storage:read` |  | Object metadata (StorageObjectOut) |
| GET | `/storage/objects/{id}/download` | `storage:read` |  | Download (raw, attachment, nosniff) |
| DELETE | `/storage/objects/{id}` | `storage:manage` | 204 | Delete |

#### notifications

In-app inbox and signed SSRF-protected webhooks. Spec maturity ceiling: `implemented`.

| Method | Path | Permission | Flags | Request / response |
|---|---|---|---|---|
| GET | `/notifications` | authenticated user (own data) |  | Own inbox (Page[NotificationOut]) |
| GET | `/notifications/unread-count` | authenticated user (own data) |  | Own unread count (UnreadCountOut) |
| POST | `/notifications/read-all` | authenticated user (own data) |  | Mark all own as read (Ok) |
| GET | `/notifications/preferences` | authenticated user (own data) |  | Own preferences (PreferencesOut) |
| PUT | `/notifications/preferences` | authenticated user (own data) |  | Update own preferences (PreferencesIn / PreferencesOut) |
| GET | `/notifications/webhooks` | `notifications:manage` |  | Webhooks (secrets never returned) (list) |
| POST | `/notifications/webhooks` | `notifications:manage` | 201 | Create webhook (SSRF-checked, HMAC-signed deliveries) (WebhookCreate / WebhookOut) |
| POST | `/notifications/{id}/read` | authenticated user (own data) |  | Mark one own notification read (NotificationOut) |
| DELETE | `/notifications/webhooks/{id}` | `notifications:manage` | 204 | Delete webhook |
| POST | `/notifications/webhooks/{id}/test` | `notifications:manage` |  | Send a signed test delivery (WebhookTestOut) |

#### telemetry

Optional OpenTelemetry, Prometheus extension, GPU metrics. Spec maturity ceiling: `partial`.

| Method | Path | Permission | Flags | Request / response |
|---|---|---|---|---|
| GET | `/telemetry/status` | `observability:read` |  | OTel/Prometheus/GPU status (no-op when unset) (TelemetryStatusOut) |
| GET | `/telemetry/gpu` | `observability:read` |  | GPU metrics (unavailable without nvidia-smi) (GpuMetricsOut) |
| GET | `/telemetry/metrics` | `observability:read` |  | Prometheus text incl. extension metrics (text/plain) |

#### sandbox

Isolated code execution (subprocess best-effort; container backend unavailable without docker). Spec maturity ceiling: `partial`.

| Method | Path | Permission | Flags | Request / response |
|---|---|---|---|---|
| GET | `/sandbox/capabilities` | `sandbox:read` |  | Backends, guarantees AND non-guarantees (SandboxCapabilitiesOut) |
| POST | `/sandbox/analyze` | `sandbox:run` |  | Static analysis only (ruff/bandit/builtin); no execution (AnalyzeIn / StaticAnalysisOut) |
| POST | `/sandbox/runs` | `sandbox:run` | 201 | Run code in the sandbox (policy `sandbox.run.<purpose>`; strict isolation refused when unattainable) (SandboxRunIn / SandboxRunOut) |
| GET | `/sandbox/runs` | `sandbox:read` |  | List runs (Page[SandboxRunOut]) |
| GET | `/sandbox/runs/{id}` | `sandbox:read` |  | Get run with logs (SandboxRunOut) |
| GET | `/sandbox/runs/{id}/artifacts` | `sandbox:read` |  | Artifacts (list) |
| GET | `/sandbox/runs/{id}/artifacts/{name}` | `sandbox:read` |  | Download artifact (raw, attachment, nosniff) |
| DELETE | `/sandbox/runs/{id}` | `sandbox:manage` | 204 | Delete run + artifacts |

#### embeddings

Pluggable embedding providers and rerankers with version tracking. Spec maturity ceiling: `partial`.

| Method | Path | Permission | Flags | Request / response |
|---|---|---|---|---|
| GET | `/embeddings/providers` | `embeddings:read` |  | Providers with honest availability (local hash is labelled non-neural) (list) |
| POST | `/embeddings/embed` | `embeddings:read` |  | Embed texts (EmbedIn / EmbedOut) |
| POST | `/embeddings/rerank` | `embeddings:read` |  | Rerank candidates (lexical fallback is labelled) (RerankIn / RerankOut) |
| GET | `/embeddings/stats` | `embeddings:read` |  | Stored vectors by model/dim/version + stale count (VectorStatsOut) |
| POST | `/embeddings/reembed` | `embeddings:manage` | 202 | Start re-embed task (embeddings.reembed) (ReembedIn / TaskRefOut) |
| GET | `/embeddings/pgvector-spec` | `embeddings:read` |  | pgvector column/index spec (never applied here) (PgvectorSpecOut) |

#### hf_integration

Model metadata, endpoint adapter, download plans only (live unverified). Spec maturity ceiling: `partial`.

| Method | Path | Permission | Flags | Request / response |
|---|---|---|---|---|
| GET | `/hf/status` | `hf:read` |  | Hub status (live = unverified) (HFStatusOut) |
| GET | `/hf/models/search` | `hf:read` |  | Search model metadata (list) |
| GET | `/hf/models/detail` | `hf:read` |  | One repo's metadata + licence warnings (HFModelOut) |
| POST | `/hf/download-plans` | `hf:manage` | 201 | Create a download PLAN (no download; approval required before any future fetch) (DownloadPlanCreate / DownloadPlanOut) |
| GET | `/hf/download-plans` | `hf:read` |  | List plans (Page[DownloadPlanOut]) |
| POST | `/hf/endpoints/check` | `hf:manage` |  | Check an HF inference endpoint through the gateway adapter (HFEndpointCheckIn / HFEndpointCheckOut) |

#### rls

Generated Postgres RLS policies (never executed against Postgres). Spec maturity ceiling: `partial`.

| Method | Path | Permission | Flags | Request / response |
|---|---|---|---|---|
| GET | `/rls/status` | `security:read` |  | RLS coverage (UNEXECUTED against Postgres) (RlsStatusOut) |
| GET | `/rls/script` | `security:manage` |  | Generated policy SQL (RlsScriptOut) |

#### backups

SQLite online backup + restore verification; Postgres scripts unverified. Spec maturity ceiling: `partial`.

| Method | Path | Permission | Flags | Request / response |
|---|---|---|---|---|
| GET | `/backups` | `backups:read` |  | List backups (Page[BackupOut]) |
| POST | `/backups` | `backups:create` | 201 | Create backup (SQLite online backup; encrypted by default) (BackupCreateIn / BackupOut) |
| GET | `/backups/retention` | `backups:read` |  | Retention policy (RetentionOut) |
| PUT | `/backups/retention` | `backups:manage` |  | Set retention (RetentionIn / RetentionOut) |
| POST | `/backups/rotate` | `backups:manage` |  | Apply retention now (RotateOut) |
| GET | `/backups/{id}` | `backups:read` |  | Get backup (BackupOut) |
| POST | `/backups/{id}/verify` | `backups:create` |  | Restore into scratch DB and compare row counts (BackupVerifyOut) |
| POST | `/backups/{id}/restore` | `backups:restore` |  | Restore (scratch default; in_place needs bound approval + STOP) (RestoreIn / RestoreOut) |
| DELETE | `/backups/{id}` | `backups:manage` | 204 | Delete backup |

#### research_sources

arXiv, Crossref, OpenAlex, PubMed adapters (live unverified). Spec maturity ceiling: `partial`.

| Method | Path | Permission | Flags | Request / response |
|---|---|---|---|---|
| GET | `/research/sources` | `research:read` |  | Source adapters: availability, rate limits, live-verified flag (list) |
| POST | `/research/sources/search` | `research:source` |  | Search sources (egress policy applies; partial results + per-source errors) (SourceSearchIn / SourceSearchOut) |
| GET | `/research/sources/lookup` | `research:source` |  | Look up one record by id (SourceRecord) |

#### documents

Ingestion pipeline: extract, chunk, dedup, classify, embed, search with citations. Spec maturity ceiling: `implemented`.

| Method | Path | Permission | Flags | Request / response |
|---|---|---|---|---|
| POST | `/documents` | `documents:write` | Idempotency-Key, 202 | Ingest (async task documents.ingest); returns queued record (DocIngestIn / DocumentOut) |
| GET | `/documents` | `documents:read` |  | List documents (Page[DocumentOut]) |
| POST | `/documents/search` | `documents:read` |  | Search chunks with citations (text is untrusted data) (DocSearchIn / list) |
| GET | `/documents/{id}` | `documents:read` |  | Get document (DocumentOut) |
| GET | `/documents/{id}/chunks` | `documents:read` |  | Chunks (Page[ChunkOut]) |
| POST | `/documents/{id}/reingest` | `documents:write` | 202 | Re-run pipeline (e.g. after embedding change) (DocumentOut) |
| DELETE | `/documents/{id}` | `documents:write` | 204 | Delete document + chunks + vectors |

#### tools

Tool registry, per-agent allowlists (default deny), guarded execution. Spec maturity ceiling: `implemented`.

| Method | Path | Permission | Flags | Request / response |
|---|---|---|---|---|
| GET | `/tools` | `tools:read` |  | Tool registry (built-ins + plugin tools) (list) |
| GET | `/tools/allowlists` | `tools:read` |  | All per-agent allowlists (default deny) (list) |
| GET | `/tools/allowlists/{agent_key}` | `tools:read` |  | One agent's allowlist (AllowlistOut) |
| PUT | `/tools/allowlists/{agent_key}` | `tools:manage` |  | Replace an agent's allowlist (unknown tools rejected; audited) (AllowlistIn / AllowlistOut) |
| GET | `/tools/executions` | `tools:read` |  | Execution log (newest first) (Page[ToolExecutionOut]) |
| GET | `/tools/executions/{id}` | `tools:read` |  | One execution (ToolExecutionOut) |
| PATCH | `/tools/{name}` | `tools:manage` |  | Enable/disable, set timeout (cannot lower risk or remove approval) (ToolUpdate / ToolOut) |
| POST | `/tools/{name}/execute` | `tools:execute` |  | Execute a tool through the gateway (policy, approval, scan, log). 409 approval_required when needed (ToolExecuteIn / ToolResult) |

#### collab

Five collaboration modes, feedback, expert input, review queue. Spec maturity ceiling: `implemented`.

| Method | Path | Permission | Flags | Request / response |
|---|---|---|---|---|
| GET | `/collab/modes` | `collab:read` |  | The five collaboration modes (list) |
| GET | `/collab/settings` | `collab:read` |  | Default + per-domain mode (CollabSettingsOut) |
| PUT | `/collab/settings` | `collab:review` |  | Set modes (audited; cannot loosen security policy) (CollabSettingsIn / CollabSettingsOut) |
| POST | `/collab/proposals` | `collab:write` | Idempotency-Key, 201 | Create a proposal; mode enforced via security policy/approval (ProposalCreate / ProposalOut) |
| GET | `/collab/proposals` | `collab:read` |  | List proposals (Page[ProposalOut]) |
| GET | `/collab/proposals/{id}` | `collab:read` |  | Get proposal (ProposalOut) |
| POST | `/collab/proposals/{id}/decision` | `collab:review` |  | Human decision (approver != proposer) (ProposalDecisionIn / ProposalOut) |
| POST | `/collab/proposals/{id}/execute` | `collab:write` |  | Execute an approved proposal (consumes the bound approval once) (ProposalOut) |
| POST | `/collab/feedback` | `collab:write` | 201 | Human feedback on an output (feeds calibration when correctness set) (FeedbackIn / FeedbackOut) |
| GET | `/collab/feedback` | `collab:read` |  | List feedback (Page[FeedbackOut]) |
| POST | `/collab/expert-knowledge` | `collab:write` | 201 | Expert input -> memory as `expert_attested` (guarded, labelled, never source-verified) (ExpertInputIn / ExpertInputOut) |
| GET | `/collab/review-queue` | `collab:read` |  | Research/knowledge review queue (Page[ReviewItemOut]) |
| POST | `/collab/review-queue/{id}/resolve` | `collab:review` |  | Resolve a review item (resolver != requester) (ReviewResolveIn / ReviewItemOut) |

#### agent_registry

Agent definitions, versions, identities, scopes, templates. Spec maturity ceiling: `implemented`.

| Method | Path | Permission | Flags | Request / response |
|---|---|---|---|---|
| GET | `/agents` | `agents:read` |  | List agent definitions (Page[AgentOut]) |
| POST | `/agents` | `agents:manage` | Idempotency-Key, 201 | Create agent (new unique identity; scopes explicit, validated) (AgentCreate / AgentOut) |
| GET | `/agents/templates` | `agents:read` |  | Validated agent templates (list) |
| POST | `/agents/templates/{key}/instantiate` | `agents:manage` | 201 | Create an agent from a template (InstantiateIn / AgentOut) |
| GET | `/agents/collaboration-rules` | `agents:read` |  | Assembled collaboration rules + static delegation cycles (CollaborationRulesOut) |
| POST | `/agents/validate` | `agents:manage` |  | Dry-run validate a definition (AgentCreate / ValidateOut) |
| GET | `/agents/{id}` | `agents:read` |  | Get agent (AgentOut) |
| PATCH | `/agents/{id}` | `agents:manage` |  | Edit agent (creates a new immutable version) (AgentUpdate / AgentOut) |
| GET | `/agents/{id}/versions` | `agents:read` |  | Version history (list) |
| POST | `/agents/{id}/enable` | `agents:manage` |  | Enable (rejected if delegation cycle would result) (AgentOut) |
| POST | `/agents/{id}/disable` | `agents:manage` |  | Disable (AgentOut) |
| DELETE | `/agents/{id}` | `agents:manage` | 204 | Retire agent (soft; identity never reused) |

#### agent_messages

Message bus, delegation graph with cycle detection, run limits. Spec maturity ceiling: `implemented`.

| Method | Path | Permission | Flags | Request / response |
|---|---|---|---|---|
| GET | `/agent-runs` | `agents:read` |  | List agent runs (Page[AgentRunOut]) |
| GET | `/agent-runs/{id}` | `agents:read` |  | Get run (limits + counters) (AgentRunOut) |
| GET | `/agent-runs/{id}/messages` | `agents:read` |  | Run messages, oldest first (Page[AgentMessageOut]) |
| GET | `/agent-runs/{id}/graph` | `agents:read` |  | Delegation graph incl. rejected cycles (DelegationGraphOut) |
| POST | `/agent-runs/{id}/cancel` | `agents:run` |  | Cancel a run (cooperative) (AgentRunOut) |
| GET | `/agent-runs/{id}/conflicts` | `agents:read` |  | Conflicting-output review items (list) |
| POST | `/agent-conflicts/{id}/resolve` | `collab:review` |  | Resolve a conflict (human) (ConflictResolveIn / ConflictOut) |
| POST | `/agent-messages/validate` | `agents:read` |  | Validate an envelope without sending (AgentMessage / ValidateMessageOut) |

#### agent_roster

The 12 roster agents with scoped permissions and real handlers. Spec maturity ceiling: `partial`.

| Method | Path | Permission | Flags | Request / response |
|---|---|---|---|---|
| GET | `/agent-roster` | `agents:read` |  | The 12 roster agents + seeded/enabled state (list) |
| POST | `/agent-roster/seed` | `agents:manage` |  | Seed roster into the registry (idempotent) (SeedOut) |
| POST | `/agent-roster/{key}/invoke` | `agents:run` |  | Invoke one roster agent (single bounded run) (InvokeIn / InvokeOut) |

#### agent_graph

Bounded LangGraph supervisor workflow as a task kind. Spec maturity ceiling: `partial`.

| Method | Path | Permission | Flags | Request / response |
|---|---|---|---|---|
| POST | `/agent-workflows` | `agents:run` | Idempotency-Key, 201 | Start supervisor workflow (task kind agent.workflow) (WorkflowCreate / WorkflowOut) |
| GET | `/agent-workflows` | `agents:read` |  | List workflows (Page[WorkflowOut]) |
| GET | `/agent-workflows/{id}` | `agents:read` |  | Get workflow (WorkflowOut) |
| GET | `/agent-workflows/{id}/checkpoints` | `agents:read` |  | Persisted checkpoints (list) |
| POST | `/agent-workflows/{id}/resume` | `agents:run` |  | Resume past a human-approval interrupt (bound approval) (WorkflowResumeIn / WorkflowOut) |
| POST | `/agent-workflows/{id}/cancel` | `agents:run` |  | Cancel workflow (WorkflowOut) |

#### agent_analytics

Per-agent metrics from real executions. Spec maturity ceiling: `implemented`.

| Method | Path | Permission | Flags | Request / response |
|---|---|---|---|---|
| GET | `/agent-analytics/agents` | `agents:read` |  | Per-agent metrics from real executions (empty when none) (AgentStatsList) |
| GET | `/agent-analytics/agents/{key}` | `agents:read` |  | One agent's metrics (AgentStatsOut) |
| POST | `/agent-analytics/compare` | `agents:read` |  | Compare agents (CompareIn / CompareOut) |

#### sim_core

Scenario engine with required assumptions, seeded reproducible runs. Spec maturity ceiling: `simulated`.

| Method | Path | Permission | Flags | Request / response |
|---|---|---|---|---|
| GET | `/simulation/status` | `sim:read` |  | Engine status (mode=simulation; MuJoCo/Isaac unavailable) (SimEngineStatusOut) |
| POST | `/simulation/scenarios` | `sim:run` | 201 | Create scenario (assumptions + validation notes required) (ScenarioCreate / ScenarioOut) |
| GET | `/simulation/scenarios` | `sim:read` |  | List scenarios (Page[ScenarioOut]) |
| POST | `/simulation/scenarios/validate` | `sim:read` |  | Validate without saving (ScenarioCreate / ValidateScenarioOut) |
| GET | `/simulation/scenarios/{id}` | `sim:read` |  | Get scenario (ScenarioOut) |
| PATCH | `/simulation/scenarios/{id}` | `sim:run` |  | Edit scenario (bumps version) (ScenarioUpdate / ScenarioOut) |
| DELETE | `/simulation/scenarios/{id}` | `sim:manage` | 204 | Delete scenario (runs keep their copy) |
| POST | `/simulation/scenarios/{id}/runs` | `sim:run` | 201 | Run (seeded, reproducible) (SimRunCreate / SimRunOut) |
| GET | `/simulation/runs` | `sim:read` |  | Run history (Page[SimRunOut]) |
| POST | `/simulation/runs/compare` | `sim:read` |  | Compare runs (CompareRunsIn / CompareRunsOut) |
| GET | `/simulation/runs/{id}` | `sim:read` |  | Get run (SimRunOut) |
| GET | `/simulation/runs/{id}/series` | `sim:read` |  | Time series / tables of a run |
| GET | `/simulation/runs/{id}/export` | `sim:read` |  | Export CSV/JSON (raw): query format=csv|json |

#### sim_domains

Physics, math, economics, logistics, energy, environment plugins. Spec maturity ceiling: `simulated`.

| Method | Path | Permission | Flags | Request / response |
|---|---|---|---|---|
| GET | `/simulation/domains` | `sim:read` |  | Domain plugins with parameters + documented assumptions (list) |
| GET | `/simulation/domains/{name}` | `sim:read` |  | One domain (SimDomainOut) |

#### experiments

Registry, runs, immutable records, datasets, progress. Spec maturity ceiling: `implemented`.

| Method | Path | Permission | Flags | Request / response |
|---|---|---|---|---|
| POST | `/experiments` | `experiments:write` | 201 | Register experiment (ExperimentCreate / ExperimentOut) |
| GET | `/experiments` | `experiments:read` |  | List experiments (Page[ExperimentOut]) |
| GET | `/experiments/progress` | `experiments:read` |  | Dashboard counts (completed/ongoing/failed/reproducible) (ProgressOut) |
| GET | `/experiments/datasets` | `experiments:read` |  | Datasets (list) |
| POST | `/experiments/datasets` | `experiments:write` | 201 | Create dataset (DatasetCreate / DatasetOut) |
| GET | `/experiments/datasets/{id}/versions` | `experiments:read` |  | Dataset versions (list) |
| POST | `/experiments/datasets/{id}/versions` | `experiments:write` | 201 | Add immutable dataset version (DatasetVersionCreate / DatasetVersionOut) |
| GET | `/experiments/runs/{run_id}` | `experiments:read` |  | Get run (RunOut) |
| GET | `/experiments/runs/{run_id}/reproduction` | `experiments:read` |  | Reproduction check vs original run (ReproductionCheckOut) |
| GET | `/experiments/{id}` | `experiments:read` |  | Get experiment (ExperimentOut) |
| PATCH | `/experiments/{id}` | `experiments:write` |  | Edit (draft only; completed = immutable 409) (ExperimentUpdate / ExperimentOut) |
| POST | `/experiments/{id}/runs` | `experiments:run` | 202 | Run (task experiments.run); results only from the executor (RunCreate / RunOut) |
| GET | `/experiments/{id}/runs` | `experiments:read` |  | Runs of an experiment (list) |
| POST | `/experiments/{id}/complete` | `experiments:run` |  | Complete with conclusion + limitations (immutable afterwards) (CompleteIn / ExperimentOut) |
| POST | `/experiments/{id}/reproduce` | `experiments:run` | 202 | Re-run with same seed/config and compare (ReproduceOut) |

#### research_lab

Projects, papers, hypotheses with verification-status separation. Spec maturity ceiling: `implemented`.

| Method | Path | Permission | Flags | Request / response |
|---|---|---|---|---|
| GET | `/research/projects` | `research:read` |  | List projects (Page[ProjectOut]) |
| POST | `/research/projects` | `research:write` | 201 | Create project (ProjectCreate / ProjectOut) |
| GET | `/research/projects/{id}` | `research:read` |  | Get project (ProjectOut) |
| PATCH | `/research/projects/{id}` | `research:write` |  | Edit/archive project (ProjectUpdate / ProjectOut) |
| GET | `/research/projects/{id}/papers` | `research:read` |  | Project papers (Page[PaperOut]) |
| POST | `/research/projects/{id}/papers` | `research:write` | 201 | Add paper manually (fields not given stay empty) (PaperCreate / PaperOut) |
| POST | `/research/projects/{id}/papers/import` | `research:source` | 201 | Import by (source, external_id); server re-fetches the record (PaperImportIn / list) |
| POST | `/research/projects/{id}/papers/search-preview` | `research:source` |  | Search sources for candidates (not stored) (SearchAndAddIn / SearchPreviewOut) |
| DELETE | `/research/papers/{paper_id}` | `research:write` | 204 | Remove paper |
| GET | `/research/projects/{id}/citations` | `research:read` |  | Citation links (list) |
| POST | `/research/projects/{id}/citations` | `research:write` | 201 | Link two papers (both must be in the project) (CitationCreate / CitationOut) |
| GET | `/research/projects/{id}/notes` | `research:read` |  | Notes (list) |
| POST | `/research/projects/{id}/notes` | `research:write` | 201 | Add note (NoteCreate / NoteOut) |
| PATCH | `/research/notes/{note_id}` | `research:write` |  | Edit note (NoteUpdate / NoteOut) |
| DELETE | `/research/notes/{note_id}` | `research:write` | 204 | Delete note |
| POST | `/research/projects/{id}/compare` | `research:read` |  | Side-by-side source comparison (rule-based) (CompareIn / ComparisonOut) |
| GET | `/research/projects/{id}/hypotheses` | `research:read` |  | Hypotheses with origin + verification status (list) |
| POST | `/research/projects/{id}/hypotheses` | `research:write` | 201 | Add hypothesis (published needs a source paper; generated stays labelled) (HypothesisCreate / HypothesisOut) |
| POST | `/research/hypotheses/{hid}/status` | `research:write` |  | Change verification status (`verified` needs non-paper evidence + human; never self-promoted by agents) (HypothesisStatusIn / HypothesisOut) |
| POST | `/research/projects/{id}/review-request` | `research:write` | 201 | Send project findings to the review queue (collab) (ReviewRequestOut) |

#### research_reports

Reports from stored records with citation integrity and PDF export. Spec maturity ceiling: `implemented`.

| Method | Path | Permission | Flags | Request / response |
|---|---|---|---|---|
| POST | `/research/reports` | `research:report` | 201 | Generate report from stored records only (ReportCreate / ReportOut) |
| GET | `/research/reports` | `research:read` |  | List reports (Page[ReportListItem]) |
| GET | `/research/reports/{id}` | `research:read` |  | Get report (ReportOut) |
| GET | `/research/reports/{id}/export` | `research:report` |  | Download (raw): query format=md|pdf; integrity_failed reports are refused |
| POST | `/research/reports/{id}/check-citations` | `research:report` |  | Re-run citation integrity check (CitationCheckOut) |
| DELETE | `/research/reports/{id}` | `research:report` | 204 | Delete report |

#### knowledge_graph

Entities, relationships, evidence, traversal (SQL; Neo4j interface only). Spec maturity ceiling: `partial`.

| Method | Path | Permission | Flags | Request / response |
|---|---|---|---|---|
| GET | `/knowledge-graph/entities` | `knowledge:read` |  | List entities (Page[EntityOut]) |
| POST | `/knowledge-graph/entities` | `knowledge:write` | 201 | Create entity (EntityCreate / EntityOut) |
| GET | `/knowledge-graph/entities/{id}` | `knowledge:read` |  | Get entity (EntityOut) |
| PATCH | `/knowledge-graph/entities/{id}` | `knowledge:write` |  | Edit entity (EntityUpdate / EntityOut) |
| DELETE | `/knowledge-graph/entities/{id}` | `knowledge:write` | 204 | Delete entity + incident edges |
| GET | `/knowledge-graph/entities/{id}/neighbourhood` | `knowledge:read` |  | Neighbourhood (depth<=3, capped) (NeighbourhoodOut) |
| GET | `/knowledge-graph/relationships` | `knowledge:read` |  | List relationships (Page[RelationshipOut]) |
| POST | `/knowledge-graph/relationships` | `knowledge:write` | 201 | Create relationship (evidence required) (RelationshipCreate / RelationshipOut) |
| DELETE | `/knowledge-graph/relationships/{id}` | `knowledge:write` | 204 | Delete relationship |
| GET | `/knowledge-graph/path` | `knowledge:read` |  | Shortest path between entities (PathOut) |
| POST | `/knowledge-graph/extract` | `knowledge:write` |  | Extract entities/relationships from memory/papers/text (rules; model only if a real provider exists) (ExtractIn / ExtractOut) |
| GET | `/knowledge-graph/export` | `knowledge:read` |  | Graph for the UI (capped) (GraphExportOut) |
| GET | `/knowledge-graph/stats` | `knowledge:read` |  | Counts (GraphStatsOut) |
| GET | `/knowledge-graph/backends` | `knowledge:read` |  | Backends (sql; neo4j = unavailable interface) (list) |

#### consolidation

Near-duplicate and contradiction detection, freshness, poisoning review. Spec maturity ceiling: `partial`.

| Method | Path | Permission | Flags | Request / response |
|---|---|---|---|---|
| POST | `/consolidation/runs` | `consolidation:manage` | 202 | Start a consolidation run (task); default dry_run (RunCreate / RunOut) |
| GET | `/consolidation/runs` | `consolidation:read` |  | Run history (Page[RunOut]) |
| GET | `/consolidation/runs/{id}` | `consolidation:read` |  | Run detail (RunOut) |
| GET | `/consolidation/duplicates` | `consolidation:read` |  | Near-duplicate groups (Page[DuplicateGroupOut]) |
| POST | `/consolidation/duplicates/{id}/decision` | `consolidation:manage` |  | Merge or dismiss (merge keeps provenance links) (DuplicateDecisionIn / DuplicateGroupOut) |
| GET | `/consolidation/contradictions` | `consolidation:read` |  | Detected contradictions with evidence (Page[ContradictionOut]) |
| POST | `/consolidation/contradictions/{id}/resolve` | `consolidation:manage` |  | Resolve/dismiss (ContradictionResolveIn / ContradictionOut) |
| GET | `/consolidation/poison-review` | `consolidation:read` |  | Poisoning review queue (Page[PoisonReviewItemOut]) |
| POST | `/consolidation/poison-review/{id}/decision` | `consolidation:manage` |  | Release or purge (PoisonDecisionIn / PoisonReviewItemOut) |
| GET | `/consolidation/records/{record_id}/versions` | `consolidation:read` |  | Record version history (list) |

#### learning_validation

Knowledge validation pipeline and leakage detection. Spec maturity ceiling: `implemented`.

| Method | Path | Permission | Flags | Request / response |
|---|---|---|---|---|
| POST | `/learning/validation/candidates` | `learning:review` | 201 | Validate a knowledge candidate (accept/reject with reasons) (CandidateIn / CandidateOut) |
| GET | `/learning/validation/candidates` | `learning:read` |  | List candidates (Page[CandidateOut]) |
| GET | `/learning/validation/candidates/{id}` | `learning:read` |  | Get candidate (CandidateOut) |
| GET | `/learning/validation/stats` | `learning:read` |  | Counts + top reject reasons (ValidationStatsOut) |
| GET | `/learning/validation/policy` | `learning:read` |  | Validation policy (ValidationPolicyOut) |
| PUT | `/learning/validation/policy` | `learning:manage` |  | Update policy (audited) (ValidationPolicyIn / ValidationPolicyOut) |
| POST | `/learning/validation/leakage-check` | `learning:review` |  | Train/validation/test leakage + eval-overlap detection (LeakageIn / LeakageReport) |
| POST | `/learning/validation/split` | `learning:review` |  | Leakage-safe seeded split (SplitIn / SplitOut) |

#### learning_sched

Durable scheduler; jobs run through the task engine. Spec maturity ceiling: `implemented`.

| Method | Path | Permission | Flags | Request / response |
|---|---|---|---|---|
| GET | `/learning/jobs` | `learning:read` |  | List jobs (list) |
| POST | `/learning/jobs` | `learning:manage` | 201 | Create job (JobCreate / JobOut) |
| GET | `/learning/jobs/{id}` | `learning:read` |  | Get job (JobOut) |
| PATCH | `/learning/jobs/{id}` | `learning:manage` |  | Edit job (JobUpdate / JobOut) |
| DELETE | `/learning/jobs/{id}` | `learning:manage` | 204 | Delete job (history kept) |
| POST | `/learning/jobs/{id}/pause` | `learning:manage` |  | Pause (JobOut) |
| POST | `/learning/jobs/{id}/resume` | `learning:manage` |  | Resume (JobOut) |
| POST | `/learning/jobs/{id}/run-now` | `learning:run` | 202 | Submit a run now through the task engine (JobRunOut) |
| GET | `/learning/jobs/{id}/runs` | `learning:read` |  | Run history of a job (Page[JobRunOut]) |
| GET | `/learning/runs` | `learning:read` |  | All runs (Page[JobRunOut]) |
| GET | `/learning/workflows` | `learning:read` |  | Daily/weekly/monthly workflow definitions (list) |
| GET | `/learning/scheduler` | `learning:read` |  | Scheduler status (SchedulerStatusOut) |

#### eval_bench

Benchmark suites, runner, baselines, regression gate. Spec maturity ceiling: `implemented`.

| Method | Path | Permission | Flags | Request / response |
|---|---|---|---|---|
| GET | `/eval/suites` | `eval:read` |  | Registered suites with availability (list) |
| POST | `/eval/suites/reload` | `eval:manage` |  | Re-scan datasets/evaluation (list) |
| POST | `/eval/runs` | `eval:run` | 202 | Start a benchmark run (task eval.run); scores only from executed items (EvalRunCreate / EvalRunOut) |
| GET | `/eval/runs` | `eval:read` |  | List runs (Page[EvalRunOut]) |
| GET | `/eval/runs/{id}` | `eval:read` |  | Get run (EvalRunOut) |
| GET | `/eval/runs/{id}/items` | `eval:read` |  | Per-item results (Page[EvalItemOut]) |
| POST | `/eval/runs/{id}/cancel` | `eval:run` |  | Cancel run (EvalRunOut) |
| POST | `/eval/compare` | `eval:read` |  | Compare two runs (CompareRunsIn / CompareRunsOut) |
| POST | `/eval/baselines` | `eval:manage` | 201 | Pin a run as a stable baseline (BaselineCreate / BaselineOut) |
| GET | `/eval/baselines` | `eval:read` |  | List baselines (list) |
| POST | `/eval/gate` | `eval:run` |  | Regression gate: candidate run vs baseline (GateIn / GateOut) |

#### learning_reports

Daily/weekly/monthly reports from real data. Spec maturity ceiling: `implemented`.

| Method | Path | Permission | Flags | Request / response |
|---|---|---|---|---|
| POST | `/learning/reports` | `learning:run` | 201 | Generate report from real data (honest empty state) (LearningReportCreate / LearningReportOut) |
| GET | `/learning/reports` | `learning:read` |  | List reports (Page[LearningReportListItem]) |
| GET | `/learning/reports/{id}` | `learning:read` |  | Get report (LearningReportOut) |
| GET | `/learning/reports/{id}/export` | `learning:read` |  | Markdown export (raw text/markdown) |

#### training

Dataset validation, jobs, registry; demonstration-scale numpy trainer only. Spec maturity ceiling: `partial`.

| Method | Path | Permission | Flags | Request / response |
|---|---|---|---|---|
| GET | `/training/trainers` | `training:read` |  | Trainer plugins (GPU trainers = unavailable) (list) |
| POST | `/training/datasets` | `training:run` | 201 | Register + validate dataset (provenance, licence, dedup) (DatasetCreate / DatasetOut) |
| GET | `/training/datasets` | `training:read` |  | List datasets (Page[DatasetOut]) |
| GET | `/training/datasets/{id}` | `training:read` |  | Get dataset (DatasetOut) |
| POST | `/training/datasets/{id}/split` | `training:run` |  | Leakage-checked split (SplitDatasetIn / DatasetOut) |
| POST | `/training/jobs` | `training:run` | 202 | Start training job (task training.run) (JobCreate / JobOut) |
| GET | `/training/jobs` | `training:read` |  | List jobs (Page[JobOut]) |
| GET | `/training/jobs/{id}` | `training:read` |  | Get job (JobOut) |
| GET | `/training/jobs/{id}/checkpoints` | `training:read` |  | Checkpoints (list) |
| POST | `/training/jobs/{id}/cancel` | `training:run` |  | Cancel job (JobOut) |
| GET | `/training/models` | `training:read` |  | Model version registry (Page[ModelVersionOut]) |
| GET | `/training/models/{id}` | `training:read` |  | Get model version (ModelVersionOut) |
| POST | `/training/models/{id}/stage` | `training:manage` |  | Change stage (`active` needs bound approval; registry pointer only) (StageChangeIn / ModelVersionOut) |
| POST | `/training/models/{id}/compare` | `training:read` |  | Compare two versions (CompareModelsIn / CompareModelsOut) |
| POST | `/training/models/{id}/regression-test` | `training:manage` |  | Regression test vs the previous version (RegressionOut) |
| POST | `/training/models/{id}/rollback` | `training:manage` |  | Make this version the active one again (needs bound approval) (StageChangeIn / RollbackOut) |

#### evo_pipeline

Observation to monitoring state machine with gates. Spec maturity ceiling: `partial`.

| Method | Path | Permission | Flags | Request / response |
|---|---|---|---|---|
| GET | `/evolution/observations` | `evolution:read` |  | Observations derived from real failures/low scores (Page[ObservationOut]) |
| POST | `/evolution/observations/scan` | `evolution:propose` |  | Scan real task/tool/eval/agent records for new observations (ScanIn / ScanOut) |
| GET | `/evolution/proposals` | `evolution:read` |  | List proposals (Page[ProposalOut]) |
| POST | `/evolution/proposals` | `evolution:propose` | 201 | Create proposal from observations (code kind = sandbox only) (ProposalCreate / ProposalOut) |
| GET | `/evolution/proposals/{id}` | `evolution:read` |  | Get proposal (ProposalOut) |
| POST | `/evolution/proposals/{id}/advance` | `evolution:propose` |  | Advance one stage (gate enforced; approval/deployment stages not reachable here) (AdvanceIn / ProposalOut) |
| POST | `/evolution/proposals/{id}/experiment` | `evolution:propose` | 202 | Run baseline+candidate benchmarks (eval tasks) (ExperimentIn / ProposalOut) |
| POST | `/evolution/proposals/{id}/sandbox` | `evolution:propose` | 201 | Code candidates: run in the sandbox ONLY (SandboxRunIn / SandboxRunOut) |
| POST | `/evolution/proposals/{id}/security-review` | `evolution:review` |  | Record security review (reviewer != proposer) (SecurityReviewIn / ProposalOut) |
| POST | `/evolution/proposals/{id}/approve` | `evolution:approve` |  | Approve with bound security approval (approver != proposer) (ApproveIn / ProposalOut) |
| POST | `/evolution/proposals/{id}/reject` | `evolution:review` |  | Reject (RejectIn / ProposalOut) |
| GET | `/evolution/proposals/{id}/evidence` | `evolution:read` |  | Evidence record (real eval/sandbox/security data) (EvidenceOut) |

#### evo_release

Approved config-level releases with rollback. Spec maturity ceiling: `partial`.

| Method | Path | Permission | Flags | Request / response |
|---|---|---|---|---|
| POST | `/evolution/releases` | `evolution:release` | 201 | Start staged release of an APPROVED prompt/config/routing candidate (ReleaseCreate / ReleaseOut) |
| GET | `/evolution/releases` | `evolution:read` |  | Deployment history (Page[ReleaseOut]) |
| GET | `/evolution/releases/{id}` | `evolution:read` |  | Get release (ReleaseOut) |
| POST | `/evolution/releases/{id}/advance` | `evolution:release` |  | Advance to the next stage (blocked while regression detected) (AdvanceStageIn / ReleaseOut) |
| POST | `/evolution/releases/{id}/rollback` | `evolution:rollback` |  | Manual rollback to the previous config version (RollbackIn / ReleaseOut) |
| GET | `/evolution/releases/{id}/monitor` | `evolution:read` |  | Monitoring data (real metrics; insufficient_data when too few samples) (MonitorOut) |
| POST | `/evolution/releases/{id}/check` | `evolution:release` |  | Run regression check now (may auto-rollback) (MonitorOut) |
| GET | `/evolution/releases/{id}/events` | `evolution:read` |  | Release events (list) |
| GET | `/evolution/config` | `evolution:read` |  | Active config versions per target (list) |
| GET | `/evolution/config/history` | `evolution:read` |  | All config versions (Page[ConfigVersionOut]) |

#### discovery

Discovery lifecycle orchestrator with review gates. Spec maturity ceiling: `research`.

| Method | Path | Permission | Flags | Request / response |
|---|---|---|---|---|
| POST | `/discovery/projects` | `discovery:run` | 201 | Start discovery lifecycle (task discovery.run) with review gates (DiscoveryCreate / DiscoveryOut) |
| GET | `/discovery/projects` | `discovery:read` |  | List (Page[DiscoveryOut]) |
| GET | `/discovery/projects/{id}` | `discovery:read` |  | Get (DiscoveryOut) |
| GET | `/discovery/projects/{id}/stages` | `discovery:read` |  | Stage records (list) |
| GET | `/discovery/projects/{id}/findings` | `discovery:read` |  | Findings with evidence links (list) |
| POST | `/discovery/projects/{id}/gates/{stage}/decide` | `discovery:review` |  | Decide a human review gate (GateDecisionIn / DiscoveryOut) |
| POST | `/discovery/projects/{id}/cancel` | `discovery:run` |  | Cancel (DiscoveryOut) |

#### innovation

Idea lifecycle; code only via sandbox; human-approved release records. Spec maturity ceiling: `research`.

| Method | Path | Permission | Flags | Request / response |
|---|---|---|---|---|
| POST | `/innovation/ideas` | `innovation:write` | 201 | Create idea (IdeaCreate / IdeaOut) |
| GET | `/innovation/ideas` | `innovation:read` |  | List ideas (Page[IdeaOut]) |
| GET | `/innovation/ideas/{id}` | `innovation:read` |  | Get idea (IdeaOut) |
| POST | `/innovation/ideas/{id}/advance` | `innovation:write` |  | Advance a stage (gates enforced; `human_review`->`approved_release` is not reachable here) (AdvanceIn / IdeaOut) |
| POST | `/innovation/ideas/{id}/artifacts` | `innovation:write` | 201 | Add artifact (ArtifactCreate / ArtifactOut) |
| GET | `/innovation/ideas/{id}/artifacts` | `innovation:read` |  | Artifacts (list) |
| GET | `/innovation/artifacts/{artifact_id}/content` | `innovation:read` |  | Artifact content (raw text/plain, nosniff) |
| POST | `/innovation/ideas/{id}/prototype-run` | `innovation:write` | 201 | Run a code artifact (+tests) via the SANDBOX contract only (PrototypeRunIn / SandboxRunOut) |
| POST | `/innovation/ideas/{id}/review` | `innovation:approve` |  | Human review decision (reviewer != creator; approve records a release record, deploys nothing) (ReviewDecisionIn / IdeaOut) |
| GET | `/innovation/ideas/{id}/release-record` | `innovation:read` |  | Release record (if approved) (ReleaseRecordOut) |

#### quantum

Numpy statevector simulator (simulation only). Spec maturity ceiling: `simulated`.

| Method | Path | Permission | Flags | Request / response |
|---|---|---|---|---|
| GET | `/quantum/capabilities` | `quantum:read` |  | Capabilities (always labelled simulation) (QuantumCapabilitiesOut) |
| POST | `/quantum/circuits` | `quantum:run` | 201 | Save a validated circuit (CircuitCreate / CircuitOut) |
| GET | `/quantum/circuits` | `quantum:read` |  | List circuits (Page[CircuitOut]) |
| GET | `/quantum/circuits/{id}` | `quantum:read` |  | Get circuit (CircuitOut) |
| DELETE | `/quantum/circuits/{id}` | `quantum:manage` | 204 | Delete circuit |
| POST | `/quantum/jobs` | `quantum:run` | 201 | Submit simulator job (seeded; sync for small circuits) (QuantumJobCreate / QuantumJobOut) |
| GET | `/quantum/jobs` | `quantum:read` |  | Job history (Page[QuantumJobOut]) |
| GET | `/quantum/jobs/{id}` | `quantum:read` |  | Get job + result (QuantumJobOut) |
| POST | `/quantum/jobs/{id}/cancel` | `quantum:run` |  | Cancel a queued/running job (QuantumJobOut) |

#### quantum_providers

Qiskit/aer adapter, IBM adapter unavailable, VQE demo. Spec maturity ceiling: `simulated`.

| Method | Path | Permission | Flags | Request / response |
|---|---|---|---|---|
| GET | `/quantum/providers` | `quantum:read` |  | Providers (numpy, qiskit-aer, IBM = unavailable w/o credentials) (list) |
| POST | `/quantum/providers/crosscheck` | `quantum:run` |  | Cross-check numpy vs qiskit-aer on a circuit (CrossCheckIn / CrossCheckOut) |
| GET | `/quantum/providers/{name}/capabilities` | `quantum:read` |  | Hardware/capability check (ProviderCapabilityOut) |
| POST | `/quantum/vqe/demo` | `quantum:run` |  | Hybrid VQE-style demo minimiser (simulation) (VqeIn / VqeOut) |

#### cognitive

Observable self-assessment and calibration; no consciousness claims. Spec maturity ceiling: `research`.

| Method | Path | Permission | Flags | Request / response |
|---|---|---|---|---|
| GET | `/cognitive/self-assessment` | `cognitive:read` |  | Self-assessment from real eval/feedback records (empty when none) (SelfAssessmentOut) |
| POST | `/cognitive/uncertainty` | `cognitive:run` |  | Heuristic uncertainty estimate (labelled) (UncertaintyIn / UncertaintyOut) |
| GET | `/cognitive/calibration` | `cognitive:read` |  | ECE/reliability from graded records (CalibrationOut) |
| POST | `/cognitive/knowledge-limits` | `cognitive:run` |  | What the knowledge base can/cannot answer (KnowledgeLimitIn / KnowledgeLimitOut) |
| POST | `/cognitive/trace-summary` | `cognitive:run` |  | Reasoning-trace SUMMARY of a run/task (never raw chain of thought) (TraceSummaryIn / TraceSummaryOut) |
| GET | `/cognitive/errors` | `cognitive:read` |  | Recognised errors from real failures (list) |
| GET | `/cognitive/research-registry` | `cognitive:read` |  | BCI/neural/cognitive-modelling registry (experimental, no hardware) (list) |
| POST | `/cognitive/research-registry` | `cognitive:run` | 201 | Add registry entry (ResearchEntryCreate / ResearchEntryOut) |

#### robotics

Adapter registry and simulated robot; real adapters unavailable. Spec maturity ceiling: `simulated`.

| Method | Path | Permission | Flags | Request / response |
|---|---|---|---|---|
| GET | `/robotics/adapters` | `robotics:read` |  | Adapters (real = unavailable; simulated labelled) (list) |
| GET | `/robotics/profiles` | `robotics:read` |  | Robot profiles (list) |
| POST | `/robotics/profiles` | `robotics:manage` | 201 | Create profile (ProfileCreate / ProfileOut) |
| GET | `/robotics/devices` | `robotics:read` |  | Devices (list) |
| POST | `/robotics/devices` | `robotics:manage` | 201 | Register device (real adapters -> 503 unavailable) (DeviceCreate / DeviceOut) |
| GET | `/robotics/devices/{id}` | `robotics:read` |  | Get device (DeviceOut) |
| DELETE | `/robotics/devices/{id}` | `robotics:manage` | 204 | Remove device |
| GET | `/robotics/devices/{id}/state` | `robotics:read` |  | Device state (dict) |
| POST | `/robotics/devices/{id}/commands` | `robotics:actuate` | 201 | Issue command: HIGH risk, bound approval required (409 approval_required) (CommandIn / CommandOut) |
| GET | `/robotics/devices/{id}/commands` | `robotics:read` |  | Command log (Page[CommandOut]) |


Route counts by module (from `routes.py`): core_auth 23, rbac 7, audit 2, observability 4, security 13, budgets 5, gateway_providers 6, gateway_routing 12, conversations 7, chat_stream 5, uploads 5, tasks 9, compute 5, memory 10, integrations 3, intelligence 1, object_storage 7, notifications 10, telemetry 3, sandbox 8, embeddings 6, hf_integration 6, rls 2, backups 9, research_sources 3, documents 7, tools 8, collab 13, agent_registry 12, agent_messages 8, agent_roster 3, agent_graph 6, agent_analytics 3, sim_core 13, sim_domains 2, experiments 15, research_lab 20, research_reports 6, knowledge_graph 14, consolidation 10, learning_validation 8, learning_sched 12, eval_bench 11, learning_reports 4, training 16, evo_pipeline 12, evo_release 10, discovery 7, innovation 10, quantum 9, quantum_providers 4, cognitive 8, robotics 10, system 7.

## 5. SSE wire format

`Content-Type: text/event-stream`, `Cache-Control: no-cache, no-transform`, `X-Accel-Buffering: no`.

```
id: <int, task streams only>
event: <type>
data: <single-line JSON>

```

* Heartbeat comment `: ping` after 15 s of silence.
* Exactly one terminal event ends a stream, then the server closes it. Do not auto-reconnect afterwards.
  * Chat: `done | stopped | error`.
  * Tasks: a `status` event with a terminal status, followed by `end`.
* Chat events: `meta`, `route {model_id,model_name,provider_kind,simulated,label}` (only if the gateway fell back before the first token; replace the model badge), `token {delta,index}`, `usage`, `done {assistant_message_id, finish_reason, usage}`, `stopped {assistant_message_id, reason}`, `error {code,message,retryable}`.
* Task events: `status`, `progress`, `step`, `log`, `result`, `error`, `end`. Reconnect with `Last-Event-ID` to replay events with a higher `seq`.
* Chat streams are not resumable. After a drop, call `GET /conversations/{id}/messages`; partial content is persisted with `status=stopped|error`.
* Closing the connection cancels upstream generation and persists the partial message as `stopped`.
* Chat and task streams use `fetch` plus a stream reader (not `EventSource`) so POST bodies and CSRF headers work; send `credentials: "include"`.

```mermaid
sequenceDiagram
  participant C as Client
  participant S as chat_stream
  participant G as gateway_routing
  participant P as Provider
  C->>S: POST /chat/stream
  S->>S: STOP check, injection scan, budget check
  S->>G: stream(messages)
  G->>P: provider call (breaker and fallback chain)
  P-->>G: chunks
  G-->>S: chunks
  S-->>C: meta, token..., usage, done
```

## 6. Examples

```bash
# Script access with a bearer token (CSRF-exempt)
curl -s -X POST http://127.0.0.1:8000/api/v1/auth/login \
  -H 'Content-Type: application/json' \
  -d '{"email":"you@example.com","password":"<password>"}' -c jar.txt

curl -N -X POST http://127.0.0.1:8000/api/v1/chat/stream \
  -b jar.txt -H 'X-CSRF-Token: <aurora_csrf cookie value>' \
  -H 'Content-Type: application/json' -d '{"conversation_id":"<uuid>","content":"Hello"}'
```

Field names in the request bodies above are illustrative; take the exact schemas from `/api/v1/openapi.json`.

## 7. Unavailable or limited capabilities (what the API will tell you)

| Capability | API behaviour |
|---|---|
| Real LLM | Only a configured provider answers; otherwise `local_fallback` answers with `simulated=true` |
| Temporal | `AURORA_WORKFLOW_ENGINE=temporal` refuses to start the engine (`WorkflowEngineUnavailable`); no silent fallback |
| Neural embeddings, `sentence-transformers`, cross-encoder | `GET /embeddings/providers` lists them with `availability=unavailable`; the default `local_hash` is labelled non-neural |
| pgvector, Postgres RLS | `GET /embeddings/pgvector-spec` and `GET /rls/status` describe them; nothing is applied (`executed_against_postgres=false`) |
| Neo4j graph backend | `GET /knowledge-graph/backends` (see 4.2) reports `unavailable`; the SQL graph is used |
| Live research APIs, HF Hub, S3 | stub-tested; live results unverified; failures return a `SourceStatus`/`unavailable`, never data |
| Container sandbox | `GET /sandbox/capabilities` reports `unavailable` without docker; `isolation=strict` runs are `refused` |
| GPU trainer, MuJoCo, Isaac, IBM Quantum, real robot adapters (`ros2`, `serial`) | listed as unavailable/not_configured; device creation for real adapters returns 503 |
| Cloud GPU executor | unavailable unless `AURORA_CLOUD_GPU_*` is set |
| SSO, email delivery | not available |
| Task kinds `learning.source_scan`, `learning.report`, `research.report`, `evo.*` | not registered; `GET /learning/workflows` marks dependent workflows `available=false` |

A module that failed to import is marked `error` (or `skipped` when it has no router) in `GET /health/modules` and its routes are not mounted (a request then gets the framework's 404); `AURORA_STRICT_MODULES=true` aborts startup instead.

## 8. Versioning and change policy

Additive changes (new optional fields or routes) are non-breaking. Renames and removals require updating all consumers and the contract. All routes are under `/api/v1`. Tables are created by `create_all` in dev; Alembic revisions `0001` (initial) and `0002` (Phase 2-9) exist and are tested up/down on SQLite only; the route table is regenerated with `make contract` and a conformance test (`tests/test_contract_conformance.py`) compares it with the mounted routes.
