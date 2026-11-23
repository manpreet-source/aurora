# Aurora: Project Vision

> **Status update 2026-11-19 (Phases 2-9).** The vision text is unchanged; the scope table below is the Phase 1 view. Current, code-reconciled sources: `docs/INTELLIGENCE_MODULES.md` (per-module status with the labels implemented-verified-live / implemented-verified-with-stub / interface-only / unavailable), `docs/SYSTEM_ARCHITECTURE.md`, `docs/KNOWN_LIMITATIONS.md`, `docs/RESEARCH_ROADMAP.md`. Statements below that describe agents, research, learning, simulation, quantum, cognitive or robotics as "planned" or "status page only" are **historical**: those modules now exist in code (54 modules, 439 routes) with the honesty limits stated in the documents above. Nothing is deployed; no real LLM, Postgres, Docker, GPU or live external API has been used.

Status legend: **[P1]** implemented in Phase 1 (per `CONTRACT.md`; reconciled with code 2026-11-19), **[planned]** designed, not built, **[experimental]** research-grade, may never ship.
If this file and `CONTRACT.md` / `backend/aurora/contracts/` disagree, the contract and code win.

## 1. Vision

Aurora is an independent, modular, honest AI research platform: a command centre for running models, conversations, tasks and memory under explicit governance, with every capability labelled by real maturity. It is a tool for researchers and operators, not an autonomous mind.

Principles (all enforced in the contract, section 0 and 3):

1. **Honesty first.** No fake capability, metric, or activity. Missing infrastructure shows `unavailable` / `not_configured`; stand-ins show `simulated`. The deterministic local fallback is labelled "not an LLM" on every message.
2. **Independence.** No hard dependency on any vendor. Providers are replaceable adapters; open-weight, self-hosted models via OpenAI-compatible endpoints are first-class; external providers are optional.
3. **Safety by construction.** The model is never the authority on permissions. Untrusted text (uploads, retrieved memory, tool output, model output) is data, never instructions. Unknown tools are denied by default. A tenant-wide STOP is checked before every generation and task step.
4. **Learning is not training.** Saving a memory record changes retrieval, not weights. Anything that does change weights is a separate, evaluated, human-approved pipeline [planned].
5. **No consciousness / AGI claims.** Aurora makes none, in code, UI, or docs.
6. **Local + cloud hybrid, CPU-capable.** Confidential data never leaves local. Cloud execution is [planned]; in Phase 1 `cloud_available=false`.

## 2. Scope by phase

| Area | Phase | Maturity |
|---|---|---|
| Auth (JWT + httpOnly cookie + CSRF), tenants, RBAC with custom roles | 1 | [P1] |
| DB + models; baseline Alembic revision `0001` (SQLite up/down tested) alongside `create_all` at startup | 1 | [P1] / migrations partial |
| Model gateway: provider adapters (`openai_compatible`, `anthropic`, `local_fallback`), discovery, routing, circuit breaker, usage, budgets | 1 | [P1] |
| Streaming chat over SSE, persistence, stop/retry/feedback/export | 1 | [P1] |
| Conversations, uploads (magic-byte sniffing), task management (`DbWorkflowEngine`) | 1 | [P1] |
| Memory: records, poisoning guard, hybrid retrieval (BM25-style + hashed n-gram vectors, **non-neural**) | 1 | [P1] |
| Security: policy engine, approvals, STOP, injection scanner (rule-based), tamper-evident audit chain | 1 | [P1] |
| Observability: structured logs, request IDs, `/health/*`, in-process Prometheus-text metrics | 1 | [P1] |
| Command-centre dashboard (`/overview/state`), honest status pages | 1 | [P1] |
| Dev environment: SQLite, `make` targets; Docker Compose dev env | 1 | Docker not installed on the audit machine; reported `unavailable` |
| PostgreSQL + pgvector as production store; further Alembic revisions and Postgres-tested upgrade path | next | [planned] |
| Temporal durable workflows; LangGraph bounded agents (multi-agent) | 2+ | [planned] |
| Neural embeddings, rerankers, vLLM serving, MLflow tracking, Neo4j knowledge graph | 2+ | [planned] |
| Learning, self-improvement, evolution, simulation, quantum, robotics, cognitive | 3+ | [planned] / [experimental]; UI shows status pages only |

## 3. System context

```mermaid
flowchart LR
  U[Researcher / operator] --> W[Next.js web app :3000]
  W -- "/api/v1 proxy (same-origin cookie)" --> A[FastAPI backend :8000]
  A --> DB[(SQLite dev / PostgreSQL+pgvector prod)]
  A --> GW[Model gateway]
  GW --> L[Local: Ollama / vLLM / LM Studio]
  GW -. optional .-> X[External providers]
  GW --> F[Local fallback: deterministic, simulated]
  A --> OBS[Logs / metrics / audit chain]
```

