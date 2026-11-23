# Aurora Environment Variables

Status: reconciled with `backend/aurora/config.py` and the other places that read the environment on 2026-11-19 (Phases 1-9). Source of truth: the code (`backend/aurora/config.py`, `core_auth/config.py`, `compute/executors.py`, `quantum_providers/providers.py`, `tasks/factory.py`, `integrations/service.py`, `system/service.py`); `docs/CONTRACT.md` section 12 and the `.env.example` / `infrastructure/deployment/env/*.example` templates may lag. **This document never reads or reproduces any real `.env`; secrets are set by the operator and never committed.** Settings that exist in code but are not in `.env.example`: `AURORA_API_PREFIX`, `AURORA_JWT_ALGORITHM`, `AURORA_JWT_ISSUER`, cookie/CSRF names (`AURORA_ACCESS_COOKIE`, `AURORA_REFRESH_COOKIE`, `AURORA_CSRF_COOKIE`, `AURORA_CSRF_HEADER`), `AURORA_REQUEST_DEADLINE_SECONDS` (120), `AURORA_IDEMPOTENCY_TTL_HOURS` (24). Scripts also read `AURORA_SEED_EMAIL/PASSWORD/NAME/TENANT`. First-admin bootstrap (read by `aurora.core_auth.config`, not `config.py`): `AURORA_BOOTSTRAP_ADMIN_EMAIL`, `AURORA_BOOTSTRAP_ADMIN_PASSWORD` (both required, password >= 10 chars; creates an `owner` only when no users exist, logs a warning, never logs the password; remove it from the environment afterwards), optional `AURORA_BOOTSTRAP_ADMIN_NAME` (default `Administrator`) and `AURORA_BOOTSTRAP_ADMIN_TENANT` (default `Aurora`). Used for the 2026-11-19 live smoke. Docker compose reads `POSTGRES_*`, `API_PORT`, `WEB_PORT`, `VLLM_MODEL` (compose-level, not backend settings).

Labels: **read** (a code path reads it), **declared-unread** (declared but no code acts on it), **probe-only** (read only to report status), **planned** (does not exist).

## Rules

- All backend variables use the `AURORA_` prefix. Loaded from process env, then `.env` (repo root or `backend/`).
- Defaults need nothing installed: SQLite file, no cloud, no external provider.
- No secret has a safe default. The dev `SECRET_KEY` exists only so `dev`/`test` boot; **`AURORA_ENV=prod` refuses to start** with the dev secret or insecure cookies.
- Never commit `.env`. Provider API keys are not env vars: they are entered via the API/UI and stored Fernet-encrypted (key from `AURORA_ENCRYPTION_KEY`, or derived from `AURORA_SECRET_KEY`). Endpoints return only `has_api_key`.
- Model IDs are never configured here; they are discovered from providers.

```mermaid
flowchart LR
  P[process env] --> S[Settings loader]
  F[".env (root or backend/)"] --> S
  D[defaults] --> S
  S -->|env=prod| G{secret strong and cookie secure?}
  G -- no --> X[refuse to start]
  G -- yes --> A[API]
  S -->|dev/test| A
```

## Backend (implemented)

