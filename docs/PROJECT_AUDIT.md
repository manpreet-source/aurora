# Aurora: Project Audit and Architecture (Phase 0 / Phase 1)

> **Status update 2026-11-19 (Phases 2-9).** This audit describes the Phase 0/1 baseline and remains accurate for that scope (environment facts, Phase 1 security audit). Current, code-reconciled sources: `docs/INTELLIGENCE_MODULES.md` (per-module status with the labels implemented-verified-live / implemented-verified-with-stub / interface-only / unavailable), `docs/SYSTEM_ARCHITECTURE.md`, `docs/KNOWN_LIMITATIONS.md`, `docs/RESEARCH_ROADMAP.md`. Statements below that describe agents, research, learning, simulation, quantum, cognitive or robotics as "planned" or "status page only" are **historical**: those modules now exist in code (54 modules, 439 routes) with the honesty limits stated in the documents above. Nothing is deployed; no real LLM, Postgres, Docker, GPU or live external API has been used.

Status labels: **[implemented]** = Phase 1 scope per `docs/CONTRACT.md`; **[planned]** = chosen, not built; **[experimental]** = research-grade, unproven. Reconciled with code 2026-11-19; test, lint, build, smoke, e2e and axe results from that day are in `BUILD_STATUS.md` (backend 775 passed). If this file and `backend/aurora/contracts/` disagree, the contracts win.

Honesty rule: no capability is claimed that is not built. Aurora makes no AGI or consciousness claims. "Learning" in Aurora means stored memory and evaluation data; it does not change model weights. Missing infrastructure is reported as `unavailable` or `not_configured`.

## 1. Environment audit (2026-11-19)

| Item | Fact | Consequence |
|---|---|---|
| Hardware | Apple M5, 10 cores, 16 GB RAM, Metal GPU, no CUDA | CPU-only operation is the baseline; only small open-weight models run locally |
| Runtime | Project venv CPython 3.12.14; Node 24; Next 16.4.6, React 19, Tailwind 4, TS 5.9 | Code targets Python >= 3.11 |
| Absent | Docker, PostgreSQL, Redis, Ollama, vLLM, GPU backend | Dev DB is SQLite; Postgres/Docker paths are untested here |
| Default model | Deterministic local fallback (not an LLM), labelled `simulated=true` | Chat works offline but is never presented as reasoning |

## 2. Capability audit

| Capability | Maturity | Notes |
|---|---|---|
| Auth (Argon2id, JWT + refresh rotation, CSRF) | implemented | No MFA or SSO in Phase 1 |
| RBAC (default + custom roles, per-request resolution) | implemented | Permissions are never decided by the model |
| DB, tenancy, audit hash chain | implemented | SQLite dev; `create_all` at startup; baseline Alembic revision `0001` only |
| Model gateway (OpenAI-compatible, Anthropic, fallback), routing, circuit breaker, usage | implemented | Real inference needs a configured provider |
| Streaming chat (SSE), persistence, stop/retry/feedback/export | implemented | Chat streams are not resumable |
| Uploads (magic-byte sniffing, injection scan) | implemented | |
| Task runner (`DbWorkflowEngine` behind `WorkflowEngine`) | implemented | Kinds: `system.noop`, `llm.complete` |
| Memory (hybrid retrieval, poisoning guard, quarantine) | implemented (partial) | Embeddings are hashed char-n-grams (`local-hash-v1`), not neural; no pgvector in Phase 1 |
| Security gate (policy, approvals, STOP, injection scanner) | implemented | Rule-based scanner; not a complete defence |
| Budgets, compute placement | implemented | No cloud executor exists, so `cloud_available=false` |
| Observability (logs, health, in-process Prometheus text) | implemented | No tracing backend, no external metrics store |
| Command-centre dashboard | implemented | Real state only; unavailable sections are `null` |
| Rate limiting (beyond login), MFA, SSO, Postgres/Redis/Docker deployment | planned | |
| Multi-agent, research, experiments, simulator | planned | Honest status pages only |
| Learning, self-improvement, innovation, quantum, cognitive, robotics | planned (research) | Status pages only; no implementation |

## 3. System architecture

