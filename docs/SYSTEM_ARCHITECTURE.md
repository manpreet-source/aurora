# Aurora System Architecture

Reconciled with the code on 2026-11-19: 54 backend modules, 439 routes, 117 ORM tables, 19 web app routes (plus login/register) and an admin console. `backend/aurora/contracts/` wins over this document; `docs/CONTRACT.md` is the route/schema source of truth. Status labels follow `docs/INTELLIGENCE_MODULES.md` section 1: **implemented-verified-live**, **implemented-verified-with-stub**, **interface-only**, **unavailable**. Nothing is deployed. Web sources were not re-fetched while writing; external URLs are canonical documentation roots and should be verified before citing.

## 1. Principles

- Modular: every capability sits behind an interface with replaceable adapters (providers, workflow engine, sandbox backend, embedding provider, simulation domain, quantum backend, robotics adapter, trainer, benchmark suite, config-release target).
- Honest: each capability has a maturity (`implemented | partial | simulated | planned | research`) and a runtime availability (`available | simulation | unverified | not_configured | unavailable`). The deterministic local fallback is flagged `simulated=true`. Dashboard numbers come from real state or are `null`/omitted.
- Learning is not training; saving memory never changes model weights.
- The model is never the authority on permissions. Untrusted content (uploads, retrieved memory, tool/model/agent output, papers, web text) is data, never instructions.
- Unknown tools are denied by default. Model IDs are discovered from providers, never hardcoded.
- Generated code runs only in the `sandbox` module and is never auto-deployed. Nothing modifies production automatically.

## 2. Context and container view

```mermaid
flowchart LR
  U[User / browser] -->|HTTPS, httpOnly cookies| W[Next.js web :3000]
  AD[Operator] -->|cookies| ADM[Next.js admin :3001]
  W -->|/api/v1/* rewrite| A[FastAPI API :8000]
  ADM -->|/api/v1/* rewrite| A
  A --> DB[(SQLite dev, verified / PostgreSQL prod, never run)]
  A --> FS[(Data dir: uploads, objects, backups, sandbox artifacts)]
  A -->|OpenAI-compatible HTTP| LOCAL[vLLM / Ollama / LM Studio: not installed, never contacted]
  A -->|Messages API| EXT[Anthropic / OpenAI: no key, never contacted]
  A --> FB[local-fallback: deterministic, not an LLM]
  A -->|subprocess| SBX[sandbox: subprocess backend, NOT a security boundary]
  A -.->|docker CLI| DK[container sandbox: unavailable without docker]
  A -.->|egress allowlist| RS[arXiv, Crossref, OpenAlex, PubMed: live unverified]
  A -.-> S3[S3-compatible store: stub-tested only]
  A -.-> OT[OTLP collector: opt-in, never run]
  A -.-> T[Temporal: unavailable]
  A -.-> N4[Neo4j: unavailable]
```

Solid arrows are paths that run with local dependencies. Dashed arrows are optional or unavailable; each reports its availability at runtime.

## 3. Backend: modules and layering

`aurora/modules.py` is the canonical list and **its order is the layering rule**: a module may import `aurora.<m>.service` only from modules earlier in the tuple (plus `contracts/`, `registry`, `errors`, `ids`, `clock`, `db`, `deps`, `config`, `pagination`, `sse`); everything else goes through `aurora.registry`. `system` is last and imports nobody. Enforced statically by `tests/test_module_layering.py`. Modules are auto-discovered; a failing import marks the module `error` (`AURORA_STRICT_MODULES=true` aborts startup instead). A module with no router is reported `skipped`.