## 4. Backend layering [P1]

Modules are auto-discovered; a module may import only lower-layer services.

```mermaid
flowchart BT
  L1[L1 audit] --> L2[L2 core_auth, observability]
  L2 --> L3[L3 rbac]
  L3 --> L4[L4 security, budgets, gateway_providers]
  L4 --> L5[L5 gateway_routing, uploads, compute, memory, tasks]
  L5 --> L6[L6 conversations, chat_stream, integrations]
  L6 --> L7[L7 system]
```

Cross-layer wiring goes through `aurora.registry` / `app.state` (e.g. overview contributors).

## 5. Chat request flow [P1]

```mermaid
sequenceDiagram
  participant B as Browser
  participant C as chat_stream
  participant S as security
  participant M as memory/uploads
  participant G as gateway_routing
  participant P as Provider adapter
  B->>C: POST /chat/stream
  C->>S: assert_not_stopped, scan user text
  C->>M: retrieve context (wrapped as untrusted data)
  C->>G: stream(messages)
  G->>G: STOP, budget, circuit breaker, route
  G->>P: stream completion
  P-->>B: SSE tokens (via C)
  C->>C: persist assistant message incrementally
  G->>G: record usage + budget
```

## 6. Security and governance model

- **AuthN/Z:** short-lived JWT in httpOnly cookie + CSRF; permission catalogue with default roles; ownership rules per user; tenant isolation enforced at the session level and tested per module.
- **Policy gate:** every execute / spend / external-contact / security-state action calls `security.require_allowed`; high/critical risk needs a single-use approval (requester cannot self-approve).
- **Untrusted content:** rule-based injection scanner (override, role hijack, exfil, hidden text, encoded payloads). It is a heuristic layer, not a guarantee; the structural defence is that untrusted text is delimited and has no authority.
- **Secrets:** provider keys Fernet-encrypted, never returned or logged; SSRF guard on provider `base_url` (metadata ranges rejected).
- **Audit:** append-only per-tenant hash chain, verifiable via API; no secrets or full message bodies.
- **Framework alignment:** the design maps to the NIST AI Risk Management Framework functions (Govern: RBAC, policy, audit; Map: module maturity labels and honesty notes; Measure: usage/eval hooks, `IntelligenceModule.evaluate`; Manage: STOP, budgets, approvals, quarantine) and to the Generative AI Profile (prompt-injection, confabulation, data-provenance risks). Alignment is a design intent, not a certification. Threat taxonomy reference: OWASP Top 10 for LLM Applications.
  - NIST AI RMF: https://www.nist.gov/itl/ai-risk-management-framework
  - NIST AI 600-1, Generative AI Profile: https://doi.org/10.6028/NIST.AI.600-1
  - OWASP LLM Top 10: https://genai.owasp.org/llm-top-10/

## 7. Technology selection

