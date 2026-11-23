# Aurora Implementation Plan

> **Status update 2026-11-19 (Phases 2-9).** The phase numbering in section 1 is the early plan; the executed numbering follows the original master plan (Phase 2 agents/tools/collaboration, 3 research and knowledge, 4 learning and evaluation, 5 training and self-improvement, 6 experiments/discovery, 7 simulation/innovation/sandbox, 8 quantum/cognitive/robotics, 9 platform hardening); see `docs/RESEARCH_ROADMAP.md` section 2. Items this plan puts in Phase 2 (Postgres+pgvector, Redis, verified Docker, neural embeddings, SSO, Temporal) are **still not done**. Current, code-reconciled sources: `docs/INTELLIGENCE_MODULES.md` (per-module status with the labels implemented-verified-live / implemented-verified-with-stub / interface-only / unavailable), `docs/SYSTEM_ARCHITECTURE.md`, `docs/KNOWN_LIMITATIONS.md`, `docs/RESEARCH_ROADMAP.md`. Statements below that describe agents, research, learning, simulation, quantum, cognitive or robotics as "planned" or "status page only" are **historical**: those modules now exist in code (54 modules, 439 routes) with the honesty limits stated in the documents above. Nothing is deployed; no real LLM, Postgres, Docker, GPU or live external API has been used.

Labels: **[P1]** implemented in Phase 1 per `docs/CONTRACT.md` (reconciled with code 2026-11-19) | **[planned]** designed only, no code, UI shows an honest status page | **[experimental]** research-grade, not for production reliance.
If this document and `backend/aurora/contracts/` disagree, the code wins. Web sources were not re-fetched in this pass; URLs are official project pages, verify versions before adopting.
Aurora makes no AGI or consciousness claims. Learning != training: saving memory never changes model weights.

## 1. Phases

| Phase | Scope | Status |
|---|---|---|
| 0 | Audit and architecture: `PROJECT_AUDIT.md`, `CONTRACT.md`, `hardware.json`, this plan | [P1] docs |
| 1 | Foundation and intelligence core (section 3) | [P1] |
| 2 | Production data plane: Postgres+pgvector, further Alembic revisions and tested upgrade path, Redis, verified Docker/compose images, neural embeddings, distributed rate limiting, MFA/SSO | [planned] |
| 3 | Durable execution and agents: Temporal behind `WorkflowEngine`, LangGraph bounded agents, tool registry with deny-by-default, research pipelines | [planned] |
| 4 | Self-hosted serving and learning: vLLM on GPU hosts, MLflow tracking, evaluation harness, approved fine-tune jobs (separate from memory) | [planned] |
| 5 | Knowledge graph (Neo4j), simulation, cloud executor, then quantum/robotics/cognitive research modules | [planned] / [experimental] |

Out of scope in Phase 1 (CONTRACT section 13): agents, research pipelines, learning loops, experiments, simulator, quantum, cognitive, robotics, cloud compute execution, neural embeddings, Postgres/Redis/Docker deployment, distributed rate limiting (per-process limiters exist for login, /security/scan, /security/evaluate), MFA, SSO.

## 2. Architecture

```mermaid
flowchart LR
  Web[Next.js 16 web :3000] -->|/api/v1 rewrite, httpOnly cookie| API[FastAPI :8000]
  API --> Core[audit, core_auth, rbac, observability]
  API --> Sec[security, budgets]
  API --> GW[gateway_providers + gateway_routing]
  API --> Mem[memory]
  API --> Tasks[tasks: DbWorkflowEngine]
  API --> Chat[conversations + chat_stream]
  GW --> Local[local_fallback, labelled simulated]
  GW --> OAI[OpenAI-compatible: vLLM, Ollama, LM Studio]
  GW --> Ext[Anthropic / external, optional]
  Core & Sec & Mem & Tasks & Chat --> DB[(SQLite dev/test, Postgres+pgvector prod)]
```

Layering (imports only go downward): L1 audit, L2 core_auth/observability, L3 rbac, L4 security/budgets/gateway_providers, L5 gateway_routing/uploads/compute/memory/tasks, L6 conversations/chat_stream/integrations, L7 system.

### Chat request flow [P1]

```mermaid
sequenceDiagram
  participant U as Browser
  participant C as chat_stream
  participant S as security
  participant B as budgets
  participant M as memory
  participant G as gateway_routing
  participant D as conversations
  U->>C: POST /chat/stream
  C->>S: assert_not_stopped, guard_text
  C->>B: check
  C->>M: retrieve_for_prompt (delimited untrusted)
  C->>G: stream (breaker, fallback chain, usage record)
  G-->>C: chunks
  C-->>U: SSE events
  C->>D: persist assistant message incrementally
```