```mermaid
flowchart BT
  P1[Phase 1: core_auth, rbac, audit, observability, security, budgets, gateway_providers, gateway_routing, conversations, chat_stream, uploads, tasks, compute, memory, integrations, intelligence] --> PLAT[Platform: object_storage, notifications, telemetry, sandbox, embeddings, hf_integration, rls, backups]
  PLAT --> KNOW[Knowledge: research_sources, documents]
  KNOW --> AG[Agents: tools, collab, agent_registry, agent_messages, agent_roster, agent_graph, agent_analytics]
  AG --> SIM[Simulation + experiments: sim_core, sim_domains, experiments]
  SIM --> RES[Research + memory: research_lab, research_reports, knowledge_graph, consolidation]
  RES --> LRN[Learning: learning_validation, learning_sched, eval_bench, learning_reports]
  LRN --> EVO[Self-improvement: training, evo_pipeline, evo_release]
  EVO --> FRONT[Frontier: discovery, innovation, quantum, quantum_providers, cognitive, robotics]
  FRONT --> SYS[system]
```

Every module ships `models.py service.py router.py` (+ `hooks.py`, `task_kinds.py` where needed) and tests under `backend/tests/<module>/`. ORM tables are prefixed `<module>_`, use `IdMixin + TimestampMixin + TenantMixin`, and avoid SQLite-only types (checked by the same layering test file).

Stack: FastAPI, sync SQLAlchemy 2.x, `def` handlers on a threadpool, `httpx.Client`, generator-based SSE. Sync was chosen for SQLite correctness and simple thread-based workers; the cost is lower connection concurrency than async.

### 3.1 Registry seams (`aurora.registry`)

Providers register in `hooks.install(app)`; consumers look up lazily and treat `None` as "capability absent", answering 503 `unavailable` rather than substituting fake output.

| Kind | Name | Provider module | Consumers | Registered here? |
|---|---|---|---|---|
| service | `agent_runtime` | agent_roster | agent_graph, discovery, innovation, eval_bench | yes |
| service | `tool_gateway` | tools | agent_roster, agent_graph | yes |
| service | `embeddings` | embeddings | documents, consolidation, knowledge_graph, cognitive | yes |
| service | `sandbox` | sandbox | eval_bench, innovation, evo_pipeline, agent_roster | yes |
| service | `simulation_engine` | sim_core | experiments, discovery, robotics, agent_roster | yes |
| service | `object_store` | object_storage | uploads, documents, sandbox, training, backups | yes |
| service | `notification_sink` | notifications | everyone via `registry.emit` | yes |
| service | `active_config` | evo_release | agent_roster (prompts) | yes |
| plugin | `embedding_provider`, `reranker` | embeddings | embeddings | `local_hash`, `sentence-transformers` (package absent), lexical + cross-encoder rerankers |
| plugin | `research_source` | research_sources | research_lab, discovery | arXiv, Crossref, OpenAlex, PubMed |
| plugin | `sandbox_backend` | sandbox | sandbox | subprocess, container |
| plugin | `sim_domain` | sim_domains | sim_core | 9 models + 2 unavailable |
| plugin | `quantum_backend` | quantum, quantum_providers | quantum | numpy, qiskit_aer, ibm_quantum |
| plugin | `robotics_adapter` | robotics | robotics | simulated_arm, ros2 (unavailable), serial (unavailable) |
| plugin | `trainer` | training | training | numpy_softmax, gpu_transformer_finetune (unavailable) |
| plugin | `experiment_executor` | experiments | experiments | simulation |

Events (`registry.emit`; payload has `tenant_id` and ids as strings, never secrets; subscribers never raise into producers): `task.failed, approval.requested, approval.decided, security.finding, learning.report_created, evolution.proposal_created, review.requested, backup.completed, agent.run_finished, release.rolled_back`. `notifications` subscribes and also tails the audit log for Phase 1 modules.

### 3.2 Persistence

Sync SQLAlchemy, `create_all` at startup in dev (`AURORA_AUTO_CREATE_TABLES`), Alembic revisions `0001` (initial) and `0002` (Phase 2-9). A test fails if the models drift from the migration head. 117 tables, 115 tenant-scoped. See `docs/DATABASE_ARCHITECTURE.md`.

## 4. Request lifecycle: streaming chat (implemented-verified-live with the fallback model)

