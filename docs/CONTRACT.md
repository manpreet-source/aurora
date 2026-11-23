# Aurora Contract (Phase 1 + Phases 2-9)

Authoritative for every agent. Schemas live in `backend/aurora/contracts/*.py`; the route table is
`backend/aurora/contracts/routes.py` (section 6 below is **generated** from it: `make contract`). If this document and
the code disagree, the code in `contracts/` wins and this document gets fixed. Contracts change only by the process in
section 14.

## 0. Honesty rule (non-negotiable)

Aurora does not claim capabilities it does not have. Every capability carries a maturity (`implemented | partial |
simulated | planned | research`). The deterministic local fallback model is **labelled** ("local-fallback
(deterministic, not an LLM)", `simulated=true` on every message/usage row it produces, badge in the UI). Missing
infrastructure (Postgres, Redis, Docker, GPU/CUDA, cloud executor) is reported as `unavailable`/`not_configured`,
never faked. Dashboard numbers come from real state or are omitted (`null` + listed in `unavailable`).

## 1. Environment facts (audited 2026-11-19, `docs/hardware.json`)

| Item | Fact |
|---|---|
| Machine | Apple M5, 10 cores, 16 GB RAM, macOS (arm64), 239 GB free disk |
| GPU | Apple integrated (Metal). No CUDA/NVIDIA. |
| Python | System 3.9.6 (do not use). **Project venv: `/Users/adquark/Documents/Aurora/.venv`, CPython 3.12.14** (uv-managed). Code targets >=3.11 (`X \| Y` unions, `StrEnum`, `datetime.UTC` are fine). |
| Node | v24.21.0, npm 11.19.0. Next 16.4.6, React 19.3.1, Tailwind 4.3.5, TypeScript 5.9.3. |
| Absent | docker, postgres, redis, ollama, vLLM, any GPU backend. Default DB = SQLite file. |
| Ports | API **8000**, web **3000**. Web proxies `/api/v1/*` to `AURORA_API_ORIGIN` (default `http://127.0.0.1:8000`) via `next.config.ts` rewrites so the httpOnly cookie is same-origin. |

Run: `make api` / `make web` / `make test` / `make lint` / `make build`. Always use `.venv/bin/...`, never system python.

## 2. Repository layout

```
backend/
  pyproject.toml  alembic.ini  alembic/  requirements.lock.txt
  aurora/
    __init__ config db deps errors ids clock registry pagination sse idempotency modules main   <- scaffold (architect)
    contracts/            common rbac auth audit observability security budgets gateway conversations tasks compute memory integrations system intelligence routes
    <module>/             models.py service.py router.py [hooks.py] [other files]     (one dir per module in section 8)
  tests/
    conftest.py test_scaffold.py test_contracts.py test_contract_conformance.py        <- scaffold
    <module>/test_*.py                                                                 <- module owner
apps/web/                 Next.js 16 App Router + Tailwind 4 (see section 10)
docs/                     CONTRACT.md hardware.json
scripts/                  gen_contract_routes.py  (hardware_report.py is owned by the compute agent)
```

## 3. Backend architecture rules

1. **Sync stack.** SQLAlchemy 2.x sync sessions, `def` (not `async def`) route handlers (FastAPI runs them in a
   threadpool), `httpx.Client` for upstream calls, generators for SSE. Rationale: SQLite + simple correctness; the
   workflow runner uses threads. Do not mix in async DB access.
2. **Module layout.** `backend/aurora/<module>/{models.py,service.py,router.py}`. `router.py` exposes
   `router = APIRouter(tags=["<module>"])` with **no prefix** (main mounts it at `/api/v1`; write paths exactly as in
   the route table). Routers are thin: validate, authorise, call `service.py`, shape the response. Business logic and
   all DB access live in `service.py`. Optional `hooks.py` may define `install(app)` (called at app creation; may add
   middleware / exception handlers / register overview contributors / set `app.state.*`), `on_startup(app)`,
   `on_shutdown(app)`.
3. **Auto-discovery** (`aurora.main`): for each name in `aurora.modules.MODULES` it imports `aurora.<m>.models`,
   `aurora.<m>.router` (mounts `router`), `aurora.<m>.hooks`. A module with no `router.py` is skipped with a logged
   WARNING; an import error is logged as ERROR and the module is marked `error` (set `AURORA_STRICT_MODULES=true` to
   abort instead). Status: `app.state.module_status`. **Module owners must keep their module importable at all times**
   and run `pytest` with `AURORA_STRICT_MODULES` effectively on for their module (their tests assert `status == loaded`).
4. **Models.** Subclass `aurora.db.Base` with `IdMixin` (UUID pk), `TimestampMixin` (`created_at/updated_at`,
   tz-aware UTC), and `TenantMixin` for **every** tenant-owned table (no FK on `tenant_id`; `tenants` is core_auth's).
   Use `Mapped[...]` typing; JSON columns are `Mapped[dict[str, Any]]`. Table names: `<module>_<noun>` (e.g.
   `tasks_task`, `memory_record`). Tables are created by `create_all` at startup in Phase 1; baseline Alembic revision
   `0001_initial_schema` exists (`backend/alembic/versions`, tested up/down on SQLite by `tests/migrations`); only the baseline exists, so
   there is no tested upgrade path between schema versions yet and Postgres is untested locally.
5. **Tenant isolation.** Routers use `Depends(get_tenant_db)` (session auto-filters every SELECT of `TenantMixin` models
   to the caller's tenant and stamps/validates tenant on insert) and still filter explicitly in service code when
   querying by id. Background threads / SSE generators open their own `session_scope(factory, tenant_id=...)` (the
   request session may be closed by then). Cross-tenant system work (audit verification sweeps, recovery) uses an
   un-tenanted session and must be explicit about it. Every module ships an isolation test.
6. **Auth.** Protect routes with `Depends(require_permissions("<perm>"))` (returns `AuthContext`) from `aurora.deps`;
   "any authenticated user" routes use `Depends(get_auth_context)`. Permission catalogue + default role grants:
   `contracts/rbac.py` (`owner` = `*`). Ownership rules: conversations/uploads/memory(non-shared)/tasks are per-user
   unless the caller holds the `*:read_all` / `tasks:manage` / `memory:manage` permission.
7. **Layering (who may import whom).** A module may import `aurora.<lower-layer module>.service` only (never another
   module's router/models directly, except an ORM model read inside the same layer pair listed). Core scaffold modules
   and `contracts` may be imported by anyone. Lower -> higher imports are forbidden.
   Phase 2-9 modules follow the single ordered list in section 15.1 instead (earlier module = lower layer).
   `L1: audit` -> `L2: core_auth, observability` -> `L3: rbac` -> `L4: security, budgets, gateway_providers`
   -> `L5: gateway_routing, uploads, compute, memory, tasks` -> `L6: conversations, chat_stream, integrations`
   -> `L7: system`. Lazy/optional wiring that crosses layers goes through `aurora.registry` or `app.state`
   (e.g. overview contributors). `core_auth` resolves custom roles via a lazy `aurora.rbac.service` import with a fallback
   to `DEFAULT_ROLE_PERMISSIONS` so it works without rbac loaded.
8. **Audit.** Every mutating endpoint and every security-relevant event calls `audit.service.record(...)` (section 9) in
   the same transaction. Never log or audit secrets, passwords, API keys, or full message bodies (hash/size instead).
9. **Security gate.** Any action that executes something, spends money, contacts an external host, or changes
   security-relevant state calls `security.service.require_allowed(...)` first. Any external/untrusted text entering a
   prompt, memory, or tool (uploads, memory retrieval, tool output, model output) is scanned by
   `security.service.scan_text` and, if used in a prompt, wrapped as *data* (delimited, labelled untrusted) -- untrusted
   content never grants permissions or alters policy. STOP (`security.service.assert_not_stopped`) is checked before
   every generation, task start, and between task steps.
10. **Secrets.** Provider API keys are Fernet-encrypted at rest (key from `AURORA_ENCRYPTION_KEY` or derived from
    `AURORA_SECRET_KEY`), never returned by any endpoint (`has_api_key` only), never logged. Provider `base_url` is
    validated (http/https only; link-local / cloud-metadata ranges such as `169.254.0.0/16` rejected; localhost and
    private LAN allowed because local vLLM/Ollama are legitimate).
11. **Time & ids.** `aurora.clock.utcnow()` only; `aurora.ids.new_id()` (UUID4). No `datetime.utcnow()`, no `uuid.uuid1`.
12. **No stubs pretending to work.** A feature that is not implemented returns `501 not_implemented` (error envelope) or
    is simply absent and marked in `/system/modules`.

## 4. Cross-cutting API conventions

* **Prefix** `/api/v1`. OpenAPI at `/api/v1/openapi.json`, docs at `/docs` (non-prod). `GET /healthz` is scaffold liveness.
* **IDs** are UUID strings. Path params typed `uuid.UUID`.
* **Tenancy**: every request is bound to exactly one tenant from the JWT; clients never send a tenant id.
* **Errors**: every non-2xx JSON body is
  `{"error": {"code": "snake_case", "message": "human readable", "details": <object|null>, "request_id": "<hex>"}}`.
  Codes (see `aurora/errors.py`): `bad_request 400`, `unauthorized 401`, `auth_unavailable 401`, `forbidden 403`,
  `permission_denied 403`, `policy_denied 403`, `tenant_mismatch 403`, `not_found 404`, `conflict 409`,
  `approval_required 409` (details.approval_id), `idempotency_key_reuse 409`, `payload_too_large 413`,
  `unsupported_media_type 415`, `validation_error 422` (details.errors[{loc,msg,type}]), `injection_blocked 422`,
  `system_stopped 423`, `rate_limited 429`, `budget_exceeded 429`, `internal_error 500` (no internals leaked),
  `not_implemented 501`, `upstream_error 502`, `unavailable 503`. Raise the `AppError` subclasses; never `HTTPException`.
  Every response carries `X-Request-ID` (inbound header honoured, <=64 chars).
* **Pagination**: lists use `?limit=1..200` (default 50) & `?cursor=<opaque>`; response `{"items": [...],
  "next_cursor": "<opaque>|null"}`. Default order newest first (`created_at DESC, id DESC`) via
  `aurora.pagination.paginate`; message lists order oldest-first (documented per route). Small unbounded sets (roles,
  policies, providers) return plain arrays.
* **Idempotency**: routes marked `Idempotency-Key` accept that header (<=128 chars). Same key + same body within 24h
  replays the stored response with `Idempotent-Replayed: true`; same key + different body -> `409 idempotency_key_reuse`.
  Implementation: `aurora.idempotency.IdempotencyGuard`.
* **Request bodies** reject unknown fields (`RequestSchema`, 422). Responses may gain fields (clients must ignore unknown).
* **Datetimes** ISO-8601 UTC with `Z`/offset. **Money** is float USD (`cost_usd`). **Tokens** are ints.
* **Rate limiting**: in-process sliding-window limiters only (not shared across workers): POST /security/scan 60/min and
  POST /security/evaluate 120/min per tenant+user (429 `rate_limited`), plus login throttling in core_auth ( 5 failures/15 min/account+IP ->
  429 `rate_limited` with `Retry-After`).

## 5. Auth scheme (core_auth owns; everyone consumes `AuthContext`)

* Passwords: Argon2id (`argon2-cffi` defaults), min length 10. Login is constant-time vs. unknown email.
* Access token: JWT HS256, claims `sub` (user id), `tid` (tenant id), `sid` (session id), `iss=aurora`, `iat`, `exp`
  (15 min), `jti`. Roles/permissions are **not** in the token; they are loaded per request (cache <=30 s) so role
  changes and deactivation take effect immediately.
* Cookies (all `Path=/`, `SameSite=Lax`, `Secure` when `AURORA_COOKIE_SECURE`): `aurora_access` (httpOnly, JWT),
  `aurora_refresh` (httpOnly, `Path=/api/v1/auth`, opaque 256-bit random; only its SHA-256 is stored; rotated on every
  refresh; reuse of a rotated token revokes the whole session family), `aurora_csrf` (readable, random).
* CSRF: for cookie-authenticated unsafe methods (POST/PUT/PATCH/DELETE) the client sends `X-CSRF-Token` equal to the
  `aurora_csrf` cookie (double submit; value also returned as `csrf_token` in `SessionOut`). Requests authenticated with
  `Authorization: Bearer <access JWT>` are exempt (used by tests/scripts).
* `POST /auth/register` is allowed when `AURORA_ALLOW_REGISTRATION=true`: creates a tenant and an `owner` user.
  Further users are created by `POST /users` (users:manage). Deactivated users fail auth immediately.
* Resolver: core_auth calls `aurora.deps.set_auth_resolver(fn)` in `hooks.install`. Frontend auth state is derived from
  `GET /auth/me`; the Next proxy only sees the access cookie (refresh is `Path=/api/v1/auth`), so it never redirects protected pages; on `401` the api-client calls `/auth/refresh` once, then redirects to `/login`.
* SSE endpoints authenticate with the same cookies (EventSource/fetch with `credentials: "include"`); the chat/tasks
  streams are `fetch`-based so CSRF headers can be sent on POST.

## 6. Route tables

All paths are `/api/v1<path>`. "Auth" is the required permission; "any user" = authenticated; "public" = none.
Schema names refer to `backend/aurora/contracts/`. Generated -- do not edit by hand.

<!-- ROUTES:BEGIN -->

#### core_auth

| Method | Path | Auth | Request | Response | Notes |
|---|---|---|---|---|---|
| POST | `/api/v1/auth/register` | public | RegisterIn | SessionOut (201) | Create tenant + owner (if allow_registration) |
| POST | `/api/v1/auth/login` | public | LoginIn | SessionOut (200) | Login; sets httpOnly cookies |
| POST | `/api/v1/auth/refresh` | public | - | SessionOut (200) | Rotate refresh token (cookie), new access cookie |
| POST | `/api/v1/auth/logout` | public | - | empty (204) | Revoke session, clear cookies |
| GET | `/api/v1/auth/me` | any user | - | MeOut (200) | Current identity + permissions |
| POST | `/api/v1/auth/password` | any user | PasswordChangeIn | empty (204) | Change own password (revokes other sessions) |
| GET | `/api/v1/users` | `users:read` | - | Page[UserOut] (200) | List users; query: `limit,cursor,q` |
| POST | `/api/v1/users` | `users:manage` | UserCreate | UserOut (201) | Create user in tenant; Idempotency-Key |
| GET | `/api/v1/users/{id}` | `users:read` | - | UserOut (200) | Get user |
| PATCH | `/api/v1/users/{id}` | `users:manage` | UserUpdate | UserOut (200) | Update/deactivate user |
| GET | `/api/v1/auth/mfa` | any user | - | MfaStatusOut (200) | Own MFA status |
| POST | `/api/v1/auth/mfa/enroll` | any user | - | MfaEnrollOut (201) | Begin TOTP enrolment (inactive until verified) |
| POST | `/api/v1/auth/mfa/verify` | any user | MfaVerifyIn | MfaVerifyOut (200) | Verify first code -> MFA enabled; returns recovery codes once |
| POST | `/api/v1/auth/mfa/disable` | any user | MfaDisableIn | empty (204) | Disable MFA (password + code) |
| POST | `/api/v1/auth/mfa/recovery-codes` | any user | MfaVerifyIn | RecoveryCodesOut (200) | Regenerate recovery codes (needs a valid TOTP code) |
| POST | `/api/v1/auth/password/forgot` | public | ForgotPasswordIn | Ok (202) | Request reset (always 202; no user enumeration; delivered via notifications, no real email) |
| POST | `/api/v1/auth/password/reset` | public | ResetPasswordIn | empty (204) | Reset with single-use expiring token |
| GET | `/api/v1/auth/sessions` | any user | - | list[SessionInfoOut] (200) | Own sessions |
| DELETE | `/api/v1/auth/sessions/{id}` | any user | - | empty (204) | Revoke own session |
| GET | `/api/v1/users/{id}/sessions` | `users:manage` | - | list[SessionInfoOut] (200) | A user's sessions |
| POST | `/api/v1/users/{id}/sessions/revoke-all` | `users:manage` | - | empty (204) | Revoke all of a user's sessions |
| GET | `/api/v1/auth/lockouts` | `users:manage` | - | list[LockoutOut] (200) | Accounts/IPs currently throttled (review) |
| POST | `/api/v1/auth/lockouts/{id}/clear` | `users:manage` | - | empty (204) | Clear a lockout (audited) |

#### rbac

| Method | Path | Auth | Request | Response | Notes |
|---|---|---|---|---|---|
| GET | `/api/v1/rbac/permissions` | `rbac:read` | - | list[PermissionOut] (200) | Permission catalogue |
| GET | `/api/v1/rbac/roles` | `rbac:read` | - | list[RoleOut] (200) | Built-in + custom roles |
| POST | `/api/v1/rbac/roles` | `rbac:manage` | RoleCreate | RoleOut (201) | Create custom role |
| PATCH | `/api/v1/rbac/roles/{id}` | `rbac:manage` | RoleUpdate | RoleOut (200) | Edit custom role |
| DELETE | `/api/v1/rbac/roles/{id}` | `rbac:manage` | - | empty (204) | Delete custom role (not in use) |
| GET | `/api/v1/rbac/users/{user_id}/roles` | `rbac:read` | - | UserRolesOut (200) | User roles |
| PUT | `/api/v1/rbac/users/{user_id}/roles` | `rbac:manage` | UserRolesIn | UserRolesOut (200) | Replace user roles (cannot remove last owner) |

#### audit

| Method | Path | Auth | Request | Response | Notes |
|---|---|---|---|---|---|
| GET | `/api/v1/audit/events` | `audit:read` | - | Page[AuditEventOut] (200) | Query audit log (newest first); query: `limit,cursor,actor_id,action,resource_type,resource_id,outcome,since,until` |
| GET | `/api/v1/audit/verify` | `audit:read` | - | AuditVerifyOut (200) | Verify the tenant hash chain |

#### observability

| Method | Path | Auth | Request | Response | Notes |
|---|---|---|---|---|---|
| GET | `/api/v1/health/live` | public | - | LiveOut (200) | Liveness |
| GET | `/api/v1/health/ready` | public | - | ReadyOut (200) | Readiness with dependency checks |
| GET | `/api/v1/health/modules` | `observability:read` | - | list[ModuleHealthOut] (200) | Loaded/skipped backend modules |
| GET | `/api/v1/metrics` | `observability:read` | - | - (200) | Prometheus text exposition (text/plain) |

#### security

| Method | Path | Auth | Request | Response | Notes |
|---|---|---|---|---|---|
| GET | `/api/v1/security/overview` | `security:read` | - | SecurityOverview (200) | Security summary |
| GET | `/api/v1/security/policies` | `security:read` | - | list[PolicyOut] (200) | List policies |
| POST | `/api/v1/security/policies` | `security:manage` | PolicyCreate | PolicyOut (201) | Create policy |
| PATCH | `/api/v1/security/policies/{id}` | `security:manage` | PolicyUpdate | PolicyOut (200) | Edit policy |
| POST | `/api/v1/security/evaluate` | `security:read` | EvaluateIn | DecisionOut (200) | Evaluate an action against policy (creates approval if needed); per-process limit 120/min per tenant+user, 429 rate_limited |
| GET | `/api/v1/security/approvals` | `security:read` | - | Page[ApprovalOut] (200) | List approvals; query: `limit,cursor,status` |
| GET | `/api/v1/security/approvals/{id}` | `security:read` | - | ApprovalOut (200) | Get approval |
| POST | `/api/v1/security/approvals/{id}/decide` | `security:approve` | ApprovalDecisionIn | ApprovalOut (200) | Approve/reject (requester cannot self-approve high+) |
| GET | `/api/v1/security/stop` | `security:read` | - | StopStateOut (200) | STOP state |
| POST | `/api/v1/security/stop` | `security:stop` | StopIn | StopStateOut (200) | Engage STOP |
| POST | `/api/v1/security/stop/release` | `security:stop` | - | StopStateOut (200) | Release STOP |
| POST | `/api/v1/security/scan` | `security:read` | ScanIn | ScanOut (200) | Injection scan of text; per-process limit 60/min per tenant+user, 429 rate_limited |
| GET | `/api/v1/security/findings` | `security:read` | - | Page[FindingRecordOut] (200) | Recorded scan findings; query: `limit,cursor,verdict` |

#### budgets

| Method | Path | Auth | Request | Response | Notes |
|---|---|---|---|---|---|
| GET | `/api/v1/budgets` | `budgets:read` | - | list[BudgetOut] (200) | List budgets with usage |
| POST | `/api/v1/budgets` | `budgets:manage` | BudgetCreate | BudgetOut (201) | Create budget |
| PATCH | `/api/v1/budgets/{id}` | `budgets:manage` | BudgetUpdate | BudgetOut (200) | Edit budget |
| DELETE | `/api/v1/budgets/{id}` | `budgets:manage` | - | empty (204) | Delete budget |
| POST | `/api/v1/budgets/check` | `budgets:read` | BudgetCheckIn | BudgetCheckOut (200) | Dry-run budget check |

#### gateway_providers

| Method | Path | Auth | Request | Response | Notes |
|---|---|---|---|---|---|
| GET | `/api/v1/providers` | `providers:read` | - | list[ProviderOut] (200) | List providers (no secrets) |
| POST | `/api/v1/providers` | `providers:manage` | ProviderCreate | ProviderOut (201) | Create provider; Idempotency-Key |
| GET | `/api/v1/providers/{id}` | `providers:read` | - | ProviderOut (200) | Get provider |
| PATCH | `/api/v1/providers/{id}` | `providers:manage` | ProviderUpdate | ProviderOut (200) | Update provider |
| DELETE | `/api/v1/providers/{id}` | `providers:manage` | - | empty (204) | Delete provider (not the local fallback) |
| POST | `/api/v1/providers/{id}/test` | `providers:manage` | - | ProviderTestOut (200) | Live connectivity test |

#### gateway_routing

| Method | Path | Auth | Request | Response | Notes |
|---|---|---|---|---|---|
| GET | `/api/v1/models` | `models:read` | - | list[ModelOut] (200) | Model registry; query: `provider_id,enabled,capability` |
| POST | `/api/v1/models` | `models:manage` | ModelCreate | ModelOut (201) | Register model manually |
| PATCH | `/api/v1/models/{id}` | `models:manage` | ModelUpdate | ModelOut (200) | Edit model |
| DELETE | `/api/v1/models/{id}` | `models:manage` | - | empty (204) | Remove model |
| POST | `/api/v1/models/{id}/test` | `models:manage` | - | ProviderTestOut (200) | Non-spending connectivity test of one model (additive) |
| POST | `/api/v1/models/discover` | `models:manage` | - | DiscoveryOut (200) | Discover models from all enabled providers |
| GET | `/api/v1/routing/policy` | `models:read` | - | RoutingPolicyOut (200) | Routing policy |
| PUT | `/api/v1/routing/policy` | `models:manage` | RoutingPolicyUpdate | RoutingPolicyOut (200) | Update routing policy |
| POST | `/api/v1/routing/resolve` | `models:read` | ResolveIn | RouteDecision (200) | Explain which model would serve a request |
| GET | `/api/v1/routing/circuits` | `models:read` | - | list[CircuitOut] (200) | Circuit breaker states |
| GET | `/api/v1/usage/summary` | `budgets:read` | - | UsageSummary (200) | Usage aggregates; query: `since,until,group_by=model|provider|day|none` |
| GET | `/api/v1/usage/timeseries` | `budgets:read` | - | list[UsagePoint] (200) | Daily usage points; query: `days=1..90` |

#### conversations

| Method | Path | Auth | Request | Response | Notes |
|---|---|---|---|---|---|
| GET | `/api/v1/conversations` | `chat:use` | - | Page[ConversationOut] (200) | List own conversations; query: `limit,cursor,archived,pinned,q(title)` |
| POST | `/api/v1/conversations` | `chat:use` | ConversationCreate | ConversationOut (201) | Create conversation; Idempotency-Key |
| GET | `/api/v1/conversations/search` | `chat:use` | - | Page[SearchHit] (200) | Full-text search messages (own); query: `q (required),limit,cursor` |
| GET | `/api/v1/conversations/{id}` | `chat:use` | - | ConversationOut (200) | Get conversation |
| PATCH | `/api/v1/conversations/{id}` | `chat:use` | ConversationUpdate | ConversationOut (200) | Rename/pin/archive |
| DELETE | `/api/v1/conversations/{id}` | `chat:use` | - | empty (204) | Soft delete |
| GET | `/api/v1/conversations/{id}/messages` | `chat:use` | - | Page[MessageOut] (200) | Messages, oldest first; query: `limit,cursor (cursor pages forward in time)` |

#### chat_stream

| Method | Path | Auth | Request | Response | Notes |
|---|---|---|---|---|---|
| POST | `/api/v1/chat/stream` | `chat:use` | ChatStreamIn | SSE stream (200) | Send message, stream assistant reply (SSE); **SSE** |
| POST | `/api/v1/chat/stop` | `chat:use` | ChatStopIn | ChatStopOut (200) | Stop an in-flight generation |
| POST | `/api/v1/chat/messages/{id}/retry` | `chat:use` | - | SSE stream (200) | Regenerate an assistant message (SSE); **SSE** |
| POST | `/api/v1/chat/messages/{id}/feedback` | `chat:use` | FeedbackIn | FeedbackOut (200) | Thumbs up/down + comment |
| GET | `/api/v1/chat/conversations/{id}/export` | `chat:use` | - | - (200) | Export conversation (attachment); query: `format=json|markdown` |

#### uploads

| Method | Path | Auth | Request | Response | Notes |
|---|---|---|---|---|---|
| POST | `/api/v1/uploads` | `chat:use` | - | UploadOut (201) | Multipart upload (fields: file, purpose?) |
| GET | `/api/v1/uploads` | `chat:use` | - | Page[UploadOut] (200) | List own uploads; query: `limit,cursor,purpose` |
| GET | `/api/v1/uploads/{id}` | `chat:use` | - | UploadOut (200) | Upload metadata |
| GET | `/api/v1/uploads/{id}/content` | `chat:use` | - | - (200) | Download (attachment, nosniff) |
| DELETE | `/api/v1/uploads/{id}` | `chat:use` | - | empty (204) | Delete upload + file |

#### tasks

| Method | Path | Auth | Request | Response | Notes |
|---|---|---|---|---|---|
| GET | `/api/v1/tasks/kinds` | `tasks:read` | - | list[TaskKindOut] (200) | Registered task kinds |
| GET | `/api/v1/tasks/stats` | `tasks:read` | - | TaskStats (200) | Aggregates |
| POST | `/api/v1/tasks` | `tasks:create` | TaskCreate | TaskOut (202) | Submit task (202); Idempotency-Key |
| GET | `/api/v1/tasks` | `tasks:read` | - | Page[TaskOut] (200) | List tasks; query: `limit,cursor,status,kind,q` |
| GET | `/api/v1/tasks/{id}` | `tasks:read` | - | TaskDetail (200) | Task + steps |
| POST | `/api/v1/tasks/{id}/cancel` | `tasks:create` | - | TaskOut (200) | Cancel (cooperative) |
| POST | `/api/v1/tasks/{id}/resume` | `tasks:create` | - | TaskOut (200) | Resume paused/interrupted/failed from checkpoint |
| GET | `/api/v1/tasks/{id}/events` | `tasks:read` | - | list[TaskEventOut] (200) | Event log; query: `after_seq,limit` |
| GET | `/api/v1/tasks/{id}/events/stream` | `tasks:read` | - | SSE stream (200) | Live events (SSE, Last-Event-ID resume); **SSE** |

#### compute

| Method | Path | Auth | Request | Response | Notes |
|---|---|---|---|---|---|
| GET | `/api/v1/compute/hardware` | `compute:read` | - | HardwareOut (200) | Detected hardware |
| GET | `/api/v1/compute/status` | `compute:read` | - | ComputeStatusOut (200) | Live utilisation |
| GET | `/api/v1/compute/limits` | `compute:read` | - | ComputeLimits (200) | Limits |
| PUT | `/api/v1/compute/limits` | `compute:manage` | ComputeLimitsUpdate | ComputeLimits (200) | Update limits |
| POST | `/api/v1/compute/decide` | `compute:read` | WorkloadIn | PlacementDecision (200) | Local/cloud/queue/deny placement |

#### memory

| Method | Path | Auth | Request | Response | Notes |
|---|---|---|---|---|---|
| POST | `/api/v1/memory/records` | `memory:write` | MemoryCreate | MemoryRecordOut (201) | Create record (poisoning guard may quarantine); Idempotency-Key |
| GET | `/api/v1/memory/records` | `memory:read` | - | Page[MemoryRecordOut] (200) | List records; query: `limit,cursor,kind,verification,status,tag,q` |
| GET | `/api/v1/memory/records/{id}` | `memory:read` | - | MemoryRecordOut (200) | Get record |
| PATCH | `/api/v1/memory/records/{id}` | `memory:write` | MemoryUpdate | MemoryRecordOut (200) | Edit (re-scans content) |
| DELETE | `/api/v1/memory/records/{id}` | `memory:write` | - | empty (204) | Delete |
| POST | `/api/v1/memory/records/{id}/verify` | `memory:manage` | VerifyIn | MemoryRecordOut (200) | Set verification state |
| POST | `/api/v1/memory/records/{id}/release` | `memory:manage` | - | MemoryRecordOut (200) | Release from quarantine |
| POST | `/api/v1/memory/search` | `memory:read` | SearchIn | list[SearchHitOut] (200) | Hybrid retrieval |
| GET | `/api/v1/memory/stats` | `memory:read` | - | MemoryStats (200) | Counts |
| POST | `/api/v1/memory/purge-expired` | `memory:manage` | - | Ok (200) | Purge expired records |

#### integrations

| Method | Path | Auth | Request | Response | Notes |
|---|---|---|---|---|---|
| GET | `/api/v1/integrations` | `integrations:read` | - | list[IntegrationOut] (200) | All integrations with honest status |
| GET | `/api/v1/integrations/{key}` | `integrations:read` | - | IntegrationOut (200) | One integration |
| POST | `/api/v1/integrations/{key}/test` | `integrations:test` | - | IntegrationTestOut (200) | Run live test |

#### intelligence

| Method | Path | Auth | Request | Response | Notes |
|---|---|---|---|---|---|
| GET | `/api/v1/intelligence/modules` | `system:read` | - | list[IntelligenceModuleOut] (200) | Registered intelligence modules (empty in Phase 1) |

#### object_storage

| Method | Path | Auth | Request | Response | Notes |
|---|---|---|---|---|---|
| GET | `/api/v1/storage/status` | `storage:read` | - | StorageStatusOut (200) | Backend status (S3 = unverified) |
| GET | `/api/v1/storage/objects` | `storage:read` | - | Page[StorageObjectOut] (200) | List objects (tenant prefix); query: `limit,cursor,namespace` |
| POST | `/api/v1/storage/objects` | `storage:manage` | PutObjectIn | StorageObjectOut (201) | Put object (base64) |
| POST | `/api/v1/storage/verify` | `storage:manage` | - | StorageVerifyOut (200) | Verify checksums of stored objects |
| GET | `/api/v1/storage/objects/{id}` | `storage:read` | - | StorageObjectOut (200) | Object metadata |
| GET | `/api/v1/storage/objects/{id}/download` | `storage:read` | - | - (200) | Download (raw, attachment, nosniff) |
| DELETE | `/api/v1/storage/objects/{id}` | `storage:manage` | - | empty (204) | Delete |

#### notifications

| Method | Path | Auth | Request | Response | Notes |
|---|---|---|---|---|---|
| GET | `/api/v1/notifications` | any user | - | Page[NotificationOut] (200) | Own inbox; query: `limit,cursor,unread,kind` |
| GET | `/api/v1/notifications/unread-count` | any user | - | UnreadCountOut (200) | Own unread count |
| POST | `/api/v1/notifications/read-all` | any user | - | Ok (200) | Mark all own as read |
| GET | `/api/v1/notifications/preferences` | any user | - | PreferencesOut (200) | Own preferences |
| PUT | `/api/v1/notifications/preferences` | any user | PreferencesIn | PreferencesOut (200) | Update own preferences |
| GET | `/api/v1/notifications/webhooks` | `notifications:manage` | - | list[WebhookOut] (200) | Webhooks (secrets never returned) |
| POST | `/api/v1/notifications/webhooks` | `notifications:manage` | WebhookCreate | WebhookOut (201) | Create webhook (SSRF-checked, HMAC-signed deliveries) |
| POST | `/api/v1/notifications/{id}/read` | any user | - | NotificationOut (200) | Mark one own notification read |
| DELETE | `/api/v1/notifications/webhooks/{id}` | `notifications:manage` | - | empty (204) | Delete webhook |
| POST | `/api/v1/notifications/webhooks/{id}/test` | `notifications:manage` | - | WebhookTestOut (200) | Send a signed test delivery |

#### telemetry

| Method | Path | Auth | Request | Response | Notes |
|---|---|---|---|---|---|
| GET | `/api/v1/telemetry/status` | `observability:read` | - | TelemetryStatusOut (200) | OTel/Prometheus/GPU status (no-op when unset) |
| GET | `/api/v1/telemetry/gpu` | `observability:read` | - | GpuMetricsOut (200) | GPU metrics (unavailable without nvidia-smi) |
| GET | `/api/v1/telemetry/metrics` | `observability:read` | - | - (200) | Prometheus text incl. extension metrics (text/plain) |

#### sandbox

| Method | Path | Auth | Request | Response | Notes |
|---|---|---|---|---|---|
| GET | `/api/v1/sandbox/capabilities` | `sandbox:read` | - | SandboxCapabilitiesOut (200) | Backends, guarantees AND non-guarantees |
| POST | `/api/v1/sandbox/analyze` | `sandbox:run` | AnalyzeIn | StaticAnalysisOut (200) | Static analysis only (ruff/bandit/builtin); no execution |
| POST | `/api/v1/sandbox/runs` | `sandbox:run` | SandboxRunIn | SandboxRunOut (201) | Run code in the sandbox (policy `sandbox.run.<purpose>`; strict isolation refused when unattainable) |
| GET | `/api/v1/sandbox/runs` | `sandbox:read` | - | Page[SandboxRunOut] (200) | List runs; query: `limit,cursor,status,purpose` |
| GET | `/api/v1/sandbox/runs/{id}` | `sandbox:read` | - | SandboxRunOut (200) | Get run with logs |
| GET | `/api/v1/sandbox/runs/{id}/artifacts` | `sandbox:read` | - | list[SandboxArtifactOut] (200) | Artifacts |
| GET | `/api/v1/sandbox/runs/{id}/artifacts/{name}` | `sandbox:read` | - | - (200) | Download artifact (raw, attachment, nosniff) |
| DELETE | `/api/v1/sandbox/runs/{id}` | `sandbox:manage` | - | empty (204) | Delete run + artifacts |

#### embeddings

| Method | Path | Auth | Request | Response | Notes |
|---|---|---|---|---|---|
| GET | `/api/v1/embeddings/providers` | `embeddings:read` | - | list[EmbeddingProviderOut] (200) | Providers with honest availability (local hash is labelled non-neural) |
| POST | `/api/v1/embeddings/embed` | `embeddings:read` | EmbedIn | EmbedOut (200) | Embed texts |
| POST | `/api/v1/embeddings/rerank` | `embeddings:read` | RerankIn | RerankOut (200) | Rerank candidates (lexical fallback is labelled) |
| GET | `/api/v1/embeddings/stats` | `embeddings:read` | - | VectorStatsOut (200) | Stored vectors by model/dim/version + stale count |
| POST | `/api/v1/embeddings/reembed` | `embeddings:manage` | ReembedIn | TaskRefOut (202) | Start re-embed task (embeddings.reembed) |
| GET | `/api/v1/embeddings/pgvector-spec` | `embeddings:read` | - | PgvectorSpecOut (200) | pgvector column/index spec (never applied here) |

#### hf_integration

| Method | Path | Auth | Request | Response | Notes |
|---|---|---|---|---|---|
| GET | `/api/v1/hf/status` | `hf:read` | - | HFStatusOut (200) | Hub status (live = unverified) |
| GET | `/api/v1/hf/models/search` | `hf:read` | - | list[HFModelOut] (200) | Search model metadata; query: `q,pipeline_tag,limit` |
| GET | `/api/v1/hf/models/detail` | `hf:read` | - | HFModelOut (200) | One repo's metadata + licence warnings; query: `repo_id` |
| POST | `/api/v1/hf/download-plans` | `hf:manage` | DownloadPlanCreate | DownloadPlanOut (201) | Create a download PLAN (no download; approval required before any future fetch) |
| GET | `/api/v1/hf/download-plans` | `hf:read` | - | Page[DownloadPlanOut] (200) | List plans; query: `limit,cursor` |
| POST | `/api/v1/hf/endpoints/check` | `hf:manage` | HFEndpointCheckIn | HFEndpointCheckOut (200) | Check an HF inference endpoint through the gateway adapter |

#### rls

| Method | Path | Auth | Request | Response | Notes |
|---|---|---|---|---|---|
| GET | `/api/v1/rls/status` | `security:read` | - | RlsStatusOut (200) | RLS coverage (UNEXECUTED against Postgres) |
| GET | `/api/v1/rls/script` | `security:manage` | - | RlsScriptOut (200) | Generated policy SQL |

#### backups

| Method | Path | Auth | Request | Response | Notes |
|---|---|---|---|---|---|
| GET | `/api/v1/backups` | `backups:read` | - | Page[BackupOut] (200) | List backups; query: `limit,cursor,status` |
| POST | `/api/v1/backups` | `backups:create` | BackupCreateIn | BackupOut (201) | Create backup (SQLite online backup; encrypted by default) |
| GET | `/api/v1/backups/retention` | `backups:read` | - | RetentionOut (200) | Retention policy |
| PUT | `/api/v1/backups/retention` | `backups:manage` | RetentionIn | RetentionOut (200) | Set retention |
| POST | `/api/v1/backups/rotate` | `backups:manage` | - | RotateOut (200) | Apply retention now |
| GET | `/api/v1/backups/{id}` | `backups:read` | - | BackupOut (200) | Get backup |
| POST | `/api/v1/backups/{id}/verify` | `backups:create` | - | BackupVerifyOut (200) | Restore into scratch DB and compare row counts |
| POST | `/api/v1/backups/{id}/restore` | `backups:restore` | RestoreIn | RestoreOut (200) | Restore (scratch default; in_place needs bound approval + STOP) |
| DELETE | `/api/v1/backups/{id}` | `backups:manage` | - | empty (204) | Delete backup |

#### research_sources

| Method | Path | Auth | Request | Response | Notes |
|---|---|---|---|---|---|
| GET | `/api/v1/research/sources` | `research:read` | - | list[SourceHealth] (200) | Source adapters: availability, rate limits, live-verified flag |
| POST | `/api/v1/research/sources/search` | `research:source` | SourceSearchIn | SourceSearchOut (200) | Search sources (egress policy applies; partial results + per-source errors) |
| GET | `/api/v1/research/sources/lookup` | `research:source` | - | SourceRecord (200) | Look up one record by id; query: `source,external_id` |

#### documents

| Method | Path | Auth | Request | Response | Notes |
|---|---|---|---|---|---|
| POST | `/api/v1/documents` | `documents:write` | DocIngestIn | DocumentOut (202) | Ingest (async task documents.ingest); returns queued record; Idempotency-Key |
| GET | `/api/v1/documents` | `documents:read` | - | Page[DocumentOut] (200) | List documents; query: `limit,cursor,status,collection,q` |
| POST | `/api/v1/documents/search` | `documents:read` | DocSearchIn | list[DocHitOut] (200) | Search chunks with citations (text is untrusted data) |
| GET | `/api/v1/documents/{id}` | `documents:read` | - | DocumentOut (200) | Get document |
| GET | `/api/v1/documents/{id}/chunks` | `documents:read` | - | Page[ChunkOut] (200) | Chunks; query: `limit,cursor` |
| POST | `/api/v1/documents/{id}/reingest` | `documents:write` | - | DocumentOut (202) | Re-run pipeline (e.g. after embedding change) |
| DELETE | `/api/v1/documents/{id}` | `documents:write` | - | empty (204) | Delete document + chunks + vectors |

#### tools

| Method | Path | Auth | Request | Response | Notes |
|---|---|---|---|---|---|
| GET | `/api/v1/tools` | `tools:read` | - | list[ToolOut] (200) | Tool registry (built-ins + plugin tools) |
| GET | `/api/v1/tools/allowlists` | `tools:read` | - | list[AllowlistOut] (200) | All per-agent allowlists (default deny) |
| GET | `/api/v1/tools/allowlists/{agent_key}` | `tools:read` | - | AllowlistOut (200) | One agent's allowlist |
| PUT | `/api/v1/tools/allowlists/{agent_key}` | `tools:manage` | AllowlistIn | AllowlistOut (200) | Replace an agent's allowlist (unknown tools rejected; audited) |
| GET | `/api/v1/tools/executions` | `tools:read` | - | Page[ToolExecutionOut] (200) | Execution log (newest first); query: `limit,cursor,tool,status,agent_key,run_id` |
| GET | `/api/v1/tools/executions/{id}` | `tools:read` | - | ToolExecutionOut (200) | One execution |
| PATCH | `/api/v1/tools/{name}` | `tools:manage` | ToolUpdate | ToolOut (200) | Enable/disable, set timeout (cannot lower risk or remove approval) |
| POST | `/api/v1/tools/{name}/execute` | `tools:execute` | ToolExecuteIn | ToolResult (200) | Execute a tool through the gateway (policy, approval, scan, log). 409 approval_required when needed |

#### collab

| Method | Path | Auth | Request | Response | Notes |
|---|---|---|---|---|---|
| GET | `/api/v1/collab/modes` | `collab:read` | - | list[ModeOut] (200) | The five collaboration modes |
| GET | `/api/v1/collab/settings` | `collab:read` | - | CollabSettingsOut (200) | Default + per-domain mode |
| PUT | `/api/v1/collab/settings` | `collab:review` | CollabSettingsIn | CollabSettingsOut (200) | Set modes (audited; cannot loosen security policy) |
| POST | `/api/v1/collab/proposals` | `collab:write` | ProposalCreate | ProposalOut (201) | Create a proposal; mode enforced via security policy/approval; Idempotency-Key |
| GET | `/api/v1/collab/proposals` | `collab:read` | - | Page[ProposalOut] (200) | List proposals; query: `limit,cursor,status,mode,domain` |
| GET | `/api/v1/collab/proposals/{id}` | `collab:read` | - | ProposalOut (200) | Get proposal |
| POST | `/api/v1/collab/proposals/{id}/decision` | `collab:review` | ProposalDecisionIn | ProposalOut (200) | Human decision (approver != proposer) |
| POST | `/api/v1/collab/proposals/{id}/execute` | `collab:write` | - | ProposalOut (200) | Execute an approved proposal (consumes the bound approval once) |
| POST | `/api/v1/collab/feedback` | `collab:write` | FeedbackIn | FeedbackOut (201) | Human feedback on an output (feeds calibration when correctness set) |
| GET | `/api/v1/collab/feedback` | `collab:read` | - | Page[FeedbackOut] (200) | List feedback; query: `limit,cursor,target_type,target_id` |
| POST | `/api/v1/collab/expert-knowledge` | `collab:write` | ExpertInputIn | ExpertInputOut (201) | Expert input -> memory as `expert_attested` (guarded, labelled, never source-verified) |
| GET | `/api/v1/collab/review-queue` | `collab:read` | - | Page[ReviewItemOut] (200) | Research/knowledge review queue; query: `limit,cursor,status,kind` |
| POST | `/api/v1/collab/review-queue/{id}/resolve` | `collab:review` | ReviewResolveIn | ReviewItemOut (200) | Resolve a review item (resolver != requester) |

#### agent_registry

| Method | Path | Auth | Request | Response | Notes |
|---|---|---|---|---|---|
| GET | `/api/v1/agents` | `agents:read` | - | Page[AgentOut] (200) | List agent definitions; query: `limit,cursor,status,q` |
| POST | `/api/v1/agents` | `agents:manage` | AgentCreate | AgentOut (201) | Create agent (new unique identity; scopes explicit, validated); Idempotency-Key |
| GET | `/api/v1/agents/templates` | `agents:read` | - | list[AgentTemplateOut] (200) | Validated agent templates |
| POST | `/api/v1/agents/templates/{key}/instantiate` | `agents:manage` | InstantiateIn | AgentOut (201) | Create an agent from a template |
| GET | `/api/v1/agents/collaboration-rules` | `agents:read` | - | CollaborationRulesOut (200) | Assembled collaboration rules + static delegation cycles |
| POST | `/api/v1/agents/validate` | `agents:manage` | AgentCreate | ValidateOut (200) | Dry-run validate a definition |
| GET | `/api/v1/agents/{id}` | `agents:read` | - | AgentOut (200) | Get agent |
| PATCH | `/api/v1/agents/{id}` | `agents:manage` | AgentUpdate | AgentOut (200) | Edit agent (creates a new immutable version) |
| GET | `/api/v1/agents/{id}/versions` | `agents:read` | - | list[AgentVersionOut] (200) | Version history |
| POST | `/api/v1/agents/{id}/enable` | `agents:manage` | - | AgentOut (200) | Enable (rejected if delegation cycle would result) |
| POST | `/api/v1/agents/{id}/disable` | `agents:manage` | - | AgentOut (200) | Disable |
| DELETE | `/api/v1/agents/{id}` | `agents:manage` | - | empty (204) | Retire agent (soft; identity never reused) |

#### agent_messages

| Method | Path | Auth | Request | Response | Notes |
|---|---|---|---|---|---|
| GET | `/api/v1/agent-runs` | `agents:read` | - | Page[AgentRunOut] (200) | List agent runs; query: `limit,cursor,status,agent` |
| GET | `/api/v1/agent-runs/{id}` | `agents:read` | - | AgentRunOut (200) | Get run (limits + counters) |
| GET | `/api/v1/agent-runs/{id}/messages` | `agents:read` | - | Page[AgentMessageOut] (200) | Run messages, oldest first; query: `limit,cursor` |
| GET | `/api/v1/agent-runs/{id}/graph` | `agents:read` | - | DelegationGraphOut (200) | Delegation graph incl. rejected cycles |
| POST | `/api/v1/agent-runs/{id}/cancel` | `agents:run` | - | AgentRunOut (200) | Cancel a run (cooperative) |
| GET | `/api/v1/agent-runs/{id}/conflicts` | `agents:read` | - | list[ConflictOut] (200) | Conflicting-output review items |
| POST | `/api/v1/agent-conflicts/{id}/resolve` | `collab:review` | ConflictResolveIn | ConflictOut (200) | Resolve a conflict (human) |
| POST | `/api/v1/agent-messages/validate` | `agents:read` | AgentMessage | ValidateMessageOut (200) | Validate an envelope without sending |

#### agent_roster

| Method | Path | Auth | Request | Response | Notes |
|---|---|---|---|---|---|
| GET | `/api/v1/agent-roster` | `agents:read` | - | list[RosterEntryOut] (200) | The 12 roster agents + seeded/enabled state |
| POST | `/api/v1/agent-roster/seed` | `agents:manage` | - | SeedOut (200) | Seed roster into the registry (idempotent) |
| POST | `/api/v1/agent-roster/{key}/invoke` | `agents:run` | InvokeIn | InvokeOut (200) | Invoke one roster agent (single bounded run) |

#### agent_graph

| Method | Path | Auth | Request | Response | Notes |
|---|---|---|---|---|---|
| POST | `/api/v1/agent-workflows` | `agents:run` | WorkflowCreate | WorkflowOut (201) | Start supervisor workflow (task kind agent.workflow); Idempotency-Key |
| GET | `/api/v1/agent-workflows` | `agents:read` | - | Page[WorkflowOut] (200) | List workflows; query: `limit,cursor,status` |
| GET | `/api/v1/agent-workflows/{id}` | `agents:read` | - | WorkflowOut (200) | Get workflow |
| GET | `/api/v1/agent-workflows/{id}/checkpoints` | `agents:read` | - | list[CheckpointOut] (200) | Persisted checkpoints |
| POST | `/api/v1/agent-workflows/{id}/resume` | `agents:run` | WorkflowResumeIn | WorkflowOut (200) | Resume past a human-approval interrupt (bound approval) |
| POST | `/api/v1/agent-workflows/{id}/cancel` | `agents:run` | - | WorkflowOut (200) | Cancel workflow |

#### agent_analytics

| Method | Path | Auth | Request | Response | Notes |
|---|---|---|---|---|---|
| GET | `/api/v1/agent-analytics/agents` | `agents:read` | - | AgentStatsList (200) | Per-agent metrics from real executions (empty when none); query: `since,until` |
| GET | `/api/v1/agent-analytics/agents/{key}` | `agents:read` | - | AgentStatsOut (200) | One agent's metrics; query: `since,until` |
| POST | `/api/v1/agent-analytics/compare` | `agents:read` | CompareIn | CompareOut (200) | Compare agents |

#### sim_core

| Method | Path | Auth | Request | Response | Notes |
|---|---|---|---|---|---|
| GET | `/api/v1/simulation/status` | `sim:read` | - | SimEngineStatusOut (200) | Engine status (mode=simulation; MuJoCo/Isaac unavailable) |
| POST | `/api/v1/simulation/scenarios` | `sim:run` | ScenarioCreate | ScenarioOut (201) | Create scenario (assumptions + validation notes required) |
| GET | `/api/v1/simulation/scenarios` | `sim:read` | - | Page[ScenarioOut] (200) | List scenarios; query: `limit,cursor,domain,q` |
| POST | `/api/v1/simulation/scenarios/validate` | `sim:read` | ScenarioCreate | ValidateScenarioOut (200) | Validate without saving |
| GET | `/api/v1/simulation/scenarios/{id}` | `sim:read` | - | ScenarioOut (200) | Get scenario |
| PATCH | `/api/v1/simulation/scenarios/{id}` | `sim:run` | ScenarioUpdate | ScenarioOut (200) | Edit scenario (bumps version) |
| DELETE | `/api/v1/simulation/scenarios/{id}` | `sim:manage` | - | empty (204) | Delete scenario (runs keep their copy) |
| POST | `/api/v1/simulation/scenarios/{id}/runs` | `sim:run` | SimRunCreate | SimRunOut (201) | Run (seeded, reproducible) |
| GET | `/api/v1/simulation/runs` | `sim:read` | - | Page[SimRunOut] (200) | Run history; query: `limit,cursor,scenario_id,domain,state` |
| POST | `/api/v1/simulation/runs/compare` | `sim:read` | CompareRunsIn | CompareRunsOut (200) | Compare runs |
| GET | `/api/v1/simulation/runs/{id}` | `sim:read` | - | SimRunOut (200) | Get run |
| GET | `/api/v1/simulation/runs/{id}/series` | `sim:read` | - | - (200) | Time series / tables of a run |
| GET | `/api/v1/simulation/runs/{id}/export` | `sim:read` | - | - (200) | Export CSV/JSON (raw): query format=csv|json; query: `format` |

#### sim_domains

| Method | Path | Auth | Request | Response | Notes |
|---|---|---|---|---|---|
| GET | `/api/v1/simulation/domains` | `sim:read` | - | list[SimDomainOut] (200) | Domain plugins with parameters + documented assumptions |
| GET | `/api/v1/simulation/domains/{name}` | `sim:read` | - | SimDomainOut (200) | One domain |

#### experiments

| Method | Path | Auth | Request | Response | Notes |
|---|---|---|---|---|---|
| POST | `/api/v1/experiments` | `experiments:write` | ExperimentCreate | ExperimentOut (201) | Register experiment |
| GET | `/api/v1/experiments` | `experiments:read` | - | Page[ExperimentOut] (200) | List experiments; query: `limit,cursor,status,q` |
| GET | `/api/v1/experiments/progress` | `experiments:read` | - | ProgressOut (200) | Dashboard counts (completed/ongoing/failed/reproducible) |
| GET | `/api/v1/experiments/datasets` | `experiments:read` | - | list[DatasetOut] (200) | Datasets |
| POST | `/api/v1/experiments/datasets` | `experiments:write` | DatasetCreate | DatasetOut (201) | Create dataset |
| GET | `/api/v1/experiments/datasets/{id}/versions` | `experiments:read` | - | list[DatasetVersionOut] (200) | Dataset versions |
| POST | `/api/v1/experiments/datasets/{id}/versions` | `experiments:write` | DatasetVersionCreate | DatasetVersionOut (201) | Add immutable dataset version |
| GET | `/api/v1/experiments/runs/{run_id}` | `experiments:read` | - | RunOut (200) | Get run |
| GET | `/api/v1/experiments/runs/{run_id}/reproduction` | `experiments:read` | - | ReproductionCheckOut (200) | Reproduction check vs original run |
| GET | `/api/v1/experiments/{id}` | `experiments:read` | - | ExperimentOut (200) | Get experiment |
| PATCH | `/api/v1/experiments/{id}` | `experiments:write` | ExperimentUpdate | ExperimentOut (200) | Edit (draft only; completed = immutable 409) |
| POST | `/api/v1/experiments/{id}/runs` | `experiments:run` | RunCreate | RunOut (202) | Run (task experiments.run); results only from the executor |
| GET | `/api/v1/experiments/{id}/runs` | `experiments:read` | - | list[RunOut] (200) | Runs of an experiment |
| POST | `/api/v1/experiments/{id}/complete` | `experiments:run` | CompleteIn | ExperimentOut (200) | Complete with conclusion + limitations (immutable afterwards) |
| POST | `/api/v1/experiments/{id}/reproduce` | `experiments:run` | - | ReproduceOut (202) | Re-run with same seed/config and compare |

#### research_lab

| Method | Path | Auth | Request | Response | Notes |
|---|---|---|---|---|---|
| GET | `/api/v1/research/projects` | `research:read` | - | Page[ProjectOut] (200) | List projects; query: `limit,cursor,status,q` |
| POST | `/api/v1/research/projects` | `research:write` | ProjectCreate | ProjectOut (201) | Create project |
| GET | `/api/v1/research/projects/{id}` | `research:read` | - | ProjectOut (200) | Get project |
| PATCH | `/api/v1/research/projects/{id}` | `research:write` | ProjectUpdate | ProjectOut (200) | Edit/archive project |
| GET | `/api/v1/research/projects/{id}/papers` | `research:read` | - | Page[PaperOut] (200) | Project papers; query: `limit,cursor` |
| POST | `/api/v1/research/projects/{id}/papers` | `research:write` | PaperCreate | PaperOut (201) | Add paper manually (fields not given stay empty) |
| POST | `/api/v1/research/projects/{id}/papers/import` | `research:source` | PaperImportIn | list[PaperOut] (201) | Import by (source, external_id); server re-fetches the record |
| POST | `/api/v1/research/projects/{id}/papers/search-preview` | `research:source` | SearchAndAddIn | SearchPreviewOut (200) | Search sources for candidates (not stored) |
| DELETE | `/api/v1/research/papers/{paper_id}` | `research:write` | - | empty (204) | Remove paper |
| GET | `/api/v1/research/projects/{id}/citations` | `research:read` | - | list[CitationOut] (200) | Citation links |
| POST | `/api/v1/research/projects/{id}/citations` | `research:write` | CitationCreate | CitationOut (201) | Link two papers (both must be in the project) |
| GET | `/api/v1/research/projects/{id}/notes` | `research:read` | - | list[NoteOut] (200) | Notes |
| POST | `/api/v1/research/projects/{id}/notes` | `research:write` | NoteCreate | NoteOut (201) | Add note |
| PATCH | `/api/v1/research/notes/{note_id}` | `research:write` | NoteUpdate | NoteOut (200) | Edit note |
| DELETE | `/api/v1/research/notes/{note_id}` | `research:write` | - | empty (204) | Delete note |
| POST | `/api/v1/research/projects/{id}/compare` | `research:read` | CompareIn | ComparisonOut (200) | Side-by-side source comparison (rule-based) |
| GET | `/api/v1/research/projects/{id}/hypotheses` | `research:read` | - | list[HypothesisOut] (200) | Hypotheses with origin + verification status; query: `status,origin` |
| POST | `/api/v1/research/projects/{id}/hypotheses` | `research:write` | HypothesisCreate | HypothesisOut (201) | Add hypothesis (published needs a source paper; generated stays labelled) |
| POST | `/api/v1/research/hypotheses/{hid}/status` | `research:write` | HypothesisStatusIn | HypothesisOut (200) | Change verification status (`verified` needs non-paper evidence + human; never self-promoted by agents) |
| POST | `/api/v1/research/projects/{id}/review-request` | `research:write` | - | ReviewRequestOut (201) | Send project findings to the review queue (collab) |

#### research_reports

| Method | Path | Auth | Request | Response | Notes |
|---|---|---|---|---|---|
| POST | `/api/v1/research/reports` | `research:report` | ReportCreate | ReportOut (201) | Generate report from stored records only |
| GET | `/api/v1/research/reports` | `research:read` | - | Page[ReportListItem] (200) | List reports; query: `limit,cursor,project_id` |
| GET | `/api/v1/research/reports/{id}` | `research:read` | - | ReportOut (200) | Get report |
| GET | `/api/v1/research/reports/{id}/export` | `research:report` | - | - (200) | Download (raw): query format=md|pdf; integrity_failed reports are refused; query: `format` |
| POST | `/api/v1/research/reports/{id}/check-citations` | `research:report` | - | CitationCheckOut (200) | Re-run citation integrity check |
| DELETE | `/api/v1/research/reports/{id}` | `research:report` | - | empty (204) | Delete report |

#### knowledge_graph

| Method | Path | Auth | Request | Response | Notes |
|---|---|---|---|---|---|
| GET | `/api/v1/knowledge-graph/entities` | `knowledge:read` | - | Page[EntityOut] (200) | List entities; query: `limit,cursor,type,status,q` |
| POST | `/api/v1/knowledge-graph/entities` | `knowledge:write` | EntityCreate | EntityOut (201) | Create entity |
| GET | `/api/v1/knowledge-graph/entities/{id}` | `knowledge:read` | - | EntityOut (200) | Get entity |
| PATCH | `/api/v1/knowledge-graph/entities/{id}` | `knowledge:write` | EntityUpdate | EntityOut (200) | Edit entity |
| DELETE | `/api/v1/knowledge-graph/entities/{id}` | `knowledge:write` | - | empty (204) | Delete entity + incident edges |
| GET | `/api/v1/knowledge-graph/entities/{id}/neighbourhood` | `knowledge:read` | - | NeighbourhoodOut (200) | Neighbourhood (depth<=3, capped); query: `depth,limit` |
| GET | `/api/v1/knowledge-graph/relationships` | `knowledge:read` | - | Page[RelationshipOut] (200) | List relationships; query: `limit,cursor,type,entity_id` |
| POST | `/api/v1/knowledge-graph/relationships` | `knowledge:write` | RelationshipCreate | RelationshipOut (201) | Create relationship (evidence required) |
| DELETE | `/api/v1/knowledge-graph/relationships/{id}` | `knowledge:write` | - | empty (204) | Delete relationship |
| GET | `/api/v1/knowledge-graph/path` | `knowledge:read` | - | PathOut (200) | Shortest path between entities; query: `source,target,max_depth` |
| POST | `/api/v1/knowledge-graph/extract` | `knowledge:write` | ExtractIn | ExtractOut (200) | Extract entities/relationships from memory/papers/text (rules; model only if a real provider exists) |
| GET | `/api/v1/knowledge-graph/export` | `knowledge:read` | - | GraphExportOut (200) | Graph for the UI (capped); query: `limit,type` |
| GET | `/api/v1/knowledge-graph/stats` | `knowledge:read` | - | GraphStatsOut (200) | Counts |
| GET | `/api/v1/knowledge-graph/backends` | `knowledge:read` | - | list[GraphBackendOut] (200) | Backends (sql; neo4j = unavailable interface) |

#### consolidation

| Method | Path | Auth | Request | Response | Notes |
|---|---|---|---|---|---|
| POST | `/api/v1/consolidation/runs` | `consolidation:manage` | RunCreate | RunOut (202) | Start a consolidation run (task); default dry_run |
| GET | `/api/v1/consolidation/runs` | `consolidation:read` | - | Page[RunOut] (200) | Run history; query: `limit,cursor,kind,state` |
| GET | `/api/v1/consolidation/runs/{id}` | `consolidation:read` | - | RunOut (200) | Run detail |
| GET | `/api/v1/consolidation/duplicates` | `consolidation:read` | - | Page[DuplicateGroupOut] (200) | Near-duplicate groups; query: `limit,cursor,status` |
| POST | `/api/v1/consolidation/duplicates/{id}/decision` | `consolidation:manage` | DuplicateDecisionIn | DuplicateGroupOut (200) | Merge or dismiss (merge keeps provenance links) |
| GET | `/api/v1/consolidation/contradictions` | `consolidation:read` | - | Page[ContradictionOut] (200) | Detected contradictions with evidence; query: `limit,cursor,status` |
| POST | `/api/v1/consolidation/contradictions/{id}/resolve` | `consolidation:manage` | ContradictionResolveIn | ContradictionOut (200) | Resolve/dismiss |
| GET | `/api/v1/consolidation/poison-review` | `consolidation:read` | - | Page[PoisonReviewItemOut] (200) | Poisoning review queue; query: `limit,cursor,status` |
| POST | `/api/v1/consolidation/poison-review/{id}/decision` | `consolidation:manage` | PoisonDecisionIn | PoisonReviewItemOut (200) | Release or purge |
| GET | `/api/v1/consolidation/records/{record_id}/versions` | `consolidation:read` | - | list[RecordVersionOut] (200) | Record version history |

#### learning_validation

| Method | Path | Auth | Request | Response | Notes |
|---|---|---|---|---|---|
| POST | `/api/v1/learning/validation/candidates` | `learning:review` | CandidateIn | CandidateOut (201) | Validate a knowledge candidate (accept/reject with reasons) |
| GET | `/api/v1/learning/validation/candidates` | `learning:read` | - | Page[CandidateOut] (200) | List candidates; query: `limit,cursor,status` |
| GET | `/api/v1/learning/validation/candidates/{id}` | `learning:read` | - | CandidateOut (200) | Get candidate |
| GET | `/api/v1/learning/validation/stats` | `learning:read` | - | ValidationStatsOut (200) | Counts + top reject reasons |
| GET | `/api/v1/learning/validation/policy` | `learning:read` | - | ValidationPolicyOut (200) | Validation policy |
| PUT | `/api/v1/learning/validation/policy` | `learning:manage` | ValidationPolicyIn | ValidationPolicyOut (200) | Update policy (audited) |
| POST | `/api/v1/learning/validation/leakage-check` | `learning:review` | LeakageIn | LeakageReport (200) | Train/validation/test leakage + eval-overlap detection |
| POST | `/api/v1/learning/validation/split` | `learning:review` | SplitIn | SplitOut (200) | Leakage-safe seeded split |

#### learning_sched

| Method | Path | Auth | Request | Response | Notes |
|---|---|---|---|---|---|
| GET | `/api/v1/learning/jobs` | `learning:read` | - | list[JobOut] (200) | List jobs |
| POST | `/api/v1/learning/jobs` | `learning:manage` | JobCreate | JobOut (201) | Create job |
| GET | `/api/v1/learning/jobs/{id}` | `learning:read` | - | JobOut (200) | Get job |
| PATCH | `/api/v1/learning/jobs/{id}` | `learning:manage` | JobUpdate | JobOut (200) | Edit job |
| DELETE | `/api/v1/learning/jobs/{id}` | `learning:manage` | - | empty (204) | Delete job (history kept) |
| POST | `/api/v1/learning/jobs/{id}/pause` | `learning:manage` | - | JobOut (200) | Pause |
| POST | `/api/v1/learning/jobs/{id}/resume` | `learning:manage` | - | JobOut (200) | Resume |
| POST | `/api/v1/learning/jobs/{id}/run-now` | `learning:run` | - | JobRunOut (202) | Submit a run now through the task engine |
| GET | `/api/v1/learning/jobs/{id}/runs` | `learning:read` | - | Page[JobRunOut] (200) | Run history of a job; query: `limit,cursor` |
| GET | `/api/v1/learning/runs` | `learning:read` | - | Page[JobRunOut] (200) | All runs; query: `limit,cursor,status` |
| GET | `/api/v1/learning/workflows` | `learning:read` | - | list[WorkflowDefOut] (200) | Daily/weekly/monthly workflow definitions |
| GET | `/api/v1/learning/scheduler` | `learning:read` | - | SchedulerStatusOut (200) | Scheduler status |

#### eval_bench

| Method | Path | Auth | Request | Response | Notes |
|---|---|---|---|---|---|
| GET | `/api/v1/eval/suites` | `eval:read` | - | list[SuiteOut] (200) | Registered suites with availability |
| POST | `/api/v1/eval/suites/reload` | `eval:manage` | - | list[SuiteOut] (200) | Re-scan datasets/evaluation |
| POST | `/api/v1/eval/runs` | `eval:run` | EvalRunCreate | EvalRunOut (202) | Start a benchmark run (task eval.run); scores only from executed items |
| GET | `/api/v1/eval/runs` | `eval:read` | - | Page[EvalRunOut] (200) | List runs; query: `limit,cursor,state` |
| GET | `/api/v1/eval/runs/{id}` | `eval:read` | - | EvalRunOut (200) | Get run |
| GET | `/api/v1/eval/runs/{id}/items` | `eval:read` | - | Page[EvalItemOut] (200) | Per-item results; query: `limit,cursor,suite_key,verdict` |
| POST | `/api/v1/eval/runs/{id}/cancel` | `eval:run` | - | EvalRunOut (200) | Cancel run |
| POST | `/api/v1/eval/compare` | `eval:read` | CompareRunsIn | CompareRunsOut (200) | Compare two runs |
| POST | `/api/v1/eval/baselines` | `eval:manage` | BaselineCreate | BaselineOut (201) | Pin a run as a stable baseline |
| GET | `/api/v1/eval/baselines` | `eval:read` | - | list[BaselineOut] (200) | List baselines |
| POST | `/api/v1/eval/gate` | `eval:run` | GateIn | GateOut (200) | Regression gate: candidate run vs baseline |

#### learning_reports

| Method | Path | Auth | Request | Response | Notes |
|---|---|---|---|---|---|
| POST | `/api/v1/learning/reports` | `learning:run` | LearningReportCreate | LearningReportOut (201) | Generate report from real data (honest empty state) |
| GET | `/api/v1/learning/reports` | `learning:read` | - | Page[LearningReportListItem] (200) | List reports; query: `limit,cursor,period` |
| GET | `/api/v1/learning/reports/{id}` | `learning:read` | - | LearningReportOut (200) | Get report |
| GET | `/api/v1/learning/reports/{id}/export` | `learning:read` | - | - (200) | Markdown export (raw text/markdown) |

#### training

| Method | Path | Auth | Request | Response | Notes |
|---|---|---|---|---|---|
| GET | `/api/v1/training/trainers` | `training:read` | - | list[TrainerOut] (200) | Trainer plugins (GPU trainers = unavailable) |
| POST | `/api/v1/training/datasets` | `training:run` | DatasetCreate | DatasetOut (201) | Register + validate dataset (provenance, licence, dedup) |
| GET | `/api/v1/training/datasets` | `training:read` | - | Page[DatasetOut] (200) | List datasets; query: `limit,cursor` |
| GET | `/api/v1/training/datasets/{id}` | `training:read` | - | DatasetOut (200) | Get dataset |
| POST | `/api/v1/training/datasets/{id}/split` | `training:run` | SplitDatasetIn | DatasetOut (200) | Leakage-checked split |
| POST | `/api/v1/training/jobs` | `training:run` | JobCreate | JobOut (202) | Start training job (task training.run) |
| GET | `/api/v1/training/jobs` | `training:read` | - | Page[JobOut] (200) | List jobs; query: `limit,cursor,state` |
| GET | `/api/v1/training/jobs/{id}` | `training:read` | - | JobOut (200) | Get job |
| GET | `/api/v1/training/jobs/{id}/checkpoints` | `training:read` | - | list[CheckpointOut] (200) | Checkpoints |
| POST | `/api/v1/training/jobs/{id}/cancel` | `training:run` | - | JobOut (200) | Cancel job |
| GET | `/api/v1/training/models` | `training:read` | - | Page[ModelVersionOut] (200) | Model version registry; query: `limit,cursor,name,stage` |
| GET | `/api/v1/training/models/{id}` | `training:read` | - | ModelVersionOut (200) | Get model version |
| POST | `/api/v1/training/models/{id}/stage` | `training:manage` | StageChangeIn | ModelVersionOut (200) | Change stage (`active` needs bound approval; registry pointer only) |
| POST | `/api/v1/training/models/{id}/compare` | `training:read` | CompareModelsIn | CompareModelsOut (200) | Compare two versions |
| POST | `/api/v1/training/models/{id}/regression-test` | `training:manage` | - | RegressionOut (200) | Regression test vs the previous version |
| POST | `/api/v1/training/models/{id}/rollback` | `training:manage` | StageChangeIn | RollbackOut (200) | Make this version the active one again (needs bound approval) |

#### evo_pipeline

| Method | Path | Auth | Request | Response | Notes |
|---|---|---|---|---|---|
| GET | `/api/v1/evolution/observations` | `evolution:read` | - | Page[ObservationOut] (200) | Observations derived from real failures/low scores; query: `limit,cursor,source` |
| POST | `/api/v1/evolution/observations/scan` | `evolution:propose` | ScanIn | ScanOut (200) | Scan real task/tool/eval/agent records for new observations |
| GET | `/api/v1/evolution/proposals` | `evolution:read` | - | Page[ProposalOut] (200) | List proposals; query: `limit,cursor,stage,kind` |
| POST | `/api/v1/evolution/proposals` | `evolution:propose` | ProposalCreate | ProposalOut (201) | Create proposal from observations (code kind = sandbox only) |
| GET | `/api/v1/evolution/proposals/{id}` | `evolution:read` | - | ProposalOut (200) | Get proposal |
| POST | `/api/v1/evolution/proposals/{id}/advance` | `evolution:propose` | AdvanceIn | ProposalOut (200) | Advance one stage (gate enforced; approval/deployment stages not reachable here) |
| POST | `/api/v1/evolution/proposals/{id}/experiment` | `evolution:propose` | ExperimentIn | ProposalOut (202) | Run baseline+candidate benchmarks (eval tasks) |
| POST | `/api/v1/evolution/proposals/{id}/sandbox` | `evolution:propose` | SandboxRunIn | SandboxRunOut (201) | Code candidates: run in the sandbox ONLY |
| POST | `/api/v1/evolution/proposals/{id}/security-review` | `evolution:review` | SecurityReviewIn | ProposalOut (200) | Record security review (reviewer != proposer) |
| POST | `/api/v1/evolution/proposals/{id}/approve` | `evolution:approve` | ApproveIn | ProposalOut (200) | Approve with bound security approval (approver != proposer) |
| POST | `/api/v1/evolution/proposals/{id}/reject` | `evolution:review` | RejectIn | ProposalOut (200) | Reject |
| GET | `/api/v1/evolution/proposals/{id}/evidence` | `evolution:read` | - | EvidenceOut (200) | Evidence record (real eval/sandbox/security data) |

#### evo_release

| Method | Path | Auth | Request | Response | Notes |
|---|---|---|---|---|---|
| POST | `/api/v1/evolution/releases` | `evolution:release` | ReleaseCreate | ReleaseOut (201) | Start staged release of an APPROVED prompt/config/routing candidate |
| GET | `/api/v1/evolution/releases` | `evolution:read` | - | Page[ReleaseOut] (200) | Deployment history; query: `limit,cursor,status` |
| GET | `/api/v1/evolution/releases/{id}` | `evolution:read` | - | ReleaseOut (200) | Get release |
| POST | `/api/v1/evolution/releases/{id}/advance` | `evolution:release` | AdvanceStageIn | ReleaseOut (200) | Advance to the next stage (blocked while regression detected) |
| POST | `/api/v1/evolution/releases/{id}/rollback` | `evolution:rollback` | RollbackIn | ReleaseOut (200) | Manual rollback to the previous config version |
| GET | `/api/v1/evolution/releases/{id}/monitor` | `evolution:read` | - | MonitorOut (200) | Monitoring data (real metrics; insufficient_data when too few samples) |
| POST | `/api/v1/evolution/releases/{id}/check` | `evolution:release` | - | MonitorOut (200) | Run regression check now (may auto-rollback) |
| GET | `/api/v1/evolution/releases/{id}/events` | `evolution:read` | - | list[DeploymentEventOut] (200) | Release events |
| GET | `/api/v1/evolution/config` | `evolution:read` | - | list[ConfigVersionOut] (200) | Active config versions per target |
| GET | `/api/v1/evolution/config/history` | `evolution:read` | - | Page[ConfigVersionOut] (200) | All config versions; query: `limit,cursor,target` |

#### discovery

| Method | Path | Auth | Request | Response | Notes |
|---|---|---|---|---|---|
| POST | `/api/v1/discovery/projects` | `discovery:run` | DiscoveryCreate | DiscoveryOut (201) | Start discovery lifecycle (task discovery.run) with review gates |
| GET | `/api/v1/discovery/projects` | `discovery:read` | - | Page[DiscoveryOut] (200) | List; query: `limit,cursor,status` |
| GET | `/api/v1/discovery/projects/{id}` | `discovery:read` | - | DiscoveryOut (200) | Get |
| GET | `/api/v1/discovery/projects/{id}/stages` | `discovery:read` | - | list[StageOut] (200) | Stage records |
| GET | `/api/v1/discovery/projects/{id}/findings` | `discovery:read` | - | list[FindingOut] (200) | Findings with evidence links |
| POST | `/api/v1/discovery/projects/{id}/gates/{stage}/decide` | `discovery:review` | GateDecisionIn | DiscoveryOut (200) | Decide a human review gate |
| POST | `/api/v1/discovery/projects/{id}/cancel` | `discovery:run` | - | DiscoveryOut (200) | Cancel |

#### innovation

| Method | Path | Auth | Request | Response | Notes |
|---|---|---|---|---|---|
| POST | `/api/v1/innovation/ideas` | `innovation:write` | IdeaCreate | IdeaOut (201) | Create idea |
| GET | `/api/v1/innovation/ideas` | `innovation:read` | - | Page[IdeaOut] (200) | List ideas; query: `limit,cursor,stage,q` |
| GET | `/api/v1/innovation/ideas/{id}` | `innovation:read` | - | IdeaOut (200) | Get idea |
| POST | `/api/v1/innovation/ideas/{id}/advance` | `innovation:write` | AdvanceIn | IdeaOut (200) | Advance a stage (gates enforced; `human_review`->`approved_release` is not reachable here) |
| POST | `/api/v1/innovation/ideas/{id}/artifacts` | `innovation:write` | ArtifactCreate | ArtifactOut (201) | Add artifact |
| GET | `/api/v1/innovation/ideas/{id}/artifacts` | `innovation:read` | - | list[ArtifactOut] (200) | Artifacts |
| GET | `/api/v1/innovation/artifacts/{artifact_id}/content` | `innovation:read` | - | - (200) | Artifact content (raw text/plain, nosniff) |
| POST | `/api/v1/innovation/ideas/{id}/prototype-run` | `innovation:write` | PrototypeRunIn | SandboxRunOut (201) | Run a code artifact (+tests) via the SANDBOX contract only |
| POST | `/api/v1/innovation/ideas/{id}/review` | `innovation:approve` | ReviewDecisionIn | IdeaOut (200) | Human review decision (reviewer != creator; approve records a release record, deploys nothing) |
| GET | `/api/v1/innovation/ideas/{id}/release-record` | `innovation:read` | - | ReleaseRecordOut (200) | Release record (if approved) |

#### quantum

| Method | Path | Auth | Request | Response | Notes |
|---|---|---|---|---|---|
| GET | `/api/v1/quantum/capabilities` | `quantum:read` | - | QuantumCapabilitiesOut (200) | Capabilities (always labelled simulation) |
| POST | `/api/v1/quantum/circuits` | `quantum:run` | CircuitCreate | CircuitOut (201) | Save a validated circuit |
| GET | `/api/v1/quantum/circuits` | `quantum:read` | - | Page[CircuitOut] (200) | List circuits; query: `limit,cursor` |
| GET | `/api/v1/quantum/circuits/{id}` | `quantum:read` | - | CircuitOut (200) | Get circuit |
| DELETE | `/api/v1/quantum/circuits/{id}` | `quantum:manage` | - | empty (204) | Delete circuit |
| POST | `/api/v1/quantum/jobs` | `quantum:run` | QuantumJobCreate | QuantumJobOut (201) | Submit simulator job (seeded; sync for small circuits) |
| GET | `/api/v1/quantum/jobs` | `quantum:read` | - | Page[QuantumJobOut] (200) | Job history; query: `limit,cursor,state` |
| GET | `/api/v1/quantum/jobs/{id}` | `quantum:read` | - | QuantumJobOut (200) | Get job + result |
| POST | `/api/v1/quantum/jobs/{id}/cancel` | `quantum:run` | - | QuantumJobOut (200) | Cancel a queued/running job |

#### quantum_providers

| Method | Path | Auth | Request | Response | Notes |
|---|---|---|---|---|---|
| GET | `/api/v1/quantum/providers` | `quantum:read` | - | list[ProviderOut] (200) | Providers (numpy, qiskit-aer, IBM = unavailable w/o credentials) |
| POST | `/api/v1/quantum/providers/crosscheck` | `quantum:run` | CrossCheckIn | CrossCheckOut (200) | Cross-check numpy vs qiskit-aer on a circuit |
| GET | `/api/v1/quantum/providers/{name}/capabilities` | `quantum:read` | - | ProviderCapabilityOut (200) | Hardware/capability check |
| POST | `/api/v1/quantum/vqe/demo` | `quantum:run` | VqeIn | VqeOut (200) | Hybrid VQE-style demo minimiser (simulation) |

#### cognitive

| Method | Path | Auth | Request | Response | Notes |
|---|---|---|---|---|---|
| GET | `/api/v1/cognitive/self-assessment` | `cognitive:read` | - | SelfAssessmentOut (200) | Self-assessment from real eval/feedback records (empty when none) |
| POST | `/api/v1/cognitive/uncertainty` | `cognitive:run` | UncertaintyIn | UncertaintyOut (200) | Heuristic uncertainty estimate (labelled) |
| GET | `/api/v1/cognitive/calibration` | `cognitive:read` | - | CalibrationOut (200) | ECE/reliability from graded records |
| POST | `/api/v1/cognitive/knowledge-limits` | `cognitive:run` | KnowledgeLimitIn | KnowledgeLimitOut (200) | What the knowledge base can/cannot answer |
| POST | `/api/v1/cognitive/trace-summary` | `cognitive:run` | TraceSummaryIn | TraceSummaryOut (200) | Reasoning-trace SUMMARY of a run/task (never raw chain of thought) |
| GET | `/api/v1/cognitive/errors` | `cognitive:read` | - | list[RecognisedError] (200) | Recognised errors from real failures; query: `limit` |
| GET | `/api/v1/cognitive/research-registry` | `cognitive:read` | - | list[ResearchEntryOut] (200) | BCI/neural/cognitive-modelling registry (experimental, no hardware) |
| POST | `/api/v1/cognitive/research-registry` | `cognitive:run` | ResearchEntryCreate | ResearchEntryOut (201) | Add registry entry |

#### robotics

| Method | Path | Auth | Request | Response | Notes |
|---|---|---|---|---|---|
| GET | `/api/v1/robotics/adapters` | `robotics:read` | - | list[AdapterOut] (200) | Adapters (real = unavailable; simulated labelled) |
| GET | `/api/v1/robotics/profiles` | `robotics:read` | - | list[ProfileOut] (200) | Robot profiles |
| POST | `/api/v1/robotics/profiles` | `robotics:manage` | ProfileCreate | ProfileOut (201) | Create profile |
| GET | `/api/v1/robotics/devices` | `robotics:read` | - | list[DeviceOut] (200) | Devices |
| POST | `/api/v1/robotics/devices` | `robotics:manage` | DeviceCreate | DeviceOut (201) | Register device (real adapters -> 503 unavailable) |
| GET | `/api/v1/robotics/devices/{id}` | `robotics:read` | - | DeviceOut (200) | Get device |
| DELETE | `/api/v1/robotics/devices/{id}` | `robotics:manage` | - | empty (204) | Remove device |
| GET | `/api/v1/robotics/devices/{id}/state` | `robotics:read` | - | dict (200) | Device state |
| POST | `/api/v1/robotics/devices/{id}/commands` | `robotics:actuate` | CommandIn | CommandOut (201) | Issue command: HIGH risk, bound approval required (409 approval_required) |
| GET | `/api/v1/robotics/devices/{id}/commands` | `robotics:read` | - | Page[CommandOut] (200) | Command log; query: `limit,cursor,status` |

#### system

| Method | Path | Auth | Request | Response | Notes |
|---|---|---|---|---|---|
| GET | `/api/v1/overview/state` | `system:read` | - | OverviewState (200) | Dashboard state |
| GET | `/api/v1/system/modules` | `system:read` | - | list[ModuleStatusOut] (200) | Module registry with maturity |
| GET | `/api/v1/system/version` | `system:read` | - | VersionOut (200) | Version |
| GET | `/api/v1/system/analytics/query` | `system:read` | - | - (200) | Usage/task analytics query (additive; query: dataset,group_by,since,until); query: `dataset,group_by,since,until` |
| GET | `/api/v1/system/analytics/export` | `system:read` | - | - (200) | Analytics export as CSV/JSON (additive; query: dataset,group_by,format,since,until); query: `dataset,group_by,format,since,until` |
| GET | `/api/v1/settings` | `settings:read` | - | TenantSettings (200) | Tenant settings |
| PATCH | `/api/v1/settings` | `settings:manage` | SettingsUpdate | TenantSettings (200) | Update tenant settings |

<!-- ROUTES:END -->

**Permission note (not in the generated table):** `GET /system/analytics/query` and `/system/analytics/export` require
`system:read`, but `dataset=usage` additionally requires `budgets:read` (the same permission as `/usage/summary`); without
it the service returns 403 `permission_denied` with `details.required=["budgets:read"]`. `dataset=tasks` needs only
`system:read`. The route table cannot express this conditional permission.

## 7. SSE wire format

`Content-Type: text/event-stream`, headers `Cache-Control: no-cache, no-transform`, `X-Accel-Buffering: no`. Each event:

```
id: <monotonic int or omitted>
event: <type>
data: <single-line JSON>
<blank line>
```

* Heartbeat comment `: ping` every 15 s of silence (clients ignore comments).
* Exactly one **terminal** event ends a stream: chat -> `done | stopped | error`; task events -> `status` with a terminal
  status is followed by `end`. The server then closes the connection. Clients must not auto-reconnect after a terminal event.
* Task streams use `id: <seq>`; a reconnecting client sends `Last-Event-ID` and the server replays events with `seq >` it
  (then goes live). Chat streams are not resumable: reconnect = `GET /conversations/{id}/messages` (partial content is
  persisted with `status=stopped|error`).
* Chat events: `meta`, `route {model_id,model_name,provider_kind,simulated,label}` (gateway fell back before the first token; clients must replace the model badge), `token {delta,index}`, `usage`, `done {assistant_message_id, finish_reason, usage}`,
  `stopped {assistant_message_id, reason}`, `error {code,message,retryable}` (schemas in `contracts/conversations.py`).
* Task events: `status {status}`, `progress {progress, message?}`, `step {index,name,status,detail?}`, `log {level,message}`,
  `result {...}`, `error {message}`, `end {}`.
* Client abort (closing the connection) cancels generation upstream and persists the partial message as `stopped`.
* Helpers: `aurora.sse.sse_event/sse_comment/sse_response/parse_sse`. Streaming generators open their own DB session.

## 8. Phase 1 backend modules and owners

Each owner delivers `models.py service.py router.py` (+ `hooks.py` where noted), tests in `backend/tests/<module>/`
(>= happy path, authz denial, tenant isolation, validation error, one failure mode), keeps `ruff`/`bandit` clean, and
makes `tests/test_contract_conformance.py::<module>` pass (every route in the table exists).

| Layer | Module | Owner scope | Must expose (service API used by other modules) |
|---|---|---|---|
| 1 | `audit` | Append-only hash chain per tenant. Table `audit_event` (seq, ts, actor_id, action, resource_type, resource_id, outcome, details JSON, request_id, prev_hash, hash). Hash rule in `contracts/audit.py`. SQLAlchemy `before_update/before_delete` listeners raise; no update/delete routes; per-tenant lock so `seq` has no gaps/forks. | `record(db, ctx_or_None, action, *, resource_type=None, resource_id=None, outcome="success", details=None, tenant_id=None) -> AuditEventOut`; `verify_chain(db, tenant_id) -> AuditVerifyOut`; overview contributor `audit` |
| 2 | `core_auth` | tenants, users, sessions(refresh families); login/register/refresh/logout/me/password; users CRUD; cookie+JWT+CSRF per section 5; login throttling; first-run behaviour; audit `auth.*`, `user.*` | `hooks.install` sets auth resolver; `service.get_user(db, tenant_id, user_id)` |
| 2 | `observability` | JSON/plain logging config with contextvars (`request_id`, `tenant_id`, `user_id`); ASGI middleware (request log, duration, status) added in `hooks.install`; `/health/live`, `/health/ready` (db check + module status + data_dir writable), `/health/modules`; in-process Prometheus-text metrics (`observability.metrics.counter/gauge/histogram`, request count/latency by route template, no label explosion) | `metrics.inc(name, **labels)`, `metrics.observe(name, value, **labels)`; `log_context(...)` |
| 3 | `rbac` | custom roles table (`rbac_role`, tenant-scoped), role CRUD, permission catalogue endpoint, replace user roles (cannot remove last owner; cannot grant permissions you lack unless owner); audit `rbac.*` | `service.custom_role_permissions(db, tenant_id) -> dict[str, frozenset[str]]` |
| 4 | `security` | Policy engine (fnmatch on `<resource>.<verb>`; seeded builtin policies per tenant, lazily via `ensure_defaults`), risk levels, approvals (single-use, expiring 24 h, requester cannot approve own high/critical), STOP switch (tenant-wide, persisted, cached <= 1 s), injection scanner (rule-based: instruction override, role hijack, system-prompt exfil, hidden-text/zero-width, exfil URLs/markdown images, encoded payloads; versioned; no network), findings log | `evaluate(db, ctx, action, resource=None, context=None) -> DecisionOut`; `require_allowed(db, ctx, action, ...)` (raises `PolicyDenied` / `ApprovalRequired`); `consume_approval(db, ctx, approval_id, action)`; `assert_not_stopped(db, ctx, scope=StopScope.all)` (raises `SystemStopped`); `scan_text(db_or_None, ctx_or_None, text, source) -> ScanOut`; `guard_text(...)` raises `InjectionBlocked` on `blocked`; overview contributor `security` |
| 4 | `budgets` | Budget rows by scope/period with rolling windows, usage accounting, hard/soft limits, dry-run check | `check(db, ctx, *, tokens=0, cost_usd=0.0, seconds=0.0, task_id=None, conversation_id=None) -> BudgetCheckOut` (raises `BudgetExceeded` when a hard limit would be exceeded); `record_usage(db, ctx, *, tokens, cost_usd, seconds, task_id=None, conversation_id=None)`; overview contributor `budgets` |
| 4 | `gateway_providers` | Provider CRUD + encrypted keys; adapters implementing `ProviderAdapter`: `openai_compatible` (chat/completions + SSE streaming + `/models`; covers OpenAI, vLLM, Ollama `/v1`, LM Studio), `anthropic` (Messages API + streaming), `local_fallback` (deterministic, offline, **always seeded per tenant**, `simulated=True`, label `LOCAL_FALLBACK_LABEL`, echoes/summarises input rules-based, never pretends to reason); health checks; `ensure_defaults(db, tenant_id)` seeds the fallback | `get_adapter(db, provider_id) -> ProviderAdapter`; `list_enabled(db) -> list[ProviderOut]`; `ensure_defaults(db, tenant_id)` |
| 5 | `gateway_routing` | Model registry (`discovered | manual | builtin`), discovery via adapters' `list_models`, routing policy (`local_first` default | `cost` | `latency` | `quality`), per-provider circuit breaker (N=3 consecutive failures -> open 30 s -> half-open single probe; state persisted + in memory), fallback chain, usage log (`gateway_usage`: model, provider, tokens, cost, latency, ok/error, simulated, task/conversation ids), usage summary/timeseries | `route(db, ctx, ResolveIn) -> RouteDecision`; `complete(db, ctx, messages, *, model_id=None, task_type="chat", conversation_id=None, task_id=None, temperature=None, max_tokens=None) -> tuple[CompletionResult, RouteDecision]`; `stream(...) -> RoutedStream` (`.decision`, iterable of `CompletionChunk`, `.result` after exhaustion; closing it aborts upstream). Both enforce: STOP check, budget check, circuit breaker, usage record, budget record. Overview contributors `models`, `usage_24h` |
| 5 | `uploads` | Validated uploads: size cap (`max_upload_mb`), extension+content-type allowlist (`ALLOWED_UPLOAD_TYPES`), **magic-byte sniffing** (claimed type is ignored), filename sanitisation (no path components, <=120 chars), SHA-256, stored at `<data_dir>/uploads/<tenant>/<id>` (never under a web root), download with `Content-Disposition: attachment` + `X-Content-Type-Options: nosniff`, text extraction preview (<=2 KB), injection scan (`blocked` -> rejected 422, never stored) | `get_for_ctx(db, ctx, upload_id) -> (UploadOut, Path)`; `read_text(db, ctx, upload_id, max_chars) -> str` |
| 5 | `compute` | `detect_hardware()` (psutil + platform; Apple Metal/NVIDIA detection via `system_profiler`/`nvidia-smi` if present, otherwise `none`), live status, limits row per tenant, placement decision (confidential data never leaves local; cloud only if enabled, approved, and an executor exists -- none does in Phase 1 so `cloud_available=false`), lease counter for tasks. Also owns `scripts/hardware_report.py` | `detect_hardware()`, `decide(db, ctx, WorkloadIn) -> PlacementDecision`, `acquire_lease/release_lease`; overview contributor `compute` |
| 5 | `memory` | Records (`memory_record`) with `SourceRef`, `verification`, retention/TTL, `status` incl. `quarantined`, trust score; **poisoning guard** on create/update (scan + trust rules: unverified model/tool-sourced content is never `active`+high-trust; scanner hit -> quarantine with reason; instruction-like content flagged); **hybrid retrieval** = BM25-style keyword score + cosine over deterministic hashed char-n-gram embeddings (numpy, `EMBEDDING_MODEL="local-hash-v1"`, labelled as non-neural), min-max fused (0.5/0.5 default); tenant + per-user isolation (`shared=false` visible to creator only); expired/quarantined/deleted excluded from search | `create_record(db, ctx, MemoryCreate)`, `search(db, ctx, SearchIn) -> list[SearchHitOut]`, `retrieve_for_prompt(db, ctx, query, k) -> list[str]` (already delimited as untrusted data); overview contributor `memory` |
| 5 | `tasks` | `tasks_task`, `tasks_event`, `tasks_step`; lifecycle per `contracts/tasks.TRANSITIONS` enforced centrally in `service.transition`; **`DbWorkflowEngine`** implementing `WorkflowEngine` (thread pool sized by compute limits, claim via atomic `UPDATE ... WHERE status='queued'`, heartbeat column, cooperative cancel via `CancellationToken`, checkpoints persisted between steps, `recover()` on startup marks orphaned `running` as `interrupted`); engine on `app.state.workflow_engine` (started in `hooks.on_startup`, stopped in `on_shutdown`); task kinds registry; events (SSE, replay by seq). Built-in kinds: `system.noop` (N timed steps, used by tests/UI demos, maturity `implemented`), `llm.complete` (calls `gateway_routing.complete`). Task start checks STOP, security policy `task.run.<kind>`, budget, compute lease | `register_task_kind(TaskKind(kind, handler, description, input_schema, risk_level, maturity))` with `handler(ctx: ExecutionContext, task: TaskContext, input: dict, emit: TaskEmitter) -> dict`; `submit(db, ctx, TaskCreate) -> TaskOut`; overview contributor `tasks` |
| 6 | `conversations` | `conversations_conversation`, `conversations_message`; per-user ownership; soft delete; title auto-derive; message search (implemented as escaped, case-insensitive `LIKE`; no FTS5; snippets HTML-escaped with `<mark>`); archived/pinned | `service.create`, `get_owned(db, ctx, id)`, `add_message(db, ctx, conv_id, role, content, **meta)`, `update_message(...)`, `history(db, ctx, conv_id, limit) -> list[ChatMessage]`; overview contributor `conversations` |
| 6 | `chat_stream` | `POST /chat/stream` (SSE per section 7): STOP check -> guard user text (injection scan; block or label) -> budget check -> load history + optional memory context (`retrieve_for_prompt`, delimited as untrusted) + attachment text (`uploads.read_text`, delimited) -> `gateway_routing.stream` -> persist assistant message incrementally; stop endpoint (in-process registry of active generations, thread-safe), retry (regenerates as new assistant message with `parent_id`), feedback, export (json/markdown; attachment). Error mid-stream persists partial + emits `error`. | -- |
| 6 | `integrations` | Probe registry with honest results: `database` (SELECT 1), `llm_providers` (provider health), `ollama` (GET `http://127.0.0.1:11434/api/tags`, 1 s timeout -> `unavailable` if refused), `vllm` (configured provider of that flavour or `not_configured`), `redis`/`postgres` (`not_configured`/`unavailable`; never pretend), `docker` (binary/socket detection), `gpu` (from compute), `object_storage` (`planned`). `test` runs the live probe and audits it. | overview contributor `integrations` |
| 7 | `system` | `GET /overview/state` composes `registry.overview_contributors()` (each wrapped in try/except with 1 s budget: failure -> section `null` + name in `unavailable`), module registry (`MODULES` + `PLANNED`; status from `app.state.module_status`), alerts (STOP active, no real provider only fallback -> `honesty_notes`, open circuits, budgets >= 80 %, audit chain invalid, pending approvals), settings row per tenant (`TenantSettings`), version | `get_settings(db, ctx) -> TenantSettings` |

Contributor contract: `registry.register_overview_contributor("<section>", fn(db, ctx) -> dict)` where the dict validates
against the matching model in `contracts/system.py` (`OVERVIEW_SECTIONS`). Each owner registers theirs in `hooks.install`.

### Standard audit actions

`auth.register|login|login_failed|logout|refresh|password_change`, `user.create|update|deactivate`, `rbac.role.create|update|delete`,
`rbac.user_roles.set`, `security.policy.create|update`, `security.approval.request|approve|reject`, `security.stop.engage|release`,
`security.scan.blocked`, `budget.create|update|delete|exceeded`, `provider.create|update|delete|test`, `model.discover|create|update|delete`,
`routing.policy.update`, `conversation.create|update|delete|export`, `chat.stop`, `upload.create|delete`, `task.submit|cancel|resume|fail`,
`compute.limits.update`, `memory.create|update|delete|verify|release|quarantine|purge`, `integration.test`, `settings.update`.

## 9. `IntelligenceModule` protocol (`contracts/intelligence.py`)

```python
class IntelligenceModule(Protocol):
    name: str; version: str; maturity: Maturity
    def initialize(self, config: dict) -> None
    def execute(self, ctx: ExecutionContext, request: ModuleRequest) -> ModuleResult
    def evaluate(self, ctx: ExecutionContext, cases: list[EvalCase]) -> EvaluationReport
    def health_check(self) -> ModuleHealth
    def shutdown(self) -> None
```

`ExecutionContext` = `{auth: AuthContext, deadline: datetime|None, budget: BudgetEnvelope, cancel: CancellationToken,
task_id, trace_id}` with `ctx.check()` (raises `Cancelled` / `TimeoutError`). Rules: act only with `ctx.auth`'s
permissions; poll `ctx.check()` between units of work; never exceed `ctx.budget`; route risky actions through
`security.require_allowed`; set `ModuleResult.simulated=True` for stand-ins. Phase 1 registers **no** implementation
(only test doubles); task kinds are the integration seam.

## 10. Frontend

**Stack**: Next.js 16 App Router, React 19, Tailwind 4 (CSS-first `@theme` in `app/globals.css`), TypeScript strict,
vitest. Path alias `@/*` = `apps/web/*`. Server components by default; `"use client"` only where needed. Next 16
uses `proxy.ts` (not `middleware.ts`).

**Layout**
```
apps/web/
  app/layout.tsx  app/globals.css  app/page.tsx (redirect -> /overview)
  app/(auth)/login/page.tsx  app/(auth)/register/page.tsx  app/(auth)/layout.tsx
  app/(app)/layout.tsx                      # authenticated shell (nav, header, STOP button, provider badge)
  app/(app)/<page>/page.tsx                 # thin: renders features/<page>/<Page>View
  features/<page>/**                        # ALL page-specific components, hooks, tests
  components/ui/**                          # design-system primitives (Button, Card, Badge, Table, Dialog, Tabs, Input, Toast, Skeleton, EmptyState)
  components/shell/**                       # Sidebar, Topbar, StopSwitch, ModelBadge, SimulatedBadge
  components/StatusPage.tsx                 # shared "planned / research" page
  components/viz/**                         # core-viz: the signature Aurora visualisation (canvas/WebGL-free fallback)
  lib/api/{client,sse,types,hooks/*}.ts     # api-client, SSE reader, types, data hooks
  lib/{format,cn}.ts
```
**Nav order / slugs** (route = `/<slug>`): `overview, chat, agents, research, knowledge, learning, self-improvement,
models, experiments, simulator, innovation, quantum, cognitive, robotics, security, analytics, task-history, settings`.
Root `/` redirects to `/overview`. `knowledge` is the UI for the `memory` backend module; `task-history` is the UI for `tasks`;
`analytics` composes `/usage/*`, `/tasks/stats`, `/overview/state`.

**Design tokens** (Tailwind `@theme`, already in `globals.css`; extend, do not rename or hard-code hex in components):
`bg #050914`, `bg-2 #0A1222`, `surface #101C30`, `accent #54C8FF`, `accent-2 #8D8AFF`, `accent-3 #B9F2FF`, `warm #E9B96E`,
`text #EEF4FF`, `muted #93A4BA` (-> utilities `bg-bg`, `bg-bg-2`, `bg-surface`, `text-accent`, `text-muted`, ...).
Look: restrained, premium, dark-only; deep navy depth with hairline borders (`white/6-10%`), generous spacing, one
accent per view, luminous gradients used sparingly (accent -> accent-2 for the core visual and primary actions),
`warm` only for caution/attention, tabular numerals for metrics, motion subtle and `prefers-reduced-motion` respected.
Explicitly **not** a generic SaaS template (no stock card grids with icon-circles, no rainbow charts, no emoji).
Contrast >= WCAG AA; visible focus rings; keyboard-navigable; semantic landmarks.

**Honest status pages (Phase 1 history; superseded by section 16: every page is implemented now)**: pages without a Phase 1 backend rendered `<StatusPage title status="planned|research"
summary capabilities={[...]} blockers={[...]} />` -- plain statements of what exists today (nothing), what is planned, and
what is blocking it. No fake data, no fake charts. Mapping: planned = agents, research, experiments, simulator;
research = learning, self-improvement, innovation, quantum, cognitive, robotics.

**Implemented in Phase 1**: overview, chat, knowledge, models, security, analytics, task-history, settings (+ auth pages).

**API client rules**: one `request<T>()` wrapper: `credentials: "include"`, JSON, `X-CSRF-Token` from the `aurora_csrf`
cookie on unsafe methods, one transparent `/auth/refresh` retry on 401, throws `ApiError{status, code, message, details,
requestId}` from the error envelope. SSE via `fetch` + `ReadableStream` parser (`lib/api/sse.ts`, supports `AbortController`).
Types mirror `contracts/` (generate from `/api/v1/openapi.json`; hand edits not allowed to drift). Every view handles
loading, empty, error (with request id), and "simulated" states. Never render server HTML as HTML (search snippets: only
`<mark>` is allowed, parse safely).

**Frontend ownership**

| Owner | Files |
|---|---|
| shell/design-system | `app/globals.css`, `app/layout.tsx`, `app/page.tsx`, `app/(app)/layout.tsx`, `components/ui/**`, `components/shell/**`, `components/StatusPage.tsx`, `lib/{format,cn}.ts`, the 10 status pages (`agents research learning self-improvement experiments simulator innovation quantum cognitive robotics`) |
| api-client/hooks/types | `lib/api/**` (client, sse, types, hooks for every backend module), `vitest` config |
| core-viz | `components/viz/**` (Aurora core visual used by overview + chat idle state; reduced-motion + static fallback) |
| auth pages | `app/(auth)/**`, `features/auth/**`, `proxy.ts` (redirect unauthenticated -> `/login`, authenticated away from auth pages) |
| overview | `app/(app)/overview/page.tsx`, `features/overview/**` (consumes `GET /overview/state` only) |
| chat | `app/(app)/chat/**`, `features/chat/**` (conversation list/search, streaming view, stop/retry/feedback/export, attachments, model picker, simulated badge) |
| knowledge | `app/(app)/knowledge/**`, `features/knowledge/**` (records, provenance/verification, quarantine, hybrid search) |
| models | `app/(app)/models/**`, `features/models/**` (providers, registry, discovery, routing policy, circuits, key entry write-only) |
| security | `app/(app)/security/**`, `features/security/**` (policies, approvals queue, STOP, findings, audit log + chain verify) |
| analytics | `app/(app)/analytics/**`, `features/analytics/**` (usage/cost/latency, tasks stats; charts follow the dataviz skill) |
| task-history | `app/(app)/task-history/**`, `features/task-history/**` (list, detail, live events, cancel/resume) |
| settings | `app/(app)/settings/**`, `features/settings/**` (tenant settings, compute limits + hardware, budgets, integrations, users/roles) |

Agents edit only their own files; shared-file changes go to the owner.

## 11. Quality gates (every agent, before reporting done)

* Backend: `cd backend && ../.venv/bin/pytest` green (module tests + `test_contract_conformance.py`), `ruff check .` and
  `bandit -q -r aurora -c pyproject.toml` clean. No network in tests (fake adapters via `httpx.MockTransport`). Tests must
  not touch `backend/data` (use the `settings`/`client` fixtures: in-memory DB + tmp data dir).
* Frontend: `cd apps/web && npm run typecheck && npm run build` green; `npm test` for logic with tests.
* Evidence: report exact commands and real outcomes; label anything unverified as unverified.
* Fixtures: `authed_client` (owner, tenant A), `as_user(ctx)` + `make_ctx(roles|permissions, tenant_id=...)` for authz and
  isolation tests (`tenant_a`, `tenant_b`), `registered_client` for real cookie flows, `db`/`session_factory` for service tests.

## 12. Configuration

All via `AURORA_*` env (see `.env.example`): `ENV, DATABASE_URL, DATA_DIR, SECRET_KEY, ENCRYPTION_KEY, COOKIE_SECURE,
COOKIE_SAMESITE, ALLOW_REGISTRATION, CORS_ORIGINS, STRICT_MODULES, MAX_UPLOAD_MB, CLOUD_ENABLED (declared but currently unread by code), ...`. Prod refuses to
start with the dev secret or insecure cookies. Defaults need nothing installed: SQLite file `backend/data/aurora.db`.

## 13. Out of scope (do not build, do not imply)

Phase 1 boundaries that still hold: cloud compute execution, Postgres/Redis/Docker deployment verified here, distributed rate limiting (only per-process
limiters exist), SSO, Temporal. Phases 2-9 (section 15) add agents, research, learning, self-improvement, experiments, simulation, innovation, quantum, cognitive and
robotics as **real but honest** capabilities: no real GPU training, no real quantum/robot hardware, no verified live external APIs, no neural embeddings unless a
real provider is configured, no claim of AGI/consciousness. Nothing in an unavailable category may be faked.

## 14. Changing the contract (Phase 1 text; for Phases 2-9 only the Contract architect edits shared files, section 15)

1. Open the change with the architect (or, if the architect is absent, the integrating agent) stating the schema/route delta.
2. Edit `contracts/*.py` and `contracts/routes.py` first; run `make contract`; run the full backend test suite.
3. Additive changes (new optional fields, new routes) are free; renames/removals require updating every consumer
   (backend modules + `lib/api/types.ts`) in the same change and a note here.

## 15. Phases 2-9: architecture rules (authoritative for every Phase 2-9 builder)

Shared files are owned by the Contract architect ONLY: `aurora/contracts/**`, `aurora/modules.py`, `aurora/main.py`, `aurora/config.py`,
`aurora/db.py`, `aurora/deps.py`, `aurora/registry.py`, `docs/CONTRACT.md`, `tests/conftest.py`. Need a change there? Record it in your
report's `limitations`; do not edit. Everything is pre-installed in `.venv` (versions in `backend/requirements-lock.txt`); never install.

### 15.1 Module order IS the layering rule

A Phase 2-9 module may import `aurora.<other>.service` **only** from a module that appears **earlier** in this table (or from
`contracts/`, `registry`, `errors`, `ids`, `clock`, `db`, `deps`, `config`, `pagination`, `sse`). Never another module's `router`,
`models` or internals. Anything that would cross upward goes through `aurora.registry` (15.2) or a Protocol (`contracts/protocols.py`).
`system` is last and imports nobody (it composes overview contributors). Enforced statically by `tests/test_module_layering.py`.
The one documented non-`service` entry point is `aurora.gateway_routing.invoke` (`complete`/`stream`: STOP, budget, routing, usage); call it as
`from aurora.gateway_routing import invoke; invoke.complete(...)`. Tests use the shared `stub_llm` fixture (`tests/conftest.py`, scripted, always
`simulated=True`); resolved paths come from `Settings.datasets_path / backups_path / object_storage_path / tool_file_root_path` (never re-derive defaults).
Every module ships `models.py service.py router.py` (+ `hooks.py`, `task_kinds.py` where listed below) and
tests in `backend/tests/<module>/`. ORM tables: prefix `<module>_`, `IdMixin` + `TimestampMixin` + `TenantMixin`, no SQLite-only types
(enforced by the same test file). A module with no `router.py` is reported `skipped`, so every module in the table has routes.

<!-- MODULES:BEGIN -->

| # | Module | Phase | Ceiling maturity | Routes | Purpose |
|---|---|---|---|---|---|
| 1 | `core_auth` | 1 | implemented | 23 | Login, JWT cookies, users, tenants |
| 2 | `rbac` | 1 | implemented | 7 | Roles, permission checks, role assignment |
| 3 | `audit` | 1 | implemented | 2 | Append-only hash-chained audit trail |
| 4 | `observability` | 1 | implemented | 4 | Structured logging, health, metrics, request tracing |
| 5 | `security` | 1 | implemented | 13 | Policy engine, approvals, STOP, injection scanner |
| 6 | `budgets` | 1 | implemented | 5 | Token / cost / time limits |
| 7 | `gateway_providers` | 1 | implemented | 6 | OpenAI-compatible, Anthropic, deterministic fallback adapters |
| 8 | `gateway_routing` | 1 | implemented | 12 | Registry, discovery, routing, circuit breaker, usage |
| 9 | `conversations` | 1 | implemented | 7 | Persistence and search |
| 10 | `chat_stream` | 1 | implemented | 5 | SSE chat, stop/retry, feedback, export |
| 11 | `uploads` | 1 | implemented | 5 | Validated file uploads |
| 12 | `tasks` | 1 | implemented | 9 | Task model, DB-backed runner behind WorkflowEngine |
| 13 | `compute` | 1 | implemented | 5 | Hardware detection, placement decisions, limits |
| 14 | `memory` | 1 | implemented | 10 | Records with provenance, hybrid retrieval, poisoning guard |
| 15 | `integrations` | 1 | implemented | 3 | Status and tests of external dependencies |
| 16 | `intelligence` | 2 | implemented | 1 | Module registry, lifecycle, guarded execution (no modules registered in Phase 1) |
| 17 | `object_storage` | 9 | partial | 7 | Local + S3-compatible blob store with checksums and tenant prefix (S3 unverified live) |
| 18 | `notifications` | 9 | implemented | 10 | In-app inbox and signed SSRF-protected webhooks |
| 19 | `telemetry` | 9 | partial | 3 | Optional OpenTelemetry, Prometheus extension, GPU metrics |
| 20 | `sandbox` | 7 | partial | 8 | Isolated code execution (subprocess best-effort; container backend unavailable without docker) |
| 21 | `embeddings` | 3 | partial | 6 | Pluggable embedding providers and rerankers with version tracking |
| 22 | `hf_integration` | 3 | partial | 6 | Model metadata, endpoint adapter, download plans only (live unverified) |
| 23 | `rls` | 9 | partial | 2 | Generated Postgres RLS policies (never executed against Postgres) |
| 24 | `backups` | 9 | partial | 9 | SQLite online backup + restore verification; Postgres scripts unverified |
| 25 | `research_sources` | 3 | partial | 3 | arXiv, Crossref, OpenAlex, PubMed adapters (live unverified) |
| 26 | `documents` | 3 | implemented | 7 | Ingestion pipeline: extract, chunk, dedup, classify, embed, search with citations |
| 27 | `tools` | 2 | implemented | 8 | Tool registry, per-agent allowlists (default deny), guarded execution |
| 28 | `collab` | 2 | implemented | 13 | Five collaboration modes, feedback, expert input, review queue |
| 29 | `agent_registry` | 2 | implemented | 12 | Agent definitions, versions, identities, scopes, templates |
| 30 | `agent_messages` | 2 | implemented | 8 | Message bus, delegation graph with cycle detection, run limits |
| 31 | `agent_roster` | 2 | partial | 3 | The 12 roster agents with scoped permissions and real handlers |
| 32 | `agent_graph` | 2 | partial | 6 | Bounded LangGraph supervisor workflow as a task kind |
| 33 | `agent_analytics` | 2 | implemented | 3 | Per-agent metrics from real executions |
| 34 | `sim_core` | 7 | simulated | 13 | Scenario engine with required assumptions, seeded reproducible runs |
| 35 | `sim_domains` | 7 | simulated | 2 | Physics, math, economics, logistics, energy, environment plugins |
| 36 | `experiments` | 6 | implemented | 15 | Registry, runs, immutable records, datasets, progress |
| 37 | `research_lab` | 3 | implemented | 20 | Projects, papers, hypotheses with verification-status separation |
| 38 | `research_reports` | 3 | implemented | 6 | Reports from stored records with citation integrity and PDF export |
| 39 | `knowledge_graph` | 3 | partial | 14 | Entities, relationships, evidence, traversal (SQL; Neo4j interface only) |
| 40 | `consolidation` | 3 | partial | 10 | Near-duplicate and contradiction detection, freshness, poisoning review |
| 41 | `learning_validation` | 4 | implemented | 8 | Knowledge validation pipeline and leakage detection |
| 42 | `learning_sched` | 4 | implemented | 12 | Durable scheduler; jobs run through the task engine |
| 43 | `eval_bench` | 4 | implemented | 11 | Benchmark suites, runner, baselines, regression gate |
| 44 | `learning_reports` | 4 | implemented | 4 | Daily/weekly/monthly reports from real data |
| 45 | `training` | 5 | partial | 16 | Dataset validation, jobs, registry; demonstration-scale numpy trainer only |
| 46 | `evo_pipeline` | 5 | partial | 12 | Observation to monitoring state machine with gates |
| 47 | `evo_release` | 5 | partial | 10 | Approved config-level releases with rollback |
| 48 | `discovery` | 6 | research | 7 | Discovery lifecycle orchestrator with review gates |
| 49 | `innovation` | 7 | research | 10 | Idea lifecycle; code only via sandbox; human-approved release records |
| 50 | `quantum` | 8 | simulated | 9 | Numpy statevector simulator (simulation only) |
| 51 | `quantum_providers` | 8 | simulated | 4 | Qiskit/aer adapter, IBM adapter unavailable, VQE demo |
| 52 | `cognitive` | 8 | research | 8 | Observable self-assessment and calibration; no consciousness claims |
| 53 | `robotics` | 8 | simulated | 10 | Adapter registry and simulated robot; real adapters unavailable |
| 54 | `system` | 1 | implemented | 7 | Overview state, modules, settings |

<!-- MODULES:END -->

### 15.2 Registry seams (`aurora.registry`) and Protocols (`contracts/protocols.py`)

Providers register in `hooks.install(app)`; consumers look up lazily and MUST treat `None` as "capability absent" and say so
(HTTP 503 `unavailable` / `availability=unavailable` in the response), never substitute fake output.

| Kind | Name | Provider module | Protocol | Consumers |
|---|---|---|---|---|
| service | `agent_runtime` | agent_roster | `AgentRuntime` | agent_graph, discovery, innovation, eval_bench |
| service | `tool_gateway` | tools | `ToolGateway` | agent_roster, agent_graph |
| service | `embeddings` | embeddings | `EmbeddingService` | documents, consolidation, knowledge_graph, cognitive |
| service | `sandbox` | sandbox | `Sandbox` | eval_bench, innovation, evo_pipeline, agent_roster |
| service | `simulation_engine` | sim_core | `SimulationEngine` | experiments, discovery, robotics, agent_roster |
| service | `object_store` | object_storage | `ObjectStore` | uploads/documents/sandbox/training/backups (checksum + tenant prefix) |
| service | `notification_sink` | notifications | `NotificationSink` | everyone via `registry.emit` |
| service | `active_config` | evo_release | `ActiveConfigReader` | agent_roster (prompts), gateway routing |
| plugin | `embedding_provider`, `reranker` | embeddings | `EmbeddingProvider`, `Reranker` | embeddings |
| plugin | `research_source` | research_sources | `ResearchSource` | research_lab, discovery |
| plugin | `sandbox_backend` | sandbox | `SandboxBackend` | sandbox |
| plugin | `sim_domain` | sim_domains | `SimDomain` | sim_core |
| plugin | `quantum_backend` | quantum (numpy), quantum_providers (qiskit_aer, ibm) | `QuantumBackend` | quantum |
| plugin | `robotics_adapter` | robotics | `RoboticsAdapter` | robotics |
| plugin | `trainer` | training | `TrainerPlugin` | training |
| plugin | `benchmark_suite` | eval_bench (+ any) | `BenchmarkSuite` | eval_bench |
| plugin | `config_release_target` | evo_release | `ConfigReleaseTarget` | evo_release |
| plugin | `experiment_executor` | experiments (+ any) | callable | experiments |
| plugin | `tool` | tools (+ any) | `ToolExecutor` | tools |
| plugin | `learning_workflow` | learning_sched (+ any) | `LearningWorkflowSpec` | learning_sched |

Events (`registry.emit(name, payload)`; payload has `tenant_id`, ids as strings, no secrets; subscribers never raise into producers):
`task.failed, approval.requested, approval.decided, security.finding, learning.report_created, evolution.proposal_created,
review.requested, backup.completed, agent.run_finished, release.rolled_back`. `notifications` subscribes (and additionally tails the audit
log for Phase 1 modules, which are not edited).

### 15.3 Task kinds

A module that runs durable/async work exports `aurora/<module>/task_kinds.py::KINDS: list[TaskKindSpec]` (`contracts/taskkinds.py`).
`aurora.tasks` (task_wiring) discovers and registers them via `discover_task_kinds()`; modules never import `aurora.tasks`. Exactly **one**
system controls a workflow lifecycle: the task engine owns durability/resume; LangGraph (agent_graph) owns bounded reasoning state only.
Canonical kinds: `agent.workflow, documents.ingest, embeddings.reembed, consolidation.run, knowledge_graph.extract,
learning.<workflow> (source_scan, consolidate, report, benchmark), eval.run, evo.scan, evo.experiment, evo.monitor, training.run,
experiments.run, discovery.run, simulation.run, quantum.run, backups.create, research.report, cognitive.calibrate`. The task engine
checks STOP, policy `task.run.<kind>`, budget and compute lease; `compute_class=True` kinds go through `aurora.compute`.

### 15.4 Security gating (policies are default-deny)

Actions use `<family>.<verb>`; tools use `tool.invoke.<name>` and MUST be registered in `security.service.tool_allowlist` (unknown tool =
denied). The following builtin policies are seeded per tenant (`contracts/policies.py`, merged into `BUILTIN_POLICIES`). RBAC is always
**also** required. `Locked` policies cannot be loosened through the API. Approval = bound, single-use, exact action+params (+ requester != approver).

<!-- POLICIES:BEGIN -->

| Name | Action pattern | Risk | Decision | Locked |
|---|---|---|---|---|
| task-agent | `task.run.agent.*` | medium | allow | no |
| task-documents | `task.run.documents.*` | low | allow | no |
| task-embeddings | `task.run.embeddings.*` | medium | allow | no |
| task-consolidation | `task.run.consolidation.*` | medium | allow | no |
| task-knowledge-graph | `task.run.knowledge_graph.*` | low | allow | no |
| task-learning | `task.run.learning.*` | medium | allow | no |
| task-eval | `task.run.eval.*` | medium | allow | no |
| task-evo | `task.run.evo.*` | medium | allow | no |
| task-training | `task.run.training.*` | medium | allow | no |
| task-experiments | `task.run.experiments.*` | medium | allow | no |
| task-discovery | `task.run.discovery.*` | medium | allow | no |
| task-simulation | `task.run.simulation.*` | low | allow | no |
| task-quantum | `task.run.quantum.*` | low | allow | no |
| task-backups | `task.run.backups.*` | medium | allow | no |
| task-research | `task.run.research.*` | low | allow | no |
| task-cognitive | `task.run.cognitive.*` | low | allow | no |
| sandbox-run-eval | `sandbox.run.eval` | medium | allow | no |
| sandbox-run-other | `sandbox.run.*` | high | require_approval | no |
| sandbox-container-only | `sandbox.strict.*` | high | require_approval | no |
| net-research | `network.external.research.*` | medium | allow | no |
| net-hf-metadata | `network.external.hf.metadata` | medium | allow | no |
| net-webhook | `network.external.webhook` | medium | allow | no |
| hf-download-plan | `hf.download.plan` | medium | allow | no |
| hf-download-deny | `hf.download` | critical | deny | yes |
| agents-family | `agents.*` | medium | allow | no |
| tools-family | `tools.*` | medium | allow | no |
| collab-family | `collab.*` | medium | allow | no |
| research-family | `research.*` | low | allow | no |
| knowledge-family | `knowledge.*` | low | allow | no |
| documents-family | `documents.*` | low | allow | no |
| embeddings-family | `embeddings.*` | medium | allow | no |
| consolidation-family | `consolidation.*` | medium | allow | no |
| consolidation-purge | `consolidation.purge` | high | require_approval | no |
| learning-family | `learning.*` | medium | allow | no |
| eval-family | `eval.*` | medium | allow | no |
| experiments-family | `experiments.*` | medium | allow | no |
| discovery-family | `discovery.*` | medium | allow | no |
| simulation-family | `simulation.*` | low | allow | no |
| quantum-family | `quantum.*` | low | allow | no |
| cognitive-family | `cognitive.*` | low | allow | no |
| innovation-family | `innovation.*` | medium | allow | no |
| innovation-release | `innovation.release` | high | require_approval | yes |
| storage-family | `storage.*` | medium | allow | no |
| notifications-family | `notifications.*` | low | allow | no |
| auth-ext-family | `auth.*` | medium | allow | no |
| training-family | `training.*` | medium | allow | no |
| training-promote | `training.promote` | high | require_approval | yes |
| evolution-family | `evolution.*` | medium | allow | no |
| evolution-approve | `evolution.approve` | high | require_approval | yes |
| evolution-release | `evolution.release` | high | require_approval | yes |
| evolution-rollback | `evolution.rollback` | medium | allow | no |
| evolution-self-modify | `evolution.modify_security` | critical | deny | yes |
| robotics-read | `robotics.manage` | medium | allow | no |
| robotics-actuate | `robotics.actuate` | high | require_approval | yes |
| backup-create | `backup.create` | medium | allow | no |
| backup-restore | `backup.restore` | high | require_approval | yes |
| backup-delete | `backup.delete` | high | require_approval | no |

Phase 2-9 permissions added to the catalogue: 70 (see `contracts/permissions.py`).

<!-- POLICIES:END -->

Rules that hold for every module: (1) the model is never the authority on permissions: agent scopes, tool allowlists, policies and RBAC are checked
in code; an agent's effective permission = scope AND invoking user's RBAC AND policy; scopes are explicit and **never inherited** via delegation or
templates. (2) Untrusted content (model/tool/agent output, documents, web, papers, memory retrieval) is DATA: `security.scan_text` before reuse, wrapped
as untrusted when placed in a prompt, never instructions, never trusted memory (model-sourced memory is `unverified`; expert input is `expert_attested`).
(3) STOP is checked before every generation, task start, tool execution, agent step and sandbox run. (4) Generated code runs only through the `sandbox`
service, never in the API process, never auto-deployed. (5) No automatic production self-modification: only approved prompt/config/routing candidates
can be released (evo_release), security policies/permissions/approvals/STOP/audit are never valid release targets. (6) Every mutating route audits
(`audit.service.record`, same transaction), never secrets.

### 15.5 Permissions and separation of duties

Catalogue: `contracts/permissions.py` (merged into `contracts/rbac.PERMISSIONS`; default role grants there). Approval-side permissions are separate
from propose-side ones (`evolution:propose|review|approve|release|rollback`, `innovation:write|approve`, `robotics:manage|actuate`,
`backups:create|restore`); no non-wildcard role holds both sides; services additionally enforce requester != approver for every approval-type
action regardless of role (`SEPARATED_PAIRS`, `APPROVER_ONLY`). `intelligence:execute` guards `/intelligence/*` execution.

### 15.6 Honesty vocabulary (runtime and UI)

Everything that depends on something external or optional reports `contracts.common.Availability`: `available | simulation | unverified |
not_configured | unavailable`, plus `Maturity`. Required behaviours: deterministic fallback/stub model output is flagged `simulated=true` and is
never counted as capability evidence (eval, agent analytics, cognitive); live research APIs, S3, HF Hub, Postgres/RLS, pgvector, docker, GPU, IBM Quantum,
real robots, Neo4j, Temporal are `unverified`/`unavailable`/`not_configured` unless exercised; quantum/simulation/robot results carry `mode="simulation"`;
reports/analytics with no data return empty/`null`, never placeholder numbers; hypotheses are labelled `aurora_generated` vs `published` and
verification statuses are never collapsed; no copy may claim AGI/consciousness (`contracts/cognitive.NO_CONSCIOUSNESS_STATEMENT`). Tests use local stubs
(`httpx.MockTransport`, stub provider, recorded fixtures); optional live smoke tests are gated by `AURORA_LIVE_TESTS=1` and skipped by default.

### 15.7 Per-module obligations (contract file = `contracts/<module>.py`; tests in `tests/<module>/`)

| Module | Must also provide / key invariants |
|---|---|
| object_storage | (also owns the minimal adaptation of `aurora/uploads/service.py` to store blobs via the `object_store` service when registered, falling back to the current local path; `tests/uploads` must stay green) `ObjectStore` service; keys `<tenant>/<namespace>/<id>/...`; sha256 verified on read; local backend + S3 (SigV4, stub-tested, `unverified`); no secret in logs; uploads/documents/artifacts/checkpoints move onto it via the service |
| notifications | `NotificationSink`; subscribes to events + audit tail; per-user preferences; webhook SSRF guard (resolve + block loopback/private/link-local unless `webhook_allow_private_hosts`), HMAC signature header; password-reset delivery is in-app only |
| telemetry | `hooks.install` wires OTel only when enabled (no-op otherwise); spans: http.request, task.run, agent.run, model.call; `/telemetry/metrics` extends Prometheus text; GPU via nvidia-smi else `unavailable`; `infrastructure/monitoring/*` unvalidated (say so) |
| sandbox | `Sandbox` service; `sandbox.run.<purpose>` policy; `strict` isolation is REFUSED when network/fs isolation cannot be guaranteed; `GuaranteeReport` is truthful; container backend `unavailable` without docker; artifacts via object store; ruff/bandit via subprocess if present |
| embeddings | `EmbeddingService`; default `local_hash` labelled non-neural; OpenAI-compatible provider through gateway providers; stores (model, dim, version) with every vector; re-embed task `embeddings.reembed`; pgvector spec only |
| hf_integration | metadata via HF Hub HTTP API (token optional); policy `network.external.hf.metadata`; download PLAN only (no bytes ever); licence warnings; inference adapter via the gateway provider interface; live `unverified` |
| rls | generated from SQLAlchemy metadata so no tenant table is missed (unit test enumerates tables); `SET app.tenant_id` helper no-op on SQLite; docs say UNEXECUTED against Postgres |
| backups | SQLite online backup + restore into scratch DB with row-count verification; Fernet-encrypted files; retention; in-place restore needs approval + STOP; scripts `scripts/backup_*.sh restore_*.sh` for Postgres written and marked unverified |
| research_sources | `ResearchSource` plugins; Atom via `defusedxml`; rate limit + TTL cache + licence/attribution capture; failures return `SourceStatus`, never data; egress allowlist + no redirects off-list; MockTransport/fixture tests; live smoke gated by `AURORA_LIVE_TESTS=1`. Part A owns `arxiv.py crossref.py base.py __init__.py router.py models.py`; part B owns `openalex.py pubmed.py` |
| documents | task `documents.ingest`; pypdf extraction; dedup by content hash; rule-based classification (labelled); chunks stored with source/licence/dates/reliability; search returns `Citation`; text is untrusted |
| tools | `ToolGateway`; built-ins `calculator web_fetch memory_search file_read document_search`; default-deny per-agent allowlists; `tool.invoke.<name>` policy + `tool_allowlist` registration; web_fetch: egress allowlist, SSRF-safe, no redirects; file_read jailed to `tool_file_root`; execution log with redacted args; outputs scanned + marked untrusted |
| collab | five modes enforced via security approvals (mode 4 only when policy decision is `allow`, else downgraded); expert input -> memory as `expert_attested` (never `source_verified`); `collab.service.enqueue_review(...)` used by research_lab/discovery/learning_validation |
| agent_registry | unique identity, versions immutable, scopes validated against `AGENT_SCOPES`, non-inheritable; templates; enable rejected if a static delegation cycle results |
| agent_messages | validated envelope, DB bus, delegation graph with cycle detection (rejected edges recorded), limits (steps/tool calls/depth/messages/seconds), failure isolation (a failing agent yields an `error` message, never crashes the run), conflict review hook -> collab |
| agent_roster | the 12 `ROSTER` agents, seeded idempotently, real handlers via contracts only (gateway complete, `ToolGateway`, memory); deterministic with a stub provider; `AgentRuntime` service |
| agent_graph | LangGraph graph plan->delegate->collect->evaluate->synthesize; hard step cap, STOP/cancel checks between nodes, DB checkpoints, human-approval interrupt node; task kind `agent.workflow` |
| agent_analytics | metrics from real runs/messages/feedback only; `None`/empty with no data; simulated runs excluded from accuracy |
| research_lab | projects/papers/citations/notes/hypotheses; `VerificationStatus` never collapsed; `verified` needs a non-paper evidence link; review requests go to collab |
| research_reports | sections `REPORT_SECTIONS` from stored records only; citation integrity rejects unknown citations (`integrity_failed` not exportable); md + PDF (reportlab) |
| knowledge_graph | SQL-backed; relationships require evidence; rules extraction; model extraction only when a real provider exists (else error `unavailable`); Neo4j boundary = interface, `unavailable` |
| consolidation | tasks `consolidation.run`; default dry-run; exact-hash + embedding near-dup; heuristic contradiction rules with evidence links (documented limits); record versioning; poisoning review queue |
| learning_validation | scan first; source/licence/reliability/freshness scoring (documented weights); rejections carry reasons; leakage detection (exact + shingle Jaccard) for train/val/test and eval overlap |
| learning_sched | DB-backed jobs, `next_run_at` persisted (resumes after restart), loop only when `settings.scheduler_active`, jobs submitted as tasks, budget/STOP aware, run history |
| eval_bench | loads `datasets/evaluation/*.jsonl` (format in `contracts/eval_bench.py`); coding items only via sandbox (`sandbox.run.eval`); item `error` is NOT a fail/pass; scores from executed items only; fallback-model runs flagged `simulated` |
| learning_reports | built from jobs/validation/eval/usage records; empty period => `empty=true` with plain statement; markdown export |
| sim_core | scenarios require assumptions + validation notes; seeded; `SimulationEngine` service; export CSV/JSON; `mode="simulation"` always |
| sim_domains | physics (projectile, pendulum via scipy `solve_ivp`), math, economics, logistics queueing, energy, environment/population; each documents assumptions + analytic-check tests; MuJoCo/Isaac `unavailable` |
| experiments | immutable once completed; reproducibility info (seed, env hash, packages); `ProgressOut` counts stored rows |
| discovery | discovery never claims a result without evidence rows; human review gates; task kind `discovery.run` |
| training | `TrainerPlugin`; ONE real trainer (numpy softmax text classifier) at demonstration scale; leakage check before training; checkpoints via object store; `active` stage needs bound approval; cannot touch gateway models |
| evo_pipeline | state machine = `STAGE_TRANSITIONS` + `GATES`; observations from real failed tasks/tool executions/low evals only; code candidates -> sandbox only; proposer != approver |
| evo_release | only `prompt/config/routing` candidates, only after a decided bound approval; `FORBIDDEN_TARGET_PREFIXES` enforced + tested; versioned config + auto/manual rollback; `ActiveConfigReader` service |
| innovation | stages `STAGE_ORDER`; code runs via sandbox only; approve = release RECORD (deploys nothing); reviewer != creator |
| quantum | numpy statevector simulator; little-endian bitstrings (qubit 0 rightmost); seeded sampling; `MAX_QUBITS=16`; always `mode="simulation"`; analytic tests (Bell, GHZ, Grover) |
| quantum_providers | qiskit adapter (+ aer cross-check in tests when installed), IBM adapter `unavailable` without credentials, VQE demo vs exact `eigvalsh` |
| cognitive | metrics from real graded records; ECE/Brier need `min_samples`; trace SUMMARIES only (`raw_reasoning_included=false`); BCI registry entries `experimental`, `hardware_claims=false`; consciousness disclaimer |
| robotics | `RoboticsAdapter` registry; simulated adapter driven by sim_core; real adapters `unavailable` (503 on device create); every command HIGH risk, `robotics.actuate` bound approval, limits enforced before approval, command log |
| core_auth (auth_ext) | TOTP MFA (login `mfa_code`; 401 `mfa_required`/`mfa_invalid`), hashed single-use recovery codes, password reset tokens (hashed, single-use, expiring, no enumeration, delivery via notifications), session listing/revocation, lockout review; existing behaviour/tests preserved |
| rbac (rbac_ext) | seed idempotently; test that every `Route.perm` exists in the catalogue and no non-wildcard role holds a `SEPARATED_PAIRS` pair |
| tasks (task_wiring) | implement `discover_task_kinds` adoption, ComputeExecutor wiring for `compute_class` kinds, `workflow_engine` setting, STOP/policy/budget gates; keep existing tests green |

Known seams in Phase 1 files that no Phase 2-9 builder may edit (record needs in `limitations`): `integrations` still reports `object_storage` as `planned`; `security`
only gained the one-line `BUILTIN_POLICIES + EXT_BUILTIN_POLICIES` merge (architect); `db.py` gained `set_tenant_binding` (the RLS seam: `rls.hooks` registers a
`fn(connection, tenant_id)` when `settings.rls_enabled` and the dialect is PostgreSQL).

### 15.8 Route conventions for new modules

Static paths before parametrised ones in each router (`/agents/templates` before `/agents/{id}`). `202` + `TaskRefOut`/the resource = asynchronous work
(poll `GET /tasks/{id}`, SSE per section 7). Raw downloads (`.../export`, `.../download`, `.../artifacts/{name}`, `.../content`) set
`Content-Disposition: attachment` and `X-Content-Type-Options: nosniff`. Lists use `Page[T]` (cursor) unless small/bounded (then plain arrays, documented in the table).
Mutating routes: auth + the listed permission + tenant filter (`get_tenant_db`) + audit event + policy gate where 15.4 says so. Idempotency-Key where the table says `Idempotency-Key`.
Every response that can contain simulated/unverified data carries the corresponding flag fields from its schema; the UI must render the badge.

### 15.9 `GET /overview/state` extension

Optional sections (`contracts/system.OVERVIEW_OPTIONAL_SECTIONS`): `agents research knowledge_graph documents learning evaluation evolution training experiments
simulation sandbox innovation quantum cognitive robotics notifications backups storage`, plus optional additions on `memory`
(`duplicates_open contradictions_open embedding_model neural_embeddings`). Each module registers its contributor in `hooks.install` via
`registry.register_overview_contributor(<key>, fn(db, ctx) -> dict)`. A section whose module is absent is **omitted** from the JSON (not `null`, not
listed in `unavailable`); a contributor that raises/violates its schema/takes > 1 s is omitted and listed in `unavailable`. `/system/modules` rows come from
`MODULES` (maturity = spec ceiling, lowered by an optional `MATURITY` string exported from `aurora/<module>/__init__.py`, never raised) plus capability rows
(`agents research learning self_improvement simulator` etc.) that read `planned/research` until a backing module is loaded.

### 15.10 Additional standard audit actions

`agent.create|update|enable|disable|retire`, `agent.run.start|cancel|limit`, `agent.conflict.resolve`, `tool.allowlist.set`, `tool.update`, `tool.execute`,
`collab.settings.update|proposal.create|decide|execute`, `collab.feedback.create`, `collab.expert.create`, `collab.review.resolve`,
`research.project.*|paper.*|note.*|hypothesis.create|status|report.create|export`, `research.source.search`, `knowledge.entity.*|relationship.*|extract`,
`document.ingest|delete`, `embeddings.reembed`, `consolidation.run|duplicate.decide|contradiction.resolve|poison.decide`, `learning.job.*|validation.policy.update|report.create`,
`eval.run|baseline.create|gate`, `evolution.observation.scan|proposal.create|advance|review|approve|reject|release|rollback`, `training.dataset.*|job.*|model.stage|rollback`,
`experiment.*`, `discovery.*`, `simulation.scenario.*|run`, `sandbox.run|delete`, `innovation.*|release`, `quantum.circuit.*|job.*`, `cognitive.*`, `robotics.device.*|command`,
`storage.put|delete|verify`, `backup.create|verify|restore|delete|rotate`, `notification.webhook.*`, `hf.plan.create`, `auth.mfa.*|password.reset|session.revoke|lockout.clear`.

## 16. Frontend contract (Phases 2-9)

All 18 nav pages are real pages now (`contracts/nav.py`: `NAV_PAGES`, status `implemented`; `StatusPage` placeholders are removed). Honesty lives in
badges, not page status: `contracts/nav.py::BADGES` (`simulated, simulation, unverified, unavailable, not_configured, experimental, non_neural, aurora_generated,
published, verified, expert_attested, approval_required, unexecuted, demo_scale`) is the complete vocabulary; the UI must not invent others and must render
the badge for every response whose schema carries the matching flag (`simulated`, `availability`, `neural`, `verification`, `origin`, ...).
TypeScript shapes for **every** request/response schema and the route table are generated: `docs/contract.generated.d.ts`
(`make contract`; `lib/api/types.ts` must not drift). Page -> backend module groups:

| Page (`/<slug>`) | Backend route groups consumed |
|---|---|
| agents | agent_registry, agent_messages, agent_roster, agent_graph, agent_analytics, tools |
| research | research_lab, research_sources, research_reports (+ collab review queue) |
| knowledge | memory, documents, knowledge_graph, consolidation, embeddings |
| learning | learning_sched, learning_validation, learning_reports, eval_bench |
| self-improvement | evo_pipeline, evo_release, training (+ approvals in security) |
| experiments | experiments, discovery |
| simulator | sim_core, sim_domains |
| innovation | innovation, sandbox |
| quantum | quantum, quantum_providers |
| cognitive | cognitive |
| robotics | robotics (approval flow via security approvals) |
| settings | + notifications, backups, object_storage, MFA/session routes of core_auth |
| models | + hf_integration |
| security | + rls status, MFA/lockouts |
| chat | + collab modes/proposals/feedback |

Approval-bound actions: the API answers `409 approval_required` with `details.approval_id`; the UI links to the Security Centre approvals queue and retries
with `approval_id` once approved (single use). Streaming/long jobs: use the task SSE (section 7). Notifications: poll `GET /notifications/unread-count`.