| Variable | Default | Purpose |
|---|---|---|
| `AURORA_ENV` | `dev` | `dev` / `test` / `prod`. `prod` enforces strong secret and secure cookies. |
| `AURORA_HOST` | `127.0.0.1` | API bind address. |
| `AURORA_PORT` | `8000` | API port. |
| `AURORA_LOG_LEVEL` | `INFO` | Log level. |
| `AURORA_LOG_JSON` | `false` | Structured JSON logs (use `true` in prod). |
| `AURORA_DATABASE_URL` | `sqlite:///./data/aurora.db` | Any SQLAlchemy URL. SQLite for dev/test; PostgreSQL + pgvector is the production target, but Postgres deployment is out of scope in Phase 1 (CONTRACT 13). |
| `AURORA_DATABASE_SCHEMA` | empty | Postgres only. Pins `search_path` to this schema (plus `extensions`) for the app and for Alembic, which creates it with `IF NOT EXISTS`. Use it on a shared database so AURORA never touches other tables. Ignored for SQLite. |
| `AURORA_DATABASE_SYSTEM_URL` | unset | Optional second DB URL (same schema) for a role with BYPASSRLS. Used only for work that has no tenant yet: login/register/refresh/logout/password reset, token resolution, auth housekeeping and first-admin bootstrap, the task dispatcher and the learning scheduler. Unset = those paths share `AURORA_DATABASE_URL` (previous behaviour). Required for `AURORA_RLS_ENABLED=true` with a non-bypass app role; workers on this URL keep ORM tenant filters but are not RLS-enforced. |
| `AURORA_DATA_DIR` | `./data` | Local data directory (SQLite file, uploads). |
| `AURORA_AUTO_CREATE_TABLES` | `true` | Create tables on startup (dev convenience). Use migrations in prod. |
| `AURORA_SECRET_KEY` | dev-only placeholder | **Secret.** JWT signing and key-derivation fallback. Generate: `python -c "import secrets;print(secrets.token_urlsafe(48))"`. |
| `AURORA_ENCRYPTION_KEY` | empty | **Secret.** Optional Fernet key for provider API keys; derived from `SECRET_KEY` if unset. Rotating it makes stored provider keys unreadable until re-entered. |
| `AURORA_ACCESS_TTL_MINUTES` | `15` | Access JWT lifetime. |
| `AURORA_REFRESH_TTL_DAYS` | `7` | Refresh token lifetime (rotated on each refresh). |
| `AURORA_COOKIE_SECURE` | `false` | Must be `true` behind HTTPS (required in prod). |
| `AURORA_COOKIE_SAMESITE` | `lax` | Cookie SameSite policy. |
| `AURORA_ALLOW_REGISTRATION` | `true` | Allow `POST /auth/register` (creates tenant + owner). Set `false` after bootstrap. |
| `AURORA_CORS_ORIGINS` | `["http://localhost:3000","http://127.0.0.1:3000"]` | JSON list of allowed origins. |
| `AURORA_STRICT_MODULES` | `false` | `true`: a module import error aborts startup instead of marking the module `error`. |
| `AURORA_MAX_UPLOAD_MB` | `10` | Max upload size. |
| `AURORA_CLOUD_ENABLED` | `false` | Declared in `config.py` but **not read by any code** (verified by grep 2026-11-19); setting it has no effect. The per-tenant `cloud_enabled` limit (`PUT /compute/limits`) only influences the advisory `/compute/decide`, and no cloud executor exists. Contacting an external model provider is governed by the security policy `network.external.*` (default: approval required). |

## Frontend (`apps/web`, implemented)

| Variable | Default | Purpose |
|---|---|---|
| `AURORA_API_ORIGIN` | `http://127.0.0.1:8000` | Origin that Next.js rewrites `/api/v1/*` to, keeping the httpOnly cookie same-origin. Server-side only; not exposed to the browser. |

## Phase 2-9 backend settings (implemented in `config.py`; all defaults are safe and need nothing installed)

Lists are JSON in the environment (`AURORA_RESEARCH_EGRESS_ALLOWLIST='["export.arxiv.org"]'`). Secret-typed settings (`SecretStr`) are never logged or returned by any endpoint. Never put real secrets in the repo.