```mermaid
flowchart LR
  B[Browser] -->|/api/v1 proxy, httpOnly cookies| W[Next.js web :3000]
  W --> A[FastAPI API :8000]
  A --> M[Modules L1..L7]
  M --> DB[(SQLite dev / PostgreSQL+pgvector prod)]
  M --> G[Model gateway]
  G -->|OpenAI-compatible| L[Ollama / vLLM / LM Studio]
  G -->|Messages API| X[External provider, optional]
  G --> F[Local fallback, simulated]
  M --> T[DbWorkflowEngine threads]
  T -.swap.-> TW[Temporal, planned]
```

Module layers (imports only downward): L1 audit; L2 core_auth, observability; L3 rbac; L4 security, budgets, gateway_providers; L5 gateway_routing, uploads, compute, memory, tasks; L6 conversations, chat_stream, integrations; L7 system.

### Chat request flow

```mermaid
sequenceDiagram
  participant U as Client
  participant C as chat_stream
  participant S as security
  participant Me as memory
  participant R as gateway_routing
  participant P as provider
  U->>C: POST /chat/stream
  C->>S: assert_not_stopped, guard_text
  C->>R: budget check
  C->>Me: retrieve_for_prompt (delimited untrusted data)
  C->>R: stream(messages)
  R->>P: upstream stream (circuit breaker, fallback chain)
  P-->>U: SSE token events
  C->>C: persist assistant message incrementally; usage + budget recorded
```

### Task lifecycle

```mermaid
stateDiagram-v2
  [*] --> queued
  queued --> running: atomic claim
  running --> succeeded
  running --> failed
  running --> cancelled: cooperative cancel
  running --> interrupted: recover() on restart
  interrupted --> queued: resume
  failed --> queued: resume
```

The exact transition table is `contracts/tasks.TRANSITIONS`; this diagram is illustrative.

## 4. Technology selection

