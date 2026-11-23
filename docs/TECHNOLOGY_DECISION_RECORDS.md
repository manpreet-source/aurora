# Aurora Technology Decision Records

> **Status update 2026-11-19 (Phases 2-9).** Updates to the decisions: TDR-10 LangGraph is now **implemented** (v1.2.23, bounded supervisor graph inside the task-engine kind `agent.workflow`; verified-live for control flow, with a stub model). TDR-13 OpenTelemetry is now **implemented as opt-in** (no-op unless enabled; in-memory exporter tested; no collector ever run). TDR-15 Neo4j remains an interface that reports unavailable (the graph is SQL). TDR-14 MLflow is not integrated. TDR-06 (Ollama/vLLM), TDR-03 (Postgres/pgvector), TDR-09 (Temporal) and TDR-16 (Docker/Redis) are still not executed here; Temporal is `unavailable` (explicit error) and Redis is used by no backend code. Added decisions not numbered here: sandbox (subprocess backend, not a security boundary; container backend unavailable), object storage (local; S3 stub-tested), Qiskit Aer as a local simulator, numpy/SciPy for checkable simulation, PyOTP for MFA, ReportLab/pypdf for documents. Current, code-reconciled sources: `docs/INTELLIGENCE_MODULES.md` (per-module status with the labels implemented-verified-live / implemented-verified-with-stub / interface-only / unavailable), `docs/SYSTEM_ARCHITECTURE.md`, `docs/KNOWN_LIMITATIONS.md`, `docs/RESEARCH_ROADMAP.md`. Statements below that describe agents, research, learning, simulation, quantum, cognitive or robotics as "planned" or "status page only" are **historical**: those modules now exist in code (54 modules, 439 routes) with the honesty limits stated in the documents above. Nothing is deployed; no real LLM, Postgres, Docker, GPU or live external API has been used.

Status labels: **[Implemented P1]** in Phase 1 per `CONTRACT.md`; **[Planned]** chosen, not built; **[Experimental]** evaluate before committing.
`CONTRACT.md` and `backend/aurora/contracts/` win on any conflict. Links were not re-verified against live pages in this pass; check them before citing. Cost figures are qualitative.

## Summary

| # | Decision | Status | Phase |
|---|---|---|---|
| TDR-01 | FastAPI + SQLAlchemy 2 (sync) backend | Implemented P1 | 1 |
| TDR-02 | Next.js 16 + TypeScript + Tailwind 4 frontend | Implemented P1 | 1 |
| TDR-03 | SQLite (dev/test) now; PostgreSQL + pgvector production | SQLite Implemented P1; Postgres Planned | 1 / 2 |
| TDR-04 | SSE for streaming | Implemented P1 | 1 |
| TDR-05 | Provider-adapter model gateway (OpenAI-compatible, Anthropic, local fallback) | Implemented P1 | 1 |
| TDR-06 | Self-hosted inference: Ollama (dev) / vLLM (prod GPU) | Planned (neither installed locally) | 2 |
| TDR-07 | Auth: Argon2id, JWT HS256 in httpOnly cookie, CSRF, RBAC | Implemented P1 | 1 |
| TDR-08 | Secrets: Fernet at rest | Implemented P1 | 1 |
| TDR-09 | DB-backed task runner behind `WorkflowEngine`; Temporal later | Runner Implemented P1; Temporal Planned | 1 / 3 |
| TDR-10 | LangGraph for bounded agent reasoning | Implemented (agent_graph; verified-live control flow, stub model) | 2 |
| TDR-11 | Memory: hybrid BM25-style + hashed n-gram vectors; neural embeddings later | Implemented P1 (non-neural); neural Planned | 1 / 2 |
| TDR-12 | Tamper-evident audit hash chain | Implemented P1 | 1 |
| TDR-13 | Observability: structured logs, request ids, metrics; OpenTelemetry | Basic Implemented P1; OTel implemented opt-in (no collector run) | 1 / 9 |
| TDR-14 | MLflow experiment tracking | Planned | 4 |
| TDR-15 | Neo4j knowledge graph | Planned / Experimental | 4+ |
| TDR-16 | Docker / Compose dev env, Redis | Planned (Docker absent locally) | 2 |
| TDR-17 | Governance: NIST AI RMF + Generative AI Profile | Adopted as framework (documentation) | 1 |

## Architecture overview