| Variable | Default | Purpose |
|---|---|---|
| `AURORA_WORKFLOW_ENGINE` | `db` | `db` (implemented) or `temporal` (raises `WorkflowEngineUnavailable`; no silent fallback). |
| `AURORA_DATASETS_DIR` | `<repo>/datasets` | Read-only evaluation/training datasets (eval_bench, training). |
| `AURORA_BACKUPS_DIR` | `<data_dir>/backups` | Where backup files are written (encrypted by default). |
| `AURORA_BACKUP_RETENTION_KEEP_LAST` | `7` | Default retention (newest N kept). |
| `AURORA_SANDBOX_DIR` | system temp | Parent of per-run sandbox workspaces (always deleted). |
| `AURORA_OBJECT_STORAGE_BACKEND` | `local` | `local` or `s3`. S3 is implemented and stub-tested, **unverified live**. |
| `AURORA_OBJECT_STORAGE_DIR` | `<data_dir>/objects` | Local backend root. |
| `AURORA_S3_ENDPOINT_URL`, `AURORA_S3_BUCKET`, `AURORA_S3_REGION`, `AURORA_S3_PATH_STYLE` | unset / `us-east-1` / `true` | S3-compatible endpoint settings. |
| `AURORA_S3_ACCESS_KEY_ID`, `AURORA_S3_SECRET_ACCESS_KEY` | unset | **Secrets.** Required only for the S3 backend. |
| `AURORA_RESEARCH_EGRESS_ALLOWLIST` | arXiv, Crossref, OpenAlex, NCBI E-utilities hosts | Hosts research adapters may contact (still subject to security policy `network.external.*`). |
| `AURORA_RESEARCH_CONTACT_EMAIL` | unset | Optional contact for the Crossref/OpenAlex polite pool. Not set by default; never sent unless you set it. |
| `AURORA_RESEARCH_CACHE_TTL_SECONDS` | `3600` | Research response cache TTL. |
| `AURORA_TOOL_EGRESS_ALLOWLIST` | `[]` | Hosts the `web_fetch` tool may fetch (default deny: empty = no host). No redirects followed. |
| `AURORA_TOOL_FILE_ROOT` | `<data_dir>/workspace` | Workspace jail for the `file_read` tool. |
| `AURORA_EMBEDDING_DEFAULT_PROVIDER` | `local_hash` | Default embedding provider name (local hash is non-neural and labelled). |
| `AURORA_HF_HUB_URL`, `AURORA_HF_TOKEN` | `https://huggingface.co`, unset | Hugging Face Hub metadata API; token optional and secret. |
| `AURORA_SCHEDULER_ENABLED`, `AURORA_SCHEDULER_TICK_SECONDS` | unset (= on except `env=test`), `30` | Learning scheduler loop. Jobs always run through the task engine. |
| `AURORA_OTEL_ENABLED`, `AURORA_OTEL_EXPORTER`, `AURORA_OTEL_SERVICE_NAME`, `AURORA_OTEL_EXPORTER_OTLP_ENDPOINT` | `false`, `none`, `aurora-api`, unset | OpenTelemetry; no-op unless enabled. |
| `AURORA_RLS_ENABLED` | `false` | Postgres only: per-request `SET app.tenant_id`. RLS SQL has **never been executed against Postgres**. |
| `AURORA_MFA_ISSUER`, `AURORA_PASSWORD_RESET_TTL_MINUTES` | `Aurora`, `30` | TOTP issuer label; reset token lifetime. |
| `AURORA_WEBHOOK_ALLOW_PRIVATE_HOSTS` | `false` | Tests only: lifts the SSRF block on loopback/private webhook targets. Never enable in production. |
| `AURORA_LIVE_TESTS` | `false` | `1` enables OPTIONAL live smoke tests against real public APIs (skipped by default; never required). |

## Other variables read outside `config.py`