### Task lifecycle [P1]

Transitions are enforced centrally in `tasks.service.transition` (`contracts/tasks.TRANSITIONS`). `DbWorkflowEngine` implements `WorkflowEngine`: thread pool, atomic claim (`UPDATE ... WHERE status='queued'`), heartbeat, cooperative cancel, persisted checkpoints, `recover()` marks orphaned `running` as `interrupted`. Task start checks STOP, policy `task.run.<kind>`, budget and compute lease.

```mermaid
stateDiagram-v2
  [*] --> queued
  queued --> running
  running --> succeeded
  running --> failed
  running --> cancelled
  running --> interrupted
  interrupted --> queued: resume
```

Exact states are defined by `TRANSITIONS`; this diagram is illustrative.

## 3. Phase 1 deliverables

| Capability | Module(s) | Notes |
|---|---|---|
| Auth, sessions | `core_auth` | httpOnly cookie + JWT + CSRF, refresh families, login throttling |
| RBAC | `rbac` | permission catalogue, custom roles, last-owner guard |
| DB + migrations | `db`, `backend/alembic` | `create_all` at startup; baseline Alembic revision `0001` (SQLite up/down tested); no upgrade path beyond it (honest gap) |
| Model gateway | `gateway_providers`, `gateway_routing` | real inference via openai_compatible and anthropic adapters when configured; discovery; circuit breaker; routing policies |
| Streaming chat | `chat_stream` | SSE, stop, retry, feedback, export |
| Persistence | `conversations`, `uploads` | per-user ownership, search, validated uploads |
| Tasks | `tasks` | kinds `system.noop`, `llm.complete` |
| Memory | `memory` | hybrid BM25-style + `local-hash-v1` hashed n-gram cosine (non-neural), poisoning guard, quarantine |
| Safety | `security`, `budgets`, `audit` | policy engine, approvals, STOP, rule-based injection scanner, hash-chained audit |
| Dashboard | `system`, `integrations`, `compute`, UI | real state only; unavailable sections listed, never zeroed |
| Observability | `observability` | structured logs with request/tenant ids, in-process Prometheus-text metrics, health endpoints |
| Docker dev env | repo root | Docker is not installed on the dev machine, so files cannot be validated locally: mark [planned] until built on a Docker host |

Real inference depends on a configured provider. Without one, only the labelled deterministic fallback answers, and the dashboard says so.

Not Phase 1: all modules listed under `PLANNED` in `aurora.modules` render status pages only.

## 4. Technology selection

