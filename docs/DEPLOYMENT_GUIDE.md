# Aurora Deployment Guide

Reconciled with the repository on 2026-11-19. **Nothing in this guide has been deployed.** The only runs ever performed are local processes on the Apple M5 development machine (SQLite, `uvicorn` + `next start`; Phase 1 live smoke on 2026-11-19). Docker, Docker Compose, Redis, MinIO/S3, Temporal, GPU serving, OpenTelemetry collectors, Prometheus and hosted CI were **never executed** (none is installed or available here). Update 2026-11-20/21: Alembic 0001-0003 were applied to a Supabase PostgreSQL 17.6 database in an isolated `aurora` schema and `tests/core_auth` passed on it; pgvector is enabled there but unused. Treat every container, compose and monitoring instruction below, and Postgres beyond that, as **unverified**. Honesty rule: anything not installed or not configured is reported as `unavailable` / `not_configured`, never faked. Where this guide and the code disagree, the code wins.

Labels: **verified-live** (ran locally), **verified-with-stub**, **unverified** (written, never run), **unavailable** (`docs/INTELLIGENCE_MODULES.md` section 1).

## 1. Deployment tiers

| Tier | Database | Inference | Workflow | Status |
|---|---|---|---|---|
| Dev (default) | SQLite file `backend/data/aurora.db` | `local_fallback` (not an LLM) or any OpenAI-compatible endpoint | `DbWorkflowEngine` (threads) | **verified-live** |
| Single-node prod | PostgreSQL + pgvector | vLLM / Ollama / external provider | `DbWorkflowEngine` | **partly verified** (Postgres 17.6: migrations + `core_auth` only; RLS SQL run on a scratch schema, not enabled in the app) |
| Scaled prod | PostgreSQL (HA) | vLLM on GPU nodes + optional cloud | Temporal | **unavailable** (no Temporal adapter; `AURORA_WORKFLOW_ENGINE=temporal` errors) |

```mermaid
flowchart LR
  B[Browser] -->|HTTPS| P[Reverse proxy / TLS: operator-provided]
  P --> W[Next.js web :3000]
  P --> AD[Next.js admin :3001, operators only]
  W -->|rewrite /api/v1/*| A[FastAPI :8000: single process]
  AD -->|rewrite /api/v1/*| A
  A --> D[(SQLite dev / PostgreSQL+pgvector prod, partly verified)]
  A --> FS[(Data dir: uploads, objects, backups, sandbox artifacts)]
  A --> G[Model gateway adapters]
  G --> L[vLLM / Ollama / LM Studio: not installed]
  G --> X[Optional external provider: not configured]
  G --> F[local-fallback: simulated]
  A --> T[DbWorkflowEngine threads + learning scheduler loop]
  A -.-> OT[OTLP collector: opt-in, never run]
  A --> M[/api/v1/metrics and /telemetry/metrics: Prometheus text/]
```

## 2. Local development (verified-live)

Prereqs: Python >= 3.11 (project venv `.venv`, CPython 3.12.14), Node 24, npm 11. No Docker, Postgres or Redis needed. All Phase 2-9 Python dependencies are pre-installed in `.venv` (`backend/requirements-lock.txt`); **do not pip/npm install ad hoc**.

```
make api      # FastAPI on :8000
make web      # Next.js on :3000, proxies /api/v1/* to AURORA_API_ORIGIN (default http://127.0.0.1:8000)
make test && make lint && make build
make smoke-stack   # throwaway temp-DB stack with random credentials (scripts/with_stack.sh); needs `make build` first
```

Always use `.venv/bin/...`, never system Python 3.9. Tables are created by `create_all` at startup; Alembic `0001` + `0002` exist (tested up/down on SQLite only). First admin: set `AURORA_BOOTSTRAP_ADMIN_EMAIL` and `AURORA_BOOTSTRAP_ADMIN_PASSWORD` (>= 10 chars) for the first start, then remove them from the environment. Never read or commit `.env`.

## 3. Configuration (`AURORA_*`)

Full list: `docs/ENVIRONMENT_VARIABLES.md`. Production requirements (the API refuses to start otherwise): `AURORA_ENV=prod`, `AURORA_SECRET_KEY` >= 32 chars (not the dev default), `AURORA_COOKIE_SECURE=true`. Also set a separate `AURORA_ENCRYPTION_KEY` (Fernet), `AURORA_ALLOW_REGISTRATION=false` after the first owner exists, explicit `AURORA_CORS_ORIGINS`, `AURORA_STRICT_MODULES=true`, `AURORA_LOG_JSON=true`, `AURORA_AUTO_CREATE_TABLES=false`. Keep secrets in a secret manager. Rotating `AURORA_ENCRYPTION_KEY` makes stored provider keys, webhook secrets and backup files unreadable.

## 4. Production checklist (all unverified)