| Variable | Read by | Purpose |
|---|---|---|
| `AURORA_CLOUD_GPU_ENDPOINT`, `AURORA_CLOUD_GPU_API_KEY` (**secret**), `AURORA_CLOUD_GPU_PRICE_PER_HOUR_USD` | `compute/executors.py` `CloudGpuExecutor.from_env` | The cloud GPU executor is **unavailable unless all three are set** (endpoint must be http/https; price > 0 so spend can be metered). It speaks Aurora's own generic job API, has only been exercised against a local stub, and is not used by in-process task kinds. |
| `AURORA_REDIS_URL` | `integrations/service.py` | **probe-only**: the Redis probe reports `configured` or `not_configured`; no backend code uses Redis. |
| `AURORA_COMMIT` | `system/service.py` | Optional commit string shown by `GET /system/version`. |
| `QISKIT_IBM_TOKEN` or `IBM_QUANTUM_TOKEN` (**secret**) | `quantum_providers/providers.py` | Only its presence is checked: with a token the `ibm_quantum` provider reports `unverified`, without it `not_configured`. Aurora never contacts IBM Quantum from this code. |
| `OTEL_*` standard variables | OpenTelemetry SDK (when `AURORA_OTEL_ENABLED=true`) | Exporter endpoint may also come from the standard env; `AURORA_OTEL_EXPORTER_OTLP_ENDPOINT` is the Aurora-named setting. |
| `AURORA_WORKFLOW_ENGINE` | `tasks/factory.py` (also a `config.py` field) | `db` or `temporal`; `temporal` raises `WorkflowEngineUnavailable` (no adapter exists). |
| `AURORA_SEED_EMAIL`, `AURORA_SEED_PASSWORD`, `AURORA_SEED_NAME`, `AURORA_SEED_TENANT` | `scripts/seed.py` | Dev seeding only. |
| `AURORA_E2E_EMAIL`, `AURORA_E2E_PASSWORD`, `A11Y_EMAIL`, `A11Y_PASSWORD` | Playwright suites | Credentials for the browser suites; `scripts/with_stack.sh` generates random ones for a throwaway stack. |
| `SMOKE_RESEARCH_EXPECT`, `SMOKE_SKIP_LIVE` | `scripts/smoke_live.py` / `smoke.py` | `SMOKE_RESEARCH_EXPECT=1` requires research results (use with a stubbed transport); `SMOKE_SKIP_LIVE` skips the Phase 2-9 live checks. |
| `AURORA_API_ORIGIN` | `apps/web` and `apps/admin` `next.config.ts` | Rewrite target for `/api/v1/*`. |
| `ADMIN_PORT`, `API_PORT`, `WEB_PORT`, `POSTGRES_*`, `VLLM_MODEL`, `HUGGING_FACE_HUB_TOKEN` (**secret**), `MINIO_ROOT_USER`, `MINIO_ROOT_PASSWORD` (**secret**), `OLLAMA_PORT`, `OTLP_HTTP_PORT`, `PROMETHEUS_PORT`, `TEMPORAL_PORT` | `docker-compose.yml` | Compose-level, not backend settings. **Compose was never run.** |

## Not implemented (do not set expecting an effect)

Redis-backed shared state, MLflow tracking URI, Temporal address, rate-limit tuning, JWT key-ID rollover, KMS settings, SSO/OIDC settings, email/SMTP. None of these exist in code.

## Production checklist

1. `AURORA_ENV=prod`, unique `AURORA_SECRET_KEY` (>= 48 random chars), explicit `AURORA_ENCRYPTION_KEY`.
2. `AURORA_COOKIE_SECURE=true` behind HTTPS; restrict `AURORA_CORS_ORIGINS` to real origins.
3. `AURORA_ALLOW_REGISTRATION=false` after creating the first owner.
4. `AURORA_AUTO_CREATE_TABLES=false`; apply migrations.
5. `AURORA_LOG_JSON=true`; keep secrets in a secret manager, not in the repo.
6. Set `AURORA_STRICT_MODULES=true`; leave `AURORA_WEBHOOK_ALLOW_PRIVATE_HOSTS=false`; set `AURORA_TOOL_EGRESS_ALLOWLIST` only to hosts you accept agents fetching; keep `AURORA_RLS_ENABLED=false` unless you have run and reviewed the generated policies on Postgres (never executed here); set `AURORA_SCHEDULER_ENABLED=false` on any instance that should not run learning jobs.
7. Governance context: see `docs/SECURITY_AND_SAFETY.md` (NIST AI RMF 1.0 and the Generative AI Profile, NIST AI 600-1: https://www.nist.gov/itl/ai-risk-management-framework).