```mermaid
sequenceDiagram
  participant B as Browser
  participant C as chat_stream
  participant S as security
  participant M as memory/uploads
  participant G as gateway_routing.invoke
  participant P as Provider adapter
  B->>C: POST /chat/stream (cookie + CSRF)
  C->>S: assert_not_stopped, guard_text(user text)
  C->>M: retrieve_for_prompt / read_text (delimited as untrusted)
  C->>G: stream(messages)
  G->>G: STOP, budget, route, circuit breaker
  G->>P: stream completion
  P-->>G: chunks
  G-->>C: chunks (usage + budget recorded at end)
  C-->>B: SSE meta, token*, usage, done|stopped|error
```

Client abort cancels upstream and persists the partial message as `stopped`. Chat streams are not resumable; task streams resume via `Last-Event-ID`.

## 5. Request lifecycle: agent workflow (control flow verified-live, model text with-stub)

```mermaid
sequenceDiagram
  participant U as User
  participant API as agent_graph router
  participant T as tasks engine
  participant G as LangGraph (bounded)
  participant R as agent_roster (agent_runtime)
  participant TG as tools (tool_gateway)
  participant SB as sandbox
  U->>API: POST /agent-workflows (201)
  API->>T: submit kind agent.workflow
  T->>T: STOP, policy task.run.agent.*, budget, lease
  T->>G: run plan -> delegate -> collect -> evaluate -> synthesize
  G->>R: invoke(agent_key) (scope AND user RBAC AND policy)
  R->>TG: tool.invoke.<name> (agent allowlist + policy + scan)
  R->>SB: sandbox.run.<purpose> (programmer only)
  G->>G: step cap, STOP/cancel check between nodes, DB checkpoint
  G-->>T: result or approval interrupt
  T-->>U: SSE events, GET /tasks/{id}
```

One system owns the lifecycle: the task engine. LangGraph owns only bounded reasoning state, with a hard step cap and DB checkpoints.

## 6. Task and workflow architecture

States and transitions are enforced centrally (`contracts/tasks.TRANSITIONS`). Engine: atomic claim (`UPDATE ... WHERE status='queued'`), heartbeat, cooperative `CancellationToken`, persisted checkpoints, startup `recover()` marking orphans `interrupted`. Every start checks STOP, policy `task.run.<kind>`, budget and compute lease; `compute_class` kinds are placed through `aurora.compute` (local only; a cloud placement is reported unavailable unless the `CloudGpuExecutor` is configured, and even then tasks run in-process so it is not used for task kinds). The engine factory (`tasks/factory.py`) accepts `db`; `temporal` raises `WorkflowEngineUnavailable` and never falls back silently. The learning scheduler (`learning_sched`) decides only *when* to submit tasks; it loops only when `settings.scheduler_active` (on by default except `env=test`).

## 7. Security and governance architecture

### 7.1 Controls

| Concern | Control | Status |
|---|---|---|
| AuthN | Argon2id; 15 min JWT HS256 in httpOnly cookie; rotating opaque refresh (SHA-256 stored, reuse revokes family); login throttle; TOTP MFA with hashed single-use recovery codes; reset tokens hashed, single-use, expiring | verified-live (MFA/reset: local tests; no email delivery exists) |
| CSRF | Double-submit `X-CSRF-Token` for cookie-authed unsafe methods | verified-live |
| AuthZ | 101 RBAC permissions; per-request role load (<= 30 s cache); approver-side permissions separate from proposer-side; `admin` holds all catalogued permissions so requester != approver is additionally enforced in services | verified-live |
| Tenancy | Tenant from JWT only; `TenantMixin` auto-filtering session; isolation tests; Postgres RLS SQL generated but **never executed** | app-layer verified-live; RLS interface-only |
| Policy | `security.require_allowed`; 73 seeded builtin policies; locked policies cannot be loosened; approvals single-use, 24 h expiry, bound to action+params, no self-approval | verified-live |
| STOP | Tenant-wide persisted kill switch; the contract requires checks before every generation, task start, tool execution, agent step and sandbox run | verified-live |
| Prompt injection | Heuristic rule scanner; untrusted text delimited and labelled data | verified-live (heuristic) |
| Memory poisoning | Scan on write, quarantine, consolidation poisoning review queue | verified-live |
| Secrets | Fernet-encrypted provider keys, write-only API; S3 and HF secrets are `SecretStr` and never returned | verified-live |
| Egress | Research allowlist (4 public hosts), `web_fetch` allowlist default empty, webhook SSRF guard, provider URL guard, no off-list redirects | verified-with-stub |
| Audit | Per-tenant hash chain; the contract requires every mutating route to record an audit event in the same transaction (per-module tests exist; this document did not re-audit all 218 mutating routes) | verified-live; tamper-evident only |
| Code execution | Only through `sandbox`; static analysis, policy gate, bound approvals; `strict` refused when isolation cannot be guaranteed | subprocess backend live (not a boundary); container backend unavailable |