1. **Single API process.** STOP cache, circuit breaker, active-generation registry, metrics and rate limiters are in-process (Redis shared state does not exist). Run one `uvicorn` process (or sticky routing at your own risk). The learning scheduler loop runs inside it (`AURORA_SCHEDULER_ENABLED`, default on outside `env=test`); do not run two API processes against the same DB unless you accept the compare-and-set claim as the only guard.
2. **Database.** For Postgres: install PostgreSQL 15+ (pgvector optional, nothing uses it yet), `AURORA_DATABASE_URL=postgresql+psycopg://...`, `cd backend && ../.venv/bin/alembic upgrade head` (0001, 0002, 0003; these were applied to Supabase PG 17.6 on 2026-11-20; `AURORA_DATABASE_SCHEMA` pins `search_path`.) **Only `tests/core_auth` ran on Postgres** (opt-in `AURORA_TEST_PG_URL`): run the whole backend suite against it before relying on it. See `infrastructure/database/README.md`. RLS (`AURORA_RLS_ENABLED=true`) generates SQL with `GET /rls/script`; **the script was executed on a scratch Postgres schema only and RLS is not enabled in the running app**; auth lookups before a tenant is known need a `BYPASSRLS` role or `SECURITY DEFINER` function.
3. **Web.** `npm run build`, serve with `next start`. Disable proxy buffering for SSE (`X-Accel-Buffering: no` is sent; keep `proxy_buffering off`, read timeout > the 15 s heartbeat). Keep cookies same-origin via the Next rewrite. Forward `X-Request-ID`.
4. **Headers.** The API sets no CSP/HSTS/X-Frame-Options; set them at the proxy.
5. **Admin console.** `apps/admin` (port 3001, shares the API client) must be reachable only by operators (network restriction or proxy auth). It is not a privilege boundary: it uses the same API and RBAC.
6. **Backups.** `POST /backups` (SQLite online backup, Fernet-encrypted by default) or `scripts/backup_sqlite.sh`; verify with `POST /backups/{id}/verify` (restore into a scratch DB with row-count comparison); retention via `/backups/retention`. In-place restore needs a bound approval and STOP. Postgres: `scripts/backup_postgres.sh` / `restore_postgres.sh` **written, never run**. Store the backup key separately. After any restore run `GET /audit/verify`.
7. **Monitoring.** Probe `GET /api/v1/health/live`, `/health/ready`, `/health/modules` (any module `error` or `skipped` is a deployment defect). Scrape `GET /api/v1/metrics` or `/api/v1/telemetry/metrics` (needs `observability:read`; the access JWT expires in 15 minutes, so a bare Prometheus scrape gets 401 until a long-lived service credential exists; `infrastructure/monitoring/prometheus.yml`, `otel-collector-config.yaml` and `grafana-aurora.json` are **unvalidated**). OpenTelemetry: `AURORA_OTEL_ENABLED=true`, `AURORA_OTEL_EXPORTER=otlp` and an endpoint; the collector config only logs via the debug exporter.
8. **Egress.** Research sources are limited to the four default hosts (`AURORA_RESEARCH_EGRESS_ALLOWLIST`); `web_fetch` is deny-all until `AURORA_TOOL_EGRESS_ALLOWLIST` is set; there is no host-level egress firewall: add one if you enable external providers or webhooks.
9. **Sandbox.** The subprocess backend executes code as the API's OS user and **is not a security boundary** (`docs/SECURITY_AND_SAFETY.md` section 11). On a production host, either disable the roles that can run code (`sandbox:run`) or run the API in a locked-down container/VM. The container backend needs docker on the host and a local `python:3.12-slim` image and has never been exercised.
10. **Rate limiting.** In-process only (login, `/security/scan`, `/security/evaluate`); apply general limits at the proxy.
11. **Datasets.** Evaluation and training read `datasets/` (`AURORA_DATASETS_DIR`, default `<repo>/datasets`); small bundled suites live in `aurora/eval_bench/bundled` (whether a built wheel/image includes those data files was not checked). Verify `GET /eval/suites` after deployment.
12. **Registration and bootstrap.** Close registration after the first owner; remove bootstrap env vars.
13. Confirm `GET /system/modules` and `GET /overview/state` report unavailable capabilities as unavailable (no real LLM configured => the overview carries an honesty note).

## 5. Docker and Compose (unverified)

`docker-compose.yml` (profiles: default `postgres`, `redis`, `api`, `web`, `admin`; optional `ollama`, `vllm-gpu`, `monitoring`, `otel`, `minio`, `temporal`, `worker`), `backend/Dockerfile`, `apps/web/Dockerfile`, `apps/admin/Dockerfile`. **Never built or run.** Known issues found by reading the files:

- The backend image installs `pip install . "psycopg[binary]"` from `pyproject.toml` with **no extras**, so Phase 2-9 libraries (`langgraph`, `pypdf`, `reportlab`, `defusedxml`, `pyotp`, `qiskit`, `qiskit-aer`, OpenTelemetry, `scipy`, `boto3`) would be absent in the image: the corresponding modules would fail to import or report `unavailable`. The image needs `".[all]"`. (Dockerfile is outside this document's ownership; recorded as a limitation.)
- The image does not run `alembic upgrade`; with `AURORA_AUTO_CREATE_TABLES=false` the operator must run migrations.
- The build context is `./backend`, so repo-root `datasets/` is not in the image; mount it and set `AURORA_DATASETS_DIR`.
- `worker` is a placeholder: `python -m aurora.worker` does not exist (the engine runs inside the API process); never start that profile.
- `temporal` profile is compose-only; Aurora has no Temporal adapter.
- Redis is provisioned but used by no backend code.
- Services bind ports to `127.0.0.1`, use `no-new-privileges`, `cap_drop: ALL`, read-only root fs for api/web/admin, and a non-root user (uid 10001) in the backend image; `/data` is the only writable volume; none of this was exercised.
- Compose requires `POSTGRES_PASSWORD` and `AURORA_SECRET_KEY` (no defaults).
- `infrastructure/deployment/env/{dev,test,staging,prod}.env.example` are templates with empty secrets; the prod template uses a `.invalid` origin to replace.

## 6. Model providers (verified-with-stub; no real provider ever contacted)

Add providers in Models or `POST /api/v1/providers`; models are discovered (`POST /models/discover`), never hardcoded.
- OpenAI-compatible (vLLM, Ollama `/v1`, LM Studio, OpenAI): set `base_url`. Link-local/metadata ranges are rejected; localhost and private LAN are allowed on purpose.
- Anthropic Messages API adapter.
- `local_fallback` is always seeded; deterministic, not an LLM. If it is the only provider, the overview shows an honesty note.
- Routing default `local_first`; circuit breaker opens after 3 consecutive failures for 30 s.
- Hugging Face Hub: metadata and download **plans** only (`hf.download` is a locked deny; Aurora never fetches weights).
- Cloud GPU: only if `AURORA_CLOUD_GPU_ENDPOINT`, `_API_KEY`, `_PRICE_PER_HOUR_USD` are all set; Aurora's own generic job API, tested only against a local stub; not used by task kinds.

## 7. Security and governance

Controls and gaps: `docs/SECURITY_AND_SAFETY.md`, `docs/THREAT_MODEL.md`. Operations: `docs/ADMIN_GUIDE.md`, `docs/INCIDENT_RESPONSE.md`. Governance references (alignment, not certification): NIST AI RMF 1.0 https://www.nist.gov/itl/ai-risk-management-framework ; NIST AI 600-1 https://nvlpubs.nist.gov/nistpubs/ai/NIST.AI.600-1.pdf (not re-fetched in this pass).

## 8. Technology selection

| Tech | Role | Status here | Limits / cost / complexity |
|---|---|---|---|
| FastAPI | API | verified-live | sync by design (threadpool) |
| Next.js + Tailwind | web, admin | verified-live (web Phase 1) | Node runtime to host |
| SQLite | dev/test DB | verified-live | single writer |
| PostgreSQL + pgvector | prod DB | **partly verified** (see top) | ops burden: backups, HA; pgvector ANN tuning later |
| vLLM | GPU serving | **unavailable** (no GPU) | NVIDIA/AMD GPU needed |
| Ollama | local serving | **unavailable** (not installed) | low throughput; 16 GB dev box |
| Temporal | durable workflows | **unavailable** | cluster to run; no adapter |
| LangGraph | agents | verified-live (in process) | bounded; model-limited |
| Redis | shared state | **unavailable** | provisioned only |
| MinIO / S3 | object store | **verified-with-stub** | never contacted |
| Docker / compose | packaging | **unverified** | never built |

## 9. Honest limits of the current deployment

- Single node, single process, no HA, no autoscaling, no zero-downtime deploy.
- No hosted LLM provider, Redis, Docker, GPU, Temporal, S3, OTLP collector, Prometheus or hosted CI run (one local MLX model answered chat; Postgres: see above).
- Every Phase 2-9 capability is limited as in `docs/INTELLIGENCE_MODULES.md`; the subprocess sandbox is not a security boundary.
- Saving memory does not change model weights; the only training is a numpy demonstration.
- Scheduler workflows that reference unregistered task kinds report unavailable (`learning.source_scan` and `learning.report` are registered).

## Render (Blueprint) - added 2026-12-17, NOT yet verified on Render
`render.yaml` defines `aurora-api` (Docker, `backend/Dockerfile`, repo-root context), `aurora-web` (Docker, `apps/web`) and `aurora-db` (free Postgres).
Use **New > Blueprint** and select the repo; do not create the services by hand. A hand-made native service with Build Command `0` fails with
`bash: 0: command not found`. Steps: (1) type a strong `AURORA_BOOTSTRAP_ADMIN_PASSWORD` when prompted; (2) after the API is live, check that its
URL is `https://aurora-api.onrender.com` - if Render picked another hostname, set `AURORA_API_ORIGIN` on `aurora-web` to it and redeploy (the origin is
baked into the web build). Assumptions that were not tested: the API container binding port 8000 via `PORT=8000`, pgvector being creatable by the
database user during `alembic upgrade head`, and Render passing `AURORA_API_ORIGIN` as a Docker build arg. Free plan: services sleep when idle, the free
database expires after 30 days, and there is no local model (chat uses the labelled fallback until a real provider is registered).
`AURORA_DATABASE_URL` may now be `postgres://` or `postgresql://` (rewritten to the psycopg driver).