```mermaid
flowchart LR
  UI[Next.js web :3000] -- /api/v1 rewrite, httpOnly cookie --> API[FastAPI :8000]
  API --> SEC[security: policy, STOP, injection scan]
  API --> GW[gateway_routing]
  GW --> AD1[openai_compatible: vLLM / Ollama / LM Studio / OpenAI]
  GW --> AD2[anthropic adapter]
  GW --> AD3[local_fallback: deterministic, simulated]
  API --> MEM[memory: hybrid retrieval]
  API --> WF[WorkflowEngine interface]
  WF --> DBW[DbWorkflowEngine P1]
  WF -.planned.-> TMP[Temporal]
  API --> DB[(SQLite dev / PostgreSQL+pgvector prod)]
  API --> AUD[audit hash chain]
```

Workflow ownership rule: exactly one engine owns a workflow lifecycle. Temporal replaces `DbWorkflowEngine` per task kind; they never co-control one task.

## TDR-01 FastAPI + SQLAlchemy 2 (sync) [Implemented P1]
- **What/why**: Typed Python API with generated OpenAPI; Python is the ML ecosystem language. Sync handlers and sessions (threadpool) keep SQLite and the thread-based runner simple and correct (CONTRACT 3.1).
- **Alternatives**: Django (heavier, ORM and admin not needed); Flask (no typing/OpenAPI built in); NestJS/Go (split the language from the ML stack); async SQLAlchemy (more failure modes, no Phase 1 benefit).
- **Limits**: Threadpool caps concurrency; many concurrent SSE streams each hold a thread. Revisit (async or separate streaming workers) under load testing.
- **Infra/cost**: Free OSS; single process. **Security**: Pydantic validation at the edge; unified error envelope. **Complexity**: low. **Maturity**: production-ready.
- Docs: https://fastapi.tiangolo.com/ · https://docs.sqlalchemy.org/en/20/ · https://alembic.sqlalchemy.org/

## TDR-02 Next.js + TypeScript + Tailwind [Implemented P1]
- **What/why**: App Router UI with SSR where useful; `next.config.ts` rewrites proxy `/api/v1/*` so the httpOnly cookie is same-origin (no token in JS). Tailwind for consistent tokens.
- **Alternatives**: Vite SPA (no server proxy/SSR); SvelteKit/Remix (smaller ecosystem for team); Streamlit/Gradio (not a product UI, weak RBAC).
- **Limits**: Node runtime required in deployment; fast-moving major versions need pinned lockfile. **Security**: CSP/headers config needed for prod. **Complexity**: medium. **Maturity**: production-ready.
- Docs: https://nextjs.org/docs · https://tailwindcss.com/docs · https://www.typescriptlang.org/docs/

## TDR-03 Database: SQLite (dev/test) -> PostgreSQL + pgvector (prod)
- **What/why**: PostgreSQL is the production source of truth (transactions, JSONB, row-level options, pgvector for vector search in the same store, so no separate vector DB to sync). SQLite is the default because Postgres is not installed locally (CONTRACT section 1). [SQLite Implemented P1; Postgres/pgvector Planned; CONTRACT section 13 excludes Postgres deployment from P1.]
- **Alternatives**: dedicated vector DBs (Qdrant, Milvus, Weaviate) - extra system and consistency burden at our scale; MySQL (weaker vector/JSON story); SQLite only (no concurrent writers).
- **Limits**: SQLite single-writer; behaviour differences (JSON, locking, timestamps) can hide bugs - CI must run the suite on Postgres before production claims. pgvector HNSW/IVFFlat are approximate; recall must be measured. Schema in P1 uses `create_all`; only baseline Alembic revision `0001` exists, so further revisions are required before any production deploy.
- **Security**: tenant isolation is app-level (session filter on `TenantMixin`); Postgres RLS is a defence-in-depth option [Planned]. **Cost**: managed Postgres or self-host. **Complexity**: medium. **Maturity**: Postgres production-ready; pgvector production-ready for moderate scale.
- Docs: https://www.postgresql.org/docs/ · https://github.com/pgvector/pgvector · https://www.sqlite.org/docs.html

## TDR-04 Server-Sent Events [Implemented P1]
- **What/why**: One-directional token/event streaming over plain HTTP, works with cookie auth, proxies, and `Last-Event-ID` resume (task events). Client uses `fetch` + `ReadableStream` so POST bodies and abort work (CONTRACT 7).
- **Alternatives**: WebSockets (bidirectional not needed; more infra); long polling (inefficient); gRPC streaming (browser friction).
- **Limits**: HTTP/1.1 per-origin connection limits; proxy buffering must be disabled; no client->server channel (stop is a separate endpoint). **Maturity**: production-ready. Spec: https://html.spec.whatwg.org/multipage/server-sent-events.html