| Tech | Role | Why | Alternatives | Limits / risks | Infra, cost | Security | Complexity | Maturity |
|---|---|---|---|---|---|---|---|---|
| FastAPI https://fastapi.tiangolo.com | API | typed, OpenAPI | Django, Litestar | sync handlers in threadpool by design (CONTRACT 3.1) | none | standard | low | production-ready [P1] |
| SQLAlchemy 2 + Alembic https://docs.sqlalchemy.org https://alembic.sqlalchemy.org | ORM, migrations | portable SQLite/Postgres | SQLModel, raw SQL | SQLite lacks some Postgres features; baseline revision only | none | parameterised queries | medium | production-ready; migrations partial |
| PostgreSQL + pgvector https://www.postgresql.org/docs/ https://github.com/pgvector/pgvector | prod source of truth, vectors | one store for relational + ANN | Qdrant, Weaviate | not installed locally; ANN tuning at scale | managed or self-host, backup needed | RLS possible, TLS | medium | production-ready [planned deploy] |
| Next.js / React / Tailwind https://nextjs.org/docs https://tailwindcss.com/docs | web UI | App Router, rewrites keep cookie same-origin | Vite SPA | version churn | Node build | CSP needed | medium | production-ready [P1] |
| SSE https://html.spec.whatwg.org/multipage/server-sent-events.html | streaming | simple, proxy friendly, one-way | WebSocket | no client-to-server channel; proxies may buffer | none | cookie auth works | low | production-ready [P1] |
| vLLM https://docs.vllm.ai | self-hosted serving | OpenAI-compatible, batching | llama.cpp, TGI | needs GPU for useful throughput; none locally | GPU hosts, high | network-isolate endpoint | high | production-ready [planned] |
| Ollama https://github.com/ollama/ollama | local CPU/Metal serving | easy local models | LM Studio, llama.cpp | slower, small models | local | bind localhost | low | usable, dev-grade [P1 via adapter; probe reports unavailable if absent] |
| Temporal https://docs.temporal.io | durable workflows | retries, timers, history | Celery, Prefect | extra cluster; determinism rules | server + workers | mTLS, namespaces | high | production-ready [planned] |
| LangGraph https://langchain-ai.github.io/langgraph/ | bounded agent graphs | explicit state, step limits | hand-rolled loop, other frameworks | fast-moving API | none | tools still gated by `security` | medium | evolving [planned] |
| MLflow https://mlflow.org/docs/latest/ | experiment tracking | standard registry | Weights and Biases | needs store and artifact backend | modest | auth not built in | medium | production-ready [planned] |
| Neo4j https://neo4j.com/docs/ | knowledge graph | native graph queries | Postgres recursive CTEs, Apache AGE | extra system, licensing review | server | auth, TLS | high | production-ready [planned; may be unnecessary] |
| Redis https://redis.io/docs/ | rate limits, cache | fast shared counters | Postgres | not installed locally | small | auth, TLS | low | production-ready [planned] |
| Prometheus text format https://prometheus.io/docs/instrumenting/exposition_formats/ | metrics | scrape-compatible | OpenTelemetry | in-process metrics reset on restart, per-process only | none | protect endpoint | low | production-ready [P1] |
| OpenTelemetry https://opentelemetry.io/docs/ | traces | vendor-neutral | vendor SDKs | not in Phase 1 | collector | scrub payloads | medium | production-ready [planned] |
| Neural embeddings (open-weight sentence models served via vLLM/Ollama) | memory retrieval | replace `local-hash-v1` | hosted embedding APIs | re-embed on model change; store `EMBEDDING_MODEL` per row | CPU ok, GPU faster | content leaves host only if cloud | medium | [planned] |
| Quantum / robotics / cognitive simulation | research | none committed | none | no hardware access; any result would be simulation | n/a | n/a | very high | [experimental], status pages only |

Rules for swapping: Temporal replaces `DbWorkflowEngine` behind `WorkflowEngine`; never two systems controlling one workflow lifecycle. LangGraph runs inside a single Temporal activity or task handler with a step and budget cap; Temporal owns durability, LangGraph owns only the reasoning loop. Tool use is deny-by-default and authorised by `security.require_allowed`, never by model output.

## 5. Governance and risk

Aurora aligns controls with:
- NIST AI Risk Management Framework 1.0 (Govern, Map, Measure, Manage): https://www.nist.gov/itl/ai-risk-management-framework , publication https://doi.org/10.6028/NIST.AI.100-1
- NIST AI 600-1 Generative AI Profile: https://doi.org/10.6028/NIST.AI.600-1

| RMF function | Aurora mechanism |
|---|---|
| Govern | RBAC, policy engine, approvals (requester cannot approve own high/critical), STOP switch, audit hash chain [P1] |
| Map | module maturity registry (`implemented/partial/simulated/planned/research`), `honesty_notes` alert [P1] |
| Measure | per-call usage log, budgets, health/metrics; model evaluation harness [planned] |
| Manage | circuit breakers, quarantine of suspect memory, injection scanner, incident response via STOP [P1] |

GenAI-profile risks addressed in Phase 1: confabulation (fallback labelled, no fake metrics), information security and prompt injection (untrusted-as-data, rule-based scanner, which is a heuristic and not complete protection), data privacy (confidential data stays local per `compute.decide`), human-AI configuration (approvals). Not addressed yet: bias/fairness evaluation, content-provenance, red-team programme [planned].

## 6. Testing and quality gates

Per module (CONTRACT section 11): happy path, authz denial, tenant isolation, validation error, one failure mode; `tests/test_contract_conformance.py` verifies every table route exists; `ruff` and `bandit` clean. Run with `.venv/bin/python -m pytest backend/tests/<module>`. Verified results from 2026-11-19 are in `BUILD_STATUS.md`; this document does not track pass counts.

## 7. Known gaps and risks

- Only the baseline Alembic revision `0001` exists; schema also created via `create_all`, so upgrades of existing data are unsupported.
- Postgres, Redis, Docker, GPU unavailable locally; their paths are untested here.
- `local-hash-v1` retrieval is lexical-ish and weak on paraphrase.
- Injection scanner is rule-based and bypassable; defence relies also on delimiting, deny-by-default and approvals.
- In-process metrics and STOP cache are per-process; multi-worker deployment needs shared state [planned].
- Single 16 GB machine: model size is limited to small quantised models.