Detail: `docs/SECURITY_AND_SAFETY.md`, `docs/THREAT_MODEL.md`.

### 7.2 Governance mapping

Aurora structures its risk work around the NIST AI RMF 1.0 functions and the Generative AI Profile (NIST AI 600-1). This is an alignment aid, not a certification or compliance claim.

| RMF function | Aurora mechanism | State |
|---|---|---|
| Govern | RBAC, policies, approvals, separation of duties, audit chain, maturity labels, `INCIDENT_RESPONSE.md`, `ADMIN_GUIDE.md` | implemented |
| Map | `/system/modules` maturity registry, availability vocabulary, threat model, known limitations | implemented |
| Measure | `eval_bench` (9 suites, scores from executed items only), `agent_analytics`, `cognitive` calibration, usage metrics | mechanisms implemented; **no real-LLM scores exist** |
| Manage | STOP, budgets, circuit breakers, quarantine, approvals, rollback (`evo_release`), backups | implemented |

Sources: https://www.nist.gov/itl/ai-risk-management-framework , https://nvlpubs.nist.gov/nistpubs/ai/NIST.AI.600-1.pdf , https://genai.owasp.org/llm-top-10/

## 8. Technology decisions

| Tech | Status here | Why | Alternatives | Limits, infra, cost, security | Maturity |
|---|---|---|---|---|---|
| FastAPI + Pydantic | live | typed contracts, OpenAPI | Django, Litestar | sync handlers cap concurrency to the threadpool | production-ready |
| SQLAlchemy 2 + Alembic | live on SQLite | portable | SQLModel | revisions `0001`+`0002` tested on SQLite only | production-ready tech; our Postgres path unrun |
| SQLite | live (dev/test) | zero install | n/a | single writer, no pgvector | dev only |
| PostgreSQL + pgvector | **unavailable here; never run** | one store for relational + vectors, RLS | Qdrant, Milvus | psycopg 3.3.9 is installed; no server; no pgvector code | production-ready tech |
| Next.js 16 / React 19 / Tailwind 4 | live | App Router, same-origin cookies | Vite SPA | Node runtime | production-ready |
| SSE | live | one-way streams over HTTP | WebSocket | proxy buffering must be off | production-ready |
| OpenAI-compatible + Anthropic adapters | with-stub | de facto interface | LiteLLM | never contacted live | production-ready tech |
| local-fallback | live | operable with zero infra; labelled non-LLM | none | not intelligent | simulated |
| LangGraph 1.2.23 | live (control flow) | bounded stateful graphs | hand-rolled | agent reliability is model-limited | maturing |
| Temporal | **unavailable** (interface only) | durable execution | Celery, Prefect | extra cluster; no adapter | production-ready tech |
| numpy / scipy | live | checkable numerics | JAX | demonstration scale | production-ready |
| Qiskit + Aer | live (local simulator) | cross-check for the numpy simulator | Cirq | simulation only | production-ready tech |
| OpenTelemetry SDK | opt-in, in-memory exporter tested | standard tracing | proprietary APM | collector never run | production-ready tech |
| reportlab / pypdf | live | local PDF I/O | WeasyPrint | no OCR | production-ready |
| Redis | **unavailable**; only a probe reads `AURORA_REDIS_URL` | shared rate limits, STOP, breaker | Postgres | provisioned in compose, used by no backend code | production-ready tech |
| vLLM / Ollama | unavailable (not installed) | serving open-weight models | llama.cpp | no CUDA on dev Mac | production-ready tech |
| MLflow, Neo4j | not integrated (Neo4j = interface-only backend) | tracking, graph | W&B, Postgres CTEs | decide on demonstrated need | n/a |

