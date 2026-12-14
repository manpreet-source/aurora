# Aurora Known Limitations (Phases 0-9)

Reconciled against the code on 2026-11-19 (54 modules, 439 routes, 117 tables, 1433 backend test functions found by search). Where this file and `backend/aurora/contracts/` disagree, the code wins. Per-module status: `docs/INTELLIGENCE_MODULES.md`. Verified numbers: `docs/FINAL_IMPLEMENTATION_REPORT.md` and `BUILD_STATUS.md` (the verifier's results; **this file asserts no Phase 2-9 pass count**). Aurora makes no AGI, ASI or consciousness claim, and "learning" never means weight updates except the numpy demonstration trainer.

Status labels: **verified-live**, **verified-with-stub**, **interface-only**, **unavailable** (definitions in `docs/INTELLIGENCE_MODULES.md` section 1), plus **Fact** (environment) and **Gap** (missing work).

**Headline: nothing is deployed. Everything ran on one Apple M5 laptop (16 GB, no CUDA), mostly on SQLite. Updated 2026-11-20/21: a Supabase PostgreSQL 17.6 database (isolated `aurora` schema, Alembic 0001-0003) and one local MLX model (Qwen2.5-7B-Instruct 4-bit) were used. No GPU, Redis, Docker, Temporal, S3, OTLP collector, live scientific API, IBM Quantum, robot, hosted CI or hosted LLM provider was ever used.**

## 1. Environment (audited 2026-11-19)

| Limitation | Effect | Status |
|---|---|---|
| Apple M5, 16 GB RAM, Metal only, no CUDA | no local GPU inference or training; only small quantised models are practical | Fact |
| No local Postgres server, Redis, Docker, Ollama, vLLM, docker CLI | dev/test on SQLite; a remote Supabase Postgres was used from 2026-11-20 (see section 3); probes report the others `unavailable`/`not_configured`; container sandbox unavailable | Fact |
| No `nvidia-smi` | GPU metrics `unavailable` | Fact |
| `sentence-transformers` not installed | neural embedding and cross-encoder providers `unavailable` | Fact |
| Project venv is Python 3.12; system 3.9 unused | always use `.venv/bin/...` | Fact |

## 2. Cross-cutting honesty limits

- **Only one real model has answered, and only in chat.** Since 2026-11-20 a local `mlx-lm` server (Qwen2.5-7B-Instruct 4-bit) answers chat through the API and the chat page (ad-hoc script, not in the suite). Evaluation, agents, knowledge-graph model extraction, discovery and innovation text in the recorded runs came from the labelled `local-fallback-v1` (deterministic, rule-based, `simulated=true`) or the scripted `stub_llm` fixture. An OpenRouter provider is registered (live test healthy) but chat through it needs a second-human approval and was not exercised. **No claim about quality, accuracy, cost, latency or safety of any real model is supportable.** Adapters for OpenAI-compatible servers and Anthropic: verified-with-stub only.
- `stub_llm` replaces `invoke.complete`, so tests using it bypass the gateway's budget/STOP/breaker path (covered by gateway tests instead).
- **No benchmark score for any real model exists.** `eval_bench` runs exist only for fallback/stub and are flagged `simulated`.
- **Maturity labels are ceilings** (`aurora/modules.py`), not measurements.
- Test counts are function counts; pass/fail is the verifier's job.

## 3. Data layer

- **SQLite is dev/test only.** PostgreSQL is the intended production store. **Partly verified (2026-11-20):** Alembic 0001-0003 ran on Supabase PostgreSQL 17.6 in an isolated `aurora` schema (118 tables) and API login worked; `tests/core_auth` (48 tests) passed on Postgres. The rest of the suite was not run there, and the Postgres backup scripts have never run. The instance is shared with another app, not dedicated.
- **SQLite serialises writes.** WAL + `busy_timeout=30000`; short sessions use `BEGIN IMMEDIATE`; a slow writer can stall others up to 30 s.
- Tables: `create_all` in dev; Alembic `0001`-`0003` tested up/down on SQLite and applied upward on Postgres (down not recorded there); the container image does not run `alembic upgrade`.
- **No pgvector code.** The pgvector 0.8.2 extension is enabled in the Supabase `extensions` schema but unused. Embeddings are JSON lists with brute-force numpy cosine; `GET /embeddings/pgvector-spec` is documentation only (interface-only). Re-embedding documents now also updates `documents_chunk` via the `embedding_sink` plugin; `memory` retrieval uses its own local hash embedding.
- Conversation, memory, task and user search is escaped `LIKE`, not full-text.
- Six real foreign keys in total; other references are soft UUIDs without integrity checks or orphan sweeps.
- **Tenant isolation is application-layer.** The RLS script (114 policies) was executed on real PostgreSQL 17.6 in a scratch schema and isolation, fail-closed and cross-tenant INSERT rejection were observed on a probe table, but **RLS is not enabled in the running app** and not every table's queries were run under FORCE RLS. Creating the non-bypass role on the live database was not approved. `AURORA_DATABASE_SYSTEM_URL` (privileged engine for pre-tenant work) exists but was not exercised against the live database; workers on it keep ORM tenant filters but are not RLS-enforced.
- Retention: memory TTL at query time and backup retention exist; audit retention, conversation purge/hard-delete and time partitioning do not.
- Object storage: local verified-live; **S3 stub-tested only**; no malware scanning; uploads can be moved onto `object_store` but that path was only exercised locally.

## 4. Model gateway and compute

- Provider adapters never run against a real server or API (verified-with-stub). Hugging Face endpoint adapter likewise.
- Model IDs are discovered or manual; if discovery fails the registry is empty or manual-only.
- **Tenant settings are stored, not applied** (chat, memory, security ignore them); routing uses `/routing/policy`.
- Analytics: `dataset=usage` also needs `budgets:read`.
- **Cost figures understate real cost**: unpriced models count $0; token counts are estimated when the provider omits usage and the `tokens_estimated` flag lives only in `gateway_usage`.
- Compute limits are partly advisory; `AURORA_CLOUD_ENABLED` is read by no code. A `CloudGpuExecutor` exists, stub-tested against Aurora's own generic job API (not a vendor API), and is unavailable unless `AURORA_CLOUD_GPU_*` is set; in-process task kinds never use it.
- No vision/speech/rerank model categories in the gateway.
- Circuit breaker, STOP cache, active-generation registry, metrics and rate limiters are **per process**: run one API process.

## 5. Tasks and workflows

- `DbWorkflowEngine` (threads + DB queue): single node, no exactly-once, no long timers; orphans become `interrupted` on startup and are resumed manually.
- **Temporal is unavailable**: `AURORA_WORKFLOW_ENGINE=temporal` raises `WorkflowEngineUnavailable` (explicit, no fallback). There is no `temporalio` import.
- The `WorkflowEngine` seam is imperfect (`resume(task_id, lease)` signature mismatch noted in Phase 1).
- **Task kinds:** `learning.source_scan` and `learning.report` ARE registered (21 task kinds in total), so those learning workflows no longer report `available=false`. The contract also names `research.report` and `evo.scan|experiment|monitor`; verified against the running API on 2026-11-23: `GET /tasks/kinds` returns exactly 21 kinds and none of these three is among them (nothing in the code submits them), so they are NOT registered; a workflow whose kind is unregistered reports `available=false`. Research reports and the evolution scan have their own synchronous routes.
- There is **no standalone worker process** (`aurora.worker` does not exist); the compose `worker` profile is a placeholder.
- `IntelligenceModule` registry: interface-only (no implementations registered); Phase 2-9 modules integrate via registry services, plugins and task kinds.

## 6. Agents, tools, collaboration

- 12 roster agents with real handlers; **all runs so far on fallback/stub**: no quality, reliability or autonomy claim. Only the 12 roster keys are invokable.
- Agent runs are bounded and cooperative-cancel; a restart interrupts running workflows (resume from DB checkpoints).
- `web_fetch` is deny-all until an operator sets `AURORA_TOOL_EGRESS_ALLOWLIST`; `file_read` is jailed to `AURORA_TOOL_FILE_ROOT`.
- Agent analytics exclude simulated runs, so with no real model they show nothing; that is correct, not a bug.
- Collaboration mode 4 (`execute_low_risk`) acts only if the policy decision is `allow`, else downgrades; modes cannot loosen policy.
- Brain-computer-interface: a registry entry in `cognitive` marked `experimental`, `hardware_claims=false`; no interface exists.

## 7. Research, knowledge, learning

- **Research sources (arXiv, Crossref, OpenAlex, PubMed): verified-with-stub (recorded fixtures). Live access unverified**; the optional live smoke (`AURORA_LIVE_TESTS=1`) is skipped by default. Failures return a `SourceStatus`, never invented data. No paper content or citation in the repo was fetched from these APIs.
- Documents: txt/markdown/PDF only (pypdf; no OCR); classification is rule-based; retrieval quality is lexical unless a real embedding provider exists.
- **No neural embeddings anywhere** (`local_hash`, labelled non-neural). Re-embedding exists but there is nothing neural to embed with.
- Knowledge graph: SQL only; **Neo4j is an interface that always reports unavailable**; model-based extraction is unavailable without a real provider; rules extraction is limited.
- Consolidation: duplicates via exact hash + cosine on non-neural vectors; contradictions via lexical rules (negation, numeric mismatch, antonym list), not semantic understanding; dry-run default.
- Learning validation: scoring is rule-based with documented weights; reliability is caller-stated for unregistered sources; leakage detection is exact + shingle Jaccard (paraphrase leakage not detected).
- Evaluation: 9 bundled suites / 176 items, rule-checkable and small; they say nothing about open-ended quality. Two `error_recovery` items rely on a written rationale. Coding items run through the subprocess sandbox.
- Reports: generated from stored records only; with no data they are empty, by design.

## 8. Training and self-improvement

- **Training is a demonstration**: one numpy softmax text classifier on a bundled demo dataset; the `gpu_transformer_finetune` trainer is unavailable; no fine-tuning, LoRA, or distillation exists. The registry does not touch gateway models.
- Self-improvement: the pipeline and releases are verified-live, but with no real-model baseline the regression gate has only ever compared simulated or synthetic scores. Only prompt/config/routing releases exist; the only effective targets are agent system prompts, the routing policy and default temperature/max tokens. No code deployment path exists, by design.
- `admin` holds both sides of separation-of-duty pairs; separation relies on service checks and on distinct humans.
- **Nothing modifies production automatically**; all releases need a bound human approval.

## 9. Frontier modules

- Experiments: only the `simulation` executor is registered; other executors report unavailable.
- Discovery (research maturity): lifecycle plumbing and review gates; **no scientific result is claimed or produced**; model-dependent stages ran on stubs.
- Simulation: nine documented models checked against closed forms; **models, not reality**; MuJoCo and Isaac are unavailable.
- Innovation (research maturity): ideas, artifacts, sandbox runs, release *records*; nothing deploys.
- **Quantum:** numpy statevector simulator limited to 16 qubits plus a Qiskit Aer local simulator; no hardware; **IBM Quantum adapter never contacts IBM** (reports `not_configured`/`unverified`); no advantage claim.
- **Cognitive (research maturity):** calibration (ECE/Brier) and self-assessment need graded records and a minimum sample size; with none, outputs are empty/`null`. Trace *summaries* only. Nothing implies consciousness.
- **Robotics:** a simulated arm only; `ros2` and `serial` adapters are unavailable (503); there is no hardware interlock, safety certification or real-robot test.

## 10. Sandbox

- **The subprocess backend is not a security boundary**: same OS user as the API, no filesystem or process isolation, no fork-bomb protection, no macOS memory limit, static analysis advisory, test reports forgeable (never counted as a pass when missing/invalid). Network denial depends on a live OS probe.
- `isolation=strict` is always refused with the subprocess backend.
- **Container backend: unavailable** (no docker); tested only with a fake docker script; real isolation has never been exercised.
- Python only.

## 11. Security and governance

- Implemented (verified-live on SQLite): Argon2id, JWT cookies with rotating refresh, CSRF, RBAC (101 permissions), tenant-scoped sessions, 73 seeded policies with locked rules, bound single-use approvals, STOP, hash-chained audit, TOTP MFA with recovery codes, password-reset tokens, Fernet secrets.
- **Not implemented:** SSO, email delivery (reset tokens are in-app only), MFA enforcement, distributed rate limiting (limiters on login, `/security/scan`, `/security/evaluate` and research sources only), malware scanning, KMS/key rotation tooling, JWT key-ID rollover, DB-at-rest encryption, external audit anchoring, penetration test, external audit.
- The API sets no CSP/HSTS/X-Frame-Options (set at the proxy). No dependency scanning in CI.
- The audit chain is tamper-evident, not tamper-proof; ORM listeners do not stop raw SQL.
- Injection scanning is heuristic and bypassable; the model has no authority, so injection can affect text, not permissions.
- Egress allowlists are application controls; there is no host-level egress firewall; DNS rebinding between check and connect is not fully mitigated for provider URLs.
- Whether every one of the 218 mutating routes writes an audit event was not independently re-audited for this document; per-module tests cover the key mutations.
- Governance alignment: NIST AI RMF 1.0 and AI 600-1 (https://www.nist.gov/itl/ai-risk-management-framework , https://nvlpubs.nist.gov/nistpubs/ai/NIST.AI.600-1.pdf) as a reference structure only; **no conformance or certification is claimed**; URLs were not re-fetched.

## 12. Observability and operations

- Verified-live: structured logs, `/health/*`, in-process `/metrics`. Opt-in OpenTelemetry spans verified with the SDK in-memory exporter only; **no collector, Prometheus or Grafana was ever run**; `infrastructure/monitoring/*` is unvalidated. A Prometheus scrape with the 15-minute access token returns 401 until a service credential exists.
- Backups: SQLite backup/verify/restore-to-scratch verified-live; in-place restore needs STOP + approval; **Postgres scripts never run (the Postgres database itself has been used since 2026-11-20); no restore drill or DR exercise.**
- **Docker is unverified.** `docker-compose.yml` and the three Dockerfiles were never built. Known issues by reading: the backend image installs core dependencies only (no extras: LangGraph, pypdf, reportlab, PyOTP, Qiskit, OpenTelemetry, SciPy, boto3), does not run migrations, and its build context excludes repo-root `datasets/`; Redis is provisioned but unused; the `worker` and `temporal` profiles are placeholders.
- No load/soak test beyond 6 small in-process performance tests (no numbers claimed). No hosted CI: `.github/workflows/ci.yml` was never executed.
- `make lint`: `bandit -c pyproject.toml` exited 1 on two Low findings (`compute/hardware.py`) at the Phase 1 report; medium+ was clean. `mypy aurora` now reports 0 errors (was 113; 2026-11-20/21) but is not part of the `make lint` gate. Known open test gaps: 2 strict-xfail (SQLite write lock held across a model call; qiskit-aer segfault on macOS arm64); 13 of 15 were fixed and SEC-05/SEC-06 are fixed. The in-memory SQLite `no such savepoint` flake class can still occur in full runs.

## 13. Frontend

- 19 app routes plus login/register, and an admin console (`apps/admin`: tenant, users, roles, settings, audit, backups). The ten former status pages (agents, research, learning, self-improvement, experiments, simulator, innovation, quantum, cognitive, robotics) have feature code and are meant to render real data or honest empty/unavailable states; **their browser behaviour and accessibility were not verified by this document** (Phase 1 recorded e2e 39 and axe 41 on 18 routes).
- Streaming uses SSE; chat streams are not resumable (task streams replay via `Last-Event-ID`).
- vitest covers logic only (no React component tests); manual screen-reader and WebKit/Firefox testing not done.
- The Next proxy cannot redirect protected pages server-side (access cookie only); auth state comes from `GET /auth/me`.

## 14. Technology maturity summary

| Technology | Role | Aurora status |
|---|---|---|
| FastAPI, SQLAlchemy 2, SQLite, Alembic | API, ORM, dev DB, migrations | verified-live (Alembic on SQLite only) |
| Next.js 16, React 19, Tailwind 4 | web, admin | verified-live (web, Phase 1); admin/new pages not verified here |
| SSE | streaming | verified-live |
| LangGraph | bounded agent graph | verified-live (control flow) |
| numpy, SciPy, Qiskit/Aer, pypdf, reportlab, PyOTP | local computation, I/O, MFA | verified-live |
| OpenAI-compatible and Anthropic adapters | real inference | verified-with-stub |
| S3 (SigV4), HF Hub, arXiv/Crossref/OpenAlex/PubMed, webhooks | external services | verified-with-stub |
| OpenTelemetry | tracing | opt-in; in-memory exporter only |
| Docker, compose, Prometheus, Grafana, OTel collector | packaging, monitoring | unverified |
| PostgreSQL, pgvector, RLS | production DB, vectors, isolation | PostgreSQL partly verified (Supabase 17.6, `core_auth` only); RLS executed on a scratch schema, not enabled in the app; pgvector enabled, unused |
| Redis, Temporal, vLLM, Ollama, MLflow, Neo4j, GPU, IBM Quantum, ROS 2 | | unavailable or not integrated |

```mermaid
flowchart LR
  UI[Next.js web + admin] -->|SSE/REST| API[FastAPI single process]
  API --> DB[(SQLite verified / Postgres partly verified)]
  API --> GW[Model gateway]
  GW --> P[Configured provider: none]
  GW --> FB[Deterministic fallback: simulated]
  API --> WF[DbWorkflowEngine + scheduler]
  WF -. unavailable .-> T[Temporal]
  API --> SB[Subprocess sandbox: not a boundary]
  SB -. unavailable .-> DK[Container sandbox]
```

## 15. Documentation caveats

- External URLs across `docs/` were not re-fetched in this pass; no web research was performed. Verify before citing. Prices in `COST_AND_INFRASTRUCTURE_PLAN.md` are unverified planning figures.
- Column lists in `DATABASE_ERD.md` are abridged generated views; the models are authoritative.
- `docs/CONTRACT.md` and `docs/GAP_ANALYSIS.md` are owned by other roles and may lag the code (for example GAP_ANALYSIS still describes several Phase 2-9 modules as not started); the code and `docs/INTELLIGENCE_MODULES.md` are current as of this reconciliation.

## Dependency advisory accepted for now: orjson 3.13.0 (2026-12-14, approved by the user)
`pip-audit` reports PYSEC-2026-4403..4406 (heap buffer overflow / use-after-free / hash-collision bugs in `orjson.dumps/loads`) and the latest
release (3.13.0) has no fixed version. Aurora code never imports orjson; it is installed only as a dependency of `langgraph-sdk` (an HTTP client
Aurora does not use) and `langsmith` (tracing, inactive unless configured). CI ignores exactly these four ids; every other advisory still fails the
build. Remove the ignore as soon as orjson publishes a fix and bump the lock file.