## TDR-05 Model gateway with replaceable provider adapters [Implemented P1]
- **What/why**: `ProviderAdapter` interface; adapters: `openai_compatible` (OpenAI wire format, so vLLM, Ollama `/v1`, LM Studio, and optional cloud), `anthropic` (Messages API), and `local_fallback`. Independence: no vendor is required; hybrid local+cloud, CPU-only operation works. Model IDs are **discovered** from providers (`/models`), never hardcoded.
- **local_fallback**: deterministic, rule-based, always `simulated=true` and labelled; it is **not an LLM** and exists so the platform runs with nothing installed.
- **Alternatives**: LiteLLM proxy (good breadth; adds a dependency and its own security surface - possible later adapter); LangChain model wrappers (couples app to a framework); single-vendor SDK (lock-in).
- **Limits**: OpenAI-compatible is a de facto standard; tool-call/logprob/streaming details differ per server, so adapters declare capabilities and unsupported ones return `unavailable`. **Security**: SSRF guard on `base_url` (link-local/metadata ranges rejected), keys encrypted, external calls pass the security gate (`network.external.model_inference`, approval by default); the `AURORA_CLOUD_ENABLED` env var is not read by code. **Cost**: external providers metered via `budgets`. **Maturity**: pattern is production-ready; our adapters are Phase 1 and tested only against what is reachable.
- Docs: https://platform.openai.com/docs/api-reference/chat · https://docs.anthropic.com/en/api/messages

## TDR-06 Self-hosted inference: Ollama and vLLM [Planned]
- **Ollama**: easy local/CPU/Apple-Metal runs of GGUF open-weight models; good for dev. **vLLM**: high-throughput GPU serving (PagedAttention, continuous batching), OpenAI-compatible server; production on NVIDIA/AMD GPU. Neither is installed on the audited machine (Apple M5, 16 GB, no CUDA), so real inference locally needs Ollama installed or an external endpoint; until then chat reports the fallback honestly.
- **Alternatives**: llama.cpp server (lighter, OpenAI-compatible), TGI, SGLang, MLX-LM (Apple silicon).
- **Limits**: 16 GB RAM bounds local models to small quantized sizes; vLLM does not target macOS GPUs; model licences vary per model and must be reviewed. **Cost**: GPU hours dominate. **Maturity**: both production-ready in their domains.
- Docs: https://docs.vllm.ai/ · https://github.com/ollama/ollama/blob/main/docs/api.md · https://github.com/ggml-org/llama.cpp

## TDR-07 Authentication and RBAC [Implemented P1]
- **What**: Argon2id password hashing (`argon2-cffi`), short-lived HS256 JWT access token plus rotating refresh families in httpOnly `SameSite=Lax` cookies, CSRF double-submit for cookie-authenticated mutations, login throttling, tenant id taken from the token only, permission catalogue + default roles (`owner` = `*`) enforced server-side (CONTRACT 5).
- **Why**: Browser-safe session handling without JS-readable tokens; the model is never an authority on permissions.
- **Alternatives**: external IdP/OIDC (Keycloak, Auth0) - SSO is out of P1 scope, planned; bcrypt (Argon2id preferred by OWASP); opaque server sessions only (simpler revocation, needs store hit per request).
- **Limits**: HS256 shared secret (asymmetric keys for multi-service later); no MFA/SSO in P1; in-process rate limits only (login, /security/scan, /security/evaluate). Prod refuses dev secret/insecure cookies.
- **Maturity**: standard patterns, production-ready after review. Refs: https://cheatsheetseries.owasp.org/cheatsheets/Password_Storage_Cheat_Sheet.html · https://datatracker.ietf.org/doc/html/rfc7519 · https://cheatsheetseries.owasp.org/cheatsheets/Cross-Site_Request_Forgery_Prevention_Cheat_Sheet.html

## TDR-08 Secret storage [Implemented P1]
Provider keys encrypted with Fernet (`cryptography`; AES-128-CBC + HMAC-SHA256), key from `AURORA_ENCRYPTION_KEY`; never returned or logged. **Limits**: key lives in the app environment; no rotation tooling or KMS in P1. **Planned**: KMS/Vault, key rotation. Docs: https://cryptography.io/en/latest/fernet/