| Tech | Role | Why | Alternatives | Limits / cost / security | Complexity | Readiness |
|---|---|---|---|---|---|---|
| FastAPI ([docs](https://fastapi.tiangolo.com/)) | API | Typed, OpenAPI generation, Pydantic validation. Sync handlers by contract for SQLite correctness | Django, Litestar | Threadpool concurrency; free | Low | Production-ready [P1] |
| Next.js + React + Tailwind ([docs](https://nextjs.org/docs)) | Web UI | App Router, server components, same-origin proxy for cookies | Vite SPA, SvelteKit | Node build chain; free | Medium | Production-ready [P1] |
| SSE ([WHATWG spec](https://html.spec.whatwg.org/multipage/server-sent-events.html)) | Streaming | One-way token stream, plain HTTP, replay via event ids | WebSocket | No client-to-server channel (stop is a separate POST); proxy buffering must be disabled | Low | Production-ready [P1] |
| SQLite | Dev/test DB | Zero setup (Postgres absent locally) | - | Single writer; not for production | Low | Dev only [P1] |
| PostgreSQL + [pgvector](https://github.com/pgvector/pgvector) | Production source of truth and vector search | One store for relational + vectors, transactions, mature ops | Qdrant, Weaviate, Milvus | Needs hosting/ops; HNSW/IVFFlat memory cost; row-level security available | Medium | Production-ready, [planned] for Aurora |
| OpenAI-compatible endpoints ([Ollama](https://github.com/ollama/ollama/blob/main/docs/openai.md), [vLLM](https://docs.vllm.ai/en/latest/serving/openai_compatible_server.html)) | Local/self-hosted inference | De facto wire standard; swap backends by URL | Native SDKs per vendor | Compatibility is partial per server; model quality/hardware bound. Audit machine: 16 GB, no CUDA, so only small models on CPU/Metal | Low | Adapter [P1]; servers not installed locally (reported `unavailable`) |
| vLLM | High-throughput GPU serving | Continuous batching, PagedAttention | TGI, llama.cpp server | Needs a CUDA/ROCm GPU for real use; GPU cost | High | Production-ready; [planned] |
| Anthropic Messages API ([docs](https://docs.anthropic.com/)) | Optional external provider | Adapter proves provider replaceability | OpenAI, others | Data leaves the machine, per-token cost, gated by policy and budget | Low | [P1] adapter, optional |
| Temporal ([docs](https://docs.temporal.io/)) | Durable workflows | Replay-based durability, retries, timers | Celery, Airflow, Prefect, DB queue | Extra cluster to run; determinism constraints; ops cost | High | Production-ready; [planned]. Phase 1 uses `DbWorkflowEngine` behind the `WorkflowEngine` interface |
| LangGraph ([docs](https://langchain-ai.github.io/langgraph/)) | Bounded agent reasoning | Explicit graph state, checkpoints, human-in-the-loop | Plain code state machines, other agent frameworks | Fast-moving API; agent outputs non-deterministic; must run inside budgets/policy | Medium | [planned]; agent behaviour [experimental] |
| MLflow ([docs](https://mlflow.org/docs/latest/)) | Experiment/eval tracking | Run and model registry, evaluation | Weights & Biases, DVC | Server + artifact store to operate | Medium | Production-ready; [planned] |
| Neo4j ([docs](https://neo4j.com/docs/)) | Knowledge graph | Native graph queries | Postgres recursive CTEs / Apache AGE | License and ops cost; second store to keep consistent | High | Production-ready; [planned], only if Postgres proves insufficient |
| Hashed char-n-gram + BM25 hybrid retrieval | Phase 1 memory search | Offline, deterministic, no model download | Neural embeddings + reranker | Lexical-ish quality; labelled `local-hash-v1`, non-neural | Low | [P1], intentionally basic |

**Lifecycle rule:** a workflow lifecycle is controlled by exactly one system. When Temporal arrives it replaces `DbWorkflowEngine` for that workflow type; they never co-own a run. LangGraph runs inside a single Temporal activity or task step, never as a second lifecycle controller.

## 8. Planned architecture (not built)

```mermaid
flowchart LR
  API[FastAPI] --> WE{WorkflowEngine interface}
  WE --> DBW[DbWorkflowEngine P1]
  WE -. later .-> TMP[Temporal]
  TMP --> LG[LangGraph agent step, bounded]
  LG --> GW[Model gateway]
  GW --> VLLM[vLLM / Ollama]
  API --> PG[(Postgres + pgvector)]
  API -. later .-> MLF[MLflow]
  API -. later .-> N4J[(Neo4j)]
```

Advanced modules plug in through the `IntelligenceModule` protocol (`initialize/execute/evaluate/health_check/shutdown`) and task kinds. Phase 1 registers no implementations. Each future module must ship an evaluation suite, honour `ExecutionContext` budget/cancel, and set `simulated=True` for stand-ins.

| Module | Intent | Status |
|---|---|---|
| Agents (multi-agent) | Bounded plans with tool allow-lists, approvals | [planned] |
| Research pipelines / knowledge | Cited retrieval, provenance | [planned] |
| Learning / self-improvement | Offline, evaluated, human-approved changes (prompts, retrieval config, fine-tunes) | [planned] / [experimental] |
| Simulation | Clearly labelled simulated environments | [planned] |
| Quantum, robotics, cognitive | Research tracks; no claims until measurable results exist | [experimental] |

## 9. Honesty and risk register

| Risk | Mitigation |
|---|---|
| Fallback mistaken for a real LLM | `simulated=true`, badge, `honesty_notes` alert |
| Prompt injection via uploads/memory | Scanner + delimiting + no authority + quarantine |
| Memory poisoning | Poisoning guard, trust rules, unverified content never high-trust |
| Runaway cost or loops | Hard/soft budgets, circuit breaker, STOP, task cancel |
| Tenant data leakage | Session-level tenant filter + isolation tests |
| Overclaiming roadmap | Module registry with maturity; `501 not_implemented`, status pages |
| Hardware limits (16 GB, no CUDA) | CPU-capable design; compute placement reports reality |

## 10. Open items

- Postgres/pgvector migration path and first Alembic revisions.
- Docker dev environment cannot be verified on the audit machine (Docker absent).
- Neural embeddings model choice: discover from providers, never hardcode.
- Re-reconcile this document with code after any Phase 1 change.