Rule for Temporal/LangGraph: one system owns a workflow lifecycle. A future Temporal engine would implement `WorkflowEngine` and replace `DbWorkflowEngine` for a task kind; LangGraph would still run inside one activity, never as a second lifecycle controller.

## 9. Model gateway and compute

- Providers: encrypted-key CRUD; adapters `openai_compatible`, `anthropic`, `local_fallback` (seeded per tenant).
- Registry: models are `discovered | manual | builtin`. Routing: policy `local_first` (default), `cost`, `latency`, `quality`; per-provider circuit breaker (3 failures -> open 30 s -> half-open); fallback chain; `POST /routing/resolve` explains decisions.
- Every call (including every agent, eval and task call, via `gateway_routing.invoke`) enforces STOP, budget, breaker, and records usage with `simulated`.
- Compute: local by default; confidential data never leaves local; cloud needs enablement, approval and a configured `CloudGpuExecutor` (env `AURORA_CLOUD_GPU_ENDPOINT`, `_API_KEY`, `_PRICE_PER_HOUR_USD`), otherwise denied with an honest reason. Hardware here: Apple M5, 16 GB, no CUDA.

## 10. Frontend architecture

Next.js App Router; thin `app/(app)/<page>` routes render `features/<page>` views; one `request<T>()` client (cookies, CSRF, single refresh retry, `ApiError` with request id); `fetch`-stream SSE reader. Every view handles loading, empty, error and simulated/unavailable states. App pages present in `apps/web/app/(app)`: overview, chat, knowledge, models, security, analytics, task-history, settings, notifications, plus the ten former status pages now backed by modules: agents, research, learning, self-improvement, experiments, simulator, innovation, quantum, cognitive, robotics (feature folders exist for all; browser verification is recorded by the verifier, not here). `apps/admin` (port 3001) is a separate operator console (tenant, users, roles, settings, audit, backups) sharing the web API client.

## 11. Observability

Structured logs with contextvars (`request_id`, `tenant_id`, `user_id`), `X-Request-ID` on every response, request count/latency by route template, `/health/live`, `/health/ready`, `/health/modules`, `/metrics` (in-process, reset on restart). `telemetry` adds opt-in OpenTelemetry spans (`http.request`, `task.run`, `agent.run`, `model.call`; no-op unless `AURORA_OTEL_ENABLED`), `/telemetry/metrics` (Prometheus text including extension metrics) and GPU metrics (`nvidia-smi` only; **unavailable** on this machine). Audit events are the security record, separate from logs. `infrastructure/monitoring/*` (Prometheus, OTel collector, Grafana JSON) is unvalidated.

## 12. Deployment topologies

| Topology | State |
|---|---|
| Dev: SQLite, `make api` + `make web`, no Docker | verified (live smoke on 2026-11-19 covered Phase 1) |
| Docker dev (compose: postgres+pgvector, redis, api, web, admin) | files exist; **never built or run** (no Docker here) |
| Hybrid prod: Postgres + pgvector, vLLM on GPU node, reverse proxy | **not run; not deployed** |
| Worker process (`aurora.worker`) | compose placeholder only; the entrypoint does not exist (the engine runs inside the API process) |

Production refuses to start with the dev secret or insecure cookies.

## 13. Risks and open items

1. Postgres, RLS, Docker, Redis, GPU and every live external API are unexecuted. 2. Rule-based injection scanning is bypassable; defence is architectural. 3. In-process STOP cache, breaker, metrics and rate limiters require a single API process. 4. Hash embeddings are weak; neural embeddings need a real provider. 5. The subprocess sandbox is not a security boundary. 6. No real LLM has ever answered, so no model-quality or agent-quality claim is supportable. 7. Several canonical task kinds (`learning.*`, `research.report`, `evo.*`) are not yet registered; their workflows report unavailable.