## TDR-09 Task execution: DB-backed runner now, Temporal later
```mermaid
stateDiagram-v2
  [*] --> queued
  queued --> running: atomic claim
  running --> succeeded
  running --> failed
  running --> cancelled: cooperative cancel
  running --> interrupted: recover() on restart
```
(Exact transitions: `contracts/tasks.TRANSITIONS`.)
- **P1 [Implemented]**: `DbWorkflowEngine` implements `WorkflowEngine` - thread pool, atomic claim, heartbeat, checkpoints between steps, cancellation token, startup recovery marks orphans `interrupted` (not silently resumed). Built-in kinds: `system.noop`, `llm.complete`.
- **Temporal [Planned]**: durable execution, retries, timers, signals, versioning for long-running research workflows. Needs a Temporal cluster (or Temporal Cloud) plus workers; real operational cost. Adopt when tasks exceed minutes, need human-in-the-loop waits, or multi-step reliability. Swap behind `WorkflowEngine` per task kind; never both engines on one workflow.
- **Temporal adapter contract** (what a `TemporalWorkflowEngine` must implement; selected with `AURORA_WORKFLOW_ENGINE=temporal` through `aurora/tasks/factory.py`, which currently raises "not implemented" and never falls back to the DB engine):
  1. The full `contracts.tasks.WorkflowEngine` Protocol: `start`, `stop(timeout)`, `submit(task_id)`, `cancel(task_id)`, `resume(task_id, lease=None)`, `recover() -> int`, `has_capacity() -> bool`. All sync, idempotent, no raise for unknown ids.
  2. Status changes only through `tasks.service.transition` (validated by `contracts.tasks.TRANSITIONS`, compare-and-set, status event). Workflow/activity code never writes `status` directly; the DB row stays the system of record for the API.
  3. `submit`: start a workflow whose id is the task id (duplicate start = no-op, so a task runs once). `resume`: signal/restart from `checkpoint`; a `running` row passed with a `lease` is adopted and the lease released when the run ends, otherwise released immediately.
  4. `cancel`: Temporal cancellation mapped to the cooperative `CancellationToken` reason `user`; reasons map as in `engine.STOP_REASONS` (`user`->cancelled, `system_stop`->paused, `shutdown`->interrupted, `deadline`->failed).
  5. Start gates re-run inside the workflow activity: `gates.assert_not_stopped`, `require_allowed`, `check_budget`, compute lease; STOP pauses running work keeping the checkpoint and holds queued work; `ApprovalRequired` -> `waiting_approval`.
  6. Handlers run with an `ExecutionContext` (auth rebuilt via `service.live_auth`, deadline, token, budget) and checkpoint through `TaskEmitter` between steps, so retries resume rather than restart.
  7. `recover()`: reconcile `running` rows with no live workflow to `interrupted` (not silently resumed); returns the count and returns 0 on a second call.
  8. One engine owns a task lifecycle; migrate per task kind, never both.
  9. Acceptance: add a harness for it to `backend/tests/tasks/test_engine_contract.py` (parametrised over `DbWorkflowEngine` and an in-memory reference engine today); it must pass unchanged.
- **Alternatives**: Celery/RQ (queues, not durable workflows), Airflow/Prefect/Dagster (data-pipeline oriented), Argo (Kubernetes only).
- **Limits of P1 runner**: single node, no exactly-once guarantees, no long timers. Docs: https://docs.temporal.io/ · https://python.temporal.io/

## TDR-10 LangGraph for bounded agent reasoning [Implemented in Phase 2; stub model only]
- **What/why**: Graph-structured, stateful agent loops with explicit step/tool budgets; runs *inside* a Temporal activity or a runner step, so Temporal owns lifecycle and LangGraph owns only reasoning control flow. Out of P1 scope (CONTRACT 13); the UI shows an honest status page.
- **Alternatives**: hand-written loop (fine for single agent), AutoGen, CrewAI (less control over bounded state), OpenAI Agents SDK (vendor-coupled).
- **Limits/security**: framework churn; agents need policy gate on every tool call, unknown tools denied by default, tool output treated as untrusted data. **Maturity**: LangGraph is widely used but APIs evolve; Aurora-level multi-agent behaviour is **Experimental**. Docs: https://langchain-ai.github.io/langgraph/