| Technology | Role | Why | Alternatives | Limits / risks | Infra and cost | Status |
|---|---|---|---|---|---|---|
| FastAPI (https://fastapi.tiangolo.com) | API | Typed, OpenAPI generated | Django, Flask | Sync handlers run in a threadpool | Low | production-ready [implemented] |
| SQLAlchemy 2 + Alembic (https://docs.sqlalchemy.org, https://alembic.sqlalchemy.org) | ORM, migrations | Dialect portability SQLite to Postgres | SQLModel, raw SQL | Phase 1 uses `create_all`; baseline revision `0001` only | Low | production-ready; migrations planned |
| PostgreSQL + pgvector (https://www.postgresql.org/docs/, https://github.com/pgvector/pgvector) | Production source of truth, vector search | One store for relational and vector data | Qdrant, Weaviate, Milvus | Not installed locally, so unverified here; ANN index tuning needed at scale | Managed or self-hosted | production-ready [planned for deploy] |
| SQLite | Dev/test DB | Zero install | Postgres | Single writer; FTS5 not used (conversation search is `LIKE`) | None | [implemented] dev only |
| Next.js + React + Tailwind (https://nextjs.org/docs, https://tailwindcss.com/docs) | Frontend | App Router, rewrites keep cookies same-origin | Vite SPA, Remix | Fast-moving major versions | Node | production-ready [implemented] |
| SSE (https://html.spec.whatwg.org/multipage/server-sent-events.html) | Streaming | Simple, one-way, proxy-friendly | WebSocket, gRPC streaming | One-way; `fetch`-based reader needed for POST | Low | [implemented] |
| OpenAI-compatible adapters; vLLM (https://docs.vllm.ai), Ollama (https://ollama.com), llama.cpp (https://github.com/ggml-org/llama.cpp) | Self-hosted inference | Replaceable, open-weight; no lock-in | Direct SDKs per vendor | vLLM needs a GPU for practical throughput; Ollama/llama.cpp fit CPU or Metal; model quality bounded by hardware | GPU cost for vLLM | adapter [implemented]; servers absent locally |
| Anthropic Messages API (https://docs.anthropic.com) | Optional external provider | Optional adapter | Any other provider | Data leaves the machine; per-token cost; gated by security policy and budget | Paid | [implemented] adapter, optional |
| Temporal (https://docs.temporal.io) | Durable workflows | Durable execution, retries, history | Celery, Prefect, Airflow | Operational weight (server + DB); determinism constraints | Server + persistence | production-ready [planned] |
| DbWorkflowEngine | Phase 1 task runner | No extra infra; same interface | Temporal now | Single-process threads; no distributed scheduling | None | [implemented] |
| LangGraph (https://langchain-ai.github.io/langgraph/) | Bounded agent reasoning | Explicit graph with state and checkpoints | Hand-rolled loops, AutoGen | Agent reliability is unproven; must stay bounded | Library | [planned] |
| MLflow (https://mlflow.org/docs/latest/) | Experiment tracking | Standard tracking and registry | Weights and Biases | Needs a server | Low | [planned] |
| Neo4j (https://neo4j.com/docs/) | Knowledge graph | Graph queries | Postgres recursive CTE, Apache AGE | Extra datastore; licence considerations | Server | [planned], only if needed |
| Quantum, robotics, cognitive, simulation | none chosen | | | No validated use case | | [experimental] / research, no implementation |

Rule: never two systems controlling one workflow lifecycle. Temporal replaces `DbWorkflowEngine` behind `WorkflowEngine`; both are never active for the same task kind.

## 5. Security audit

| Control | Status | Basis |
|---|---|---|
| Passwords Argon2id; constant-time login; login throttling | implemented | CONTRACT section 5 |
| httpOnly cookies, SameSite=Lax, double-submit CSRF; refresh rotation with reuse detection | implemented | |
| Per-request permission resolution; unknown tools/actions denied by default | implemented | Model is never the permission authority |
| Provider keys Fernet-encrypted, never returned or logged | implemented | |
| `base_url` validation (blocks link-local and metadata ranges) | implemented | SSRF mitigation; LAN and localhost allowed by design |
| Injection scanner; untrusted content wrapped as data | implemented | Rule-based; bypasses are possible. Defence in depth, not a guarantee |
| Memory poisoning guard, quarantine | implemented | Unverified model/tool output never gets high trust |
| Tamper-evident audit hash chain | implemented | Detects modification; does not prevent privileged DB access |
| STOP switch, approvals, budgets | implemented | |
| Upload hardening (magic bytes, nosniff, outside web root) | implemented | |
| Rate limiting, MFA, SSO, secrets manager | planned | Gap: no rate limits beyond login |

References: OWASP Top 10 for LLM Applications (https://genai.owasp.org/llm-top-10/), OWASP ASVS (https://owasp.org/www-project-application-security-verification-standard/).

## 6. Governance (NIST)

Aurora's controls are mapped to the NIST AI Risk Management Framework 1.0 (https://www.nist.gov/itl/ai-risk-management-framework; document NIST AI 100-1, https://doi.org/10.6028/NIST.AI.100-1) and the Generative AI Profile (NIST AI 600-1, https://doi.org/10.6028/NIST.AI.600-1). This is an alignment sketch, not a certification or conformity claim.

| Function | Aurora mechanism today | Gap |
|---|---|---|
| GOVERN | RBAC, policies, approvals, audit chain, honesty rule | No formal risk owner or review cadence defined |
| MAP | Module maturity registry (`/system/modules`), data-flow and sensitivity placement in compute | No documented per-use-case impact assessment |
| MEASURE | Usage, latency and error metrics, task stats, module `evaluate()` seam | No eval suite for model quality or safety yet; Phase 1 registers no intelligence modules |
| MANAGE | STOP switch, budgets, circuit breakers, quarantine, provider fallback | No incident-response runbook; no red-team process |

GenAI-profile risks and current handling: confabulation (fallback labelled simulated; model output is not trusted memory), information security and prompt injection (scanner, untrusted-data delimiting), data privacy (confidential data stays local; cloud off by default), human-AI configuration (approvals for risky actions), value chain and third-party components (replaceable adapters, pinned lockfile). Evaluation of dangerous-capability and content-safety risks is **not done**.

## 6a. Cost and complexity summary

Phase 1 runs with no paid infrastructure (SQLite, in-process runner, local fallback). Real inference costs either local compute (a 16 GB CPU/Metal machine limits models to small quantised ones) or per-token external fees under budget limits. Production adds Postgres (and later Temporal, MLflow) with real operational cost. Complexity is held down by a single sync stack and by deferring Temporal, LangGraph and Neo4j until a Phase 1 limit is shown.

## 7. Risks and open items

1. Postgres/pgvector, Docker and Alembic migrations are untested locally; promote to implemented only after verification.
2. Hashed n-gram embeddings give weak semantic retrieval; a real embedding model is needed before retrieval claims.
3. Threaded task runner is single-node; durability across crashes is limited to checkpoint plus `recover()`.
4. In-process metrics reset on restart; no distributed tracing.
5. No quality or safety evaluation suite for model outputs.
6. Advanced modules have no design validation; treat as research.