## TDR-11 Memory retrieval [Implemented P1, non-neural]
- **What**: keyword (BM25-style) + cosine over deterministic hashed char-n-gram vectors (`local-hash-v1`, numpy), min-max fused 0.5/0.5. Labelled non-neural. Poisoning guard: scan on write, quarantine on hit, unverified model/tool-sourced content never high-trust; retrieved text delimited as untrusted data.
- **Why**: works offline on CPU with zero dependencies and is testable; honest baseline.
- **Planned**: neural embeddings (open-weight, e.g. via Ollama/vLLM/sentence-transformers) stored in pgvector; re-embedding migration keyed by `EMBEDDING_MODEL`. Evaluate retrieval quality on a labelled set before replacing the baseline.
- **Limits**: hashed n-grams capture lexical, not semantic, similarity; brute-force cosine does not scale beyond modest corpora. **Learning != training**: saving memory never changes model weights. Refs: https://github.com/pgvector/pgvector · https://nlp.stanford.edu/IR-book/ (Manning et al., BM25 chapter)

## TDR-12 Audit hash chain [Implemented P1]
Per-tenant append-only chain (`prev_hash`, `hash`), update/delete blocked by ORM listeners, `/audit/verify`. **Limits**: tamper-*evident*, not tamper-proof - a DB admin can rewrite the whole chain; anchor head hashes externally [Planned]. No secrets or full message bodies recorded (hash/size).

## TDR-13 Observability [Basic Implemented P1; OpenTelemetry opt-in, collector never run]
Structured logs with request ids, error envelope carrying `request_id`, in-app metrics from real counters only (unavailable values are `null`). **Planned**: OpenTelemetry traces/metrics export to a collector (Prometheus/Grafana/Tempo). Alternatives: vendor APM (cost, lock-in). Docs: https://opentelemetry.io/docs/ · https://prometheus.io/docs/

## TDR-14 MLflow [Planned]
Experiment/model tracking and registry for evaluation and (later) real fine-tuning runs. Not needed until experiments exist; adding it earlier would be decoration. Alternatives: Weights & Biases (hosted), DVC. Needs a tracking server + artifact store. Docs: https://mlflow.org/docs/latest/

## TDR-15 Neo4j knowledge graph [Planned / Experimental]
Only if relationship queries over memory prove necessary and pgvector + relational joins are insufficient. Costs: second datastore, sync with Postgres, GPL/commercial licensing considerations for Neo4j editions (verify). Alternatives: Postgres recursive CTEs / Apache AGE, Memgraph. Docs: https://neo4j.com/docs/

## TDR-16 Docker/Compose and Redis [Planned]
Compose dev environment (api, web, postgres+pgvector, optional ollama) for parity with production. Docker and Redis are **not installed** on the audited machine; the compose files must be validated where Docker exists before being called working. Redis only if a measured need (rate limiting, cross-process STOP cache, pub/sub for SSE fan-out) appears; STOP is DB-persisted in P1. Docs: https://docs.docker.com/compose/ · https://redis.io/docs/

## TDR-17 Governance: NIST AI RMF and Generative AI Profile [Adopted as framework]
Aurora uses NIST's four functions as the structure for `SECURITY_AND_SAFETY.md` and release gates:
- **Govern**: documented roles (RBAC), policy engine, audit, honesty rule.
- **Map**: capability maturity labels, intended-use and out-of-scope list (CONTRACT 13), data/tenant boundaries.
- **Measure**: tests, injection-scanner versioning, retrieval and model evaluations, real metrics only.
- **Manage**: STOP switch, approvals for high-risk actions, budgets, incident handling, quarantine.

Generative-AI risks mapped to controls: confabulation (provenance labels, simulated flag, honest status), prompt injection / data poisoning (scan, delimit, quarantine, untrusted-as-data), information security (Fernet, SSRF guard, tenancy), human-AI configuration (approvals, STOP), value chain / third-party (adapter isolation, `network.external.*` policy gate, licence review of open-weight models).
This is alignment, not certification or compliance. Refs: https://www.nist.gov/itl/ai-risk-management-framework · AI RMF 1.0 https://nvlpubs.nist.gov/nistpubs/ai/NIST.AI.100-1.pdf · Generative AI Profile https://nvlpubs.nist.gov/nistpubs/ai/NIST.AI.600-1.pdf · OWASP LLM Top 10 https://genai.owasp.org/llm-top-10/

## Revisit triggers
Move to async/streaming workers (load tests show thread starvation); adopt Temporal (tasks > minutes or need durable waits); adopt neural embeddings (retrieval eval shows lexical baseline failing); add Redis (measured shared-state need); asymmetric JWT/SSO (multi-service or enterprise).
