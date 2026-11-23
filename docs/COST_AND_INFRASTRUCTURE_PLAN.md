# Aurora Cost and Infrastructure Plan

Reconciled with the repository on 2026-11-19. Labels: **verified-live** (ran locally), **verified-with-stub**, **unverified** (written, never run), **unavailable** (`docs/INTELLIGENCE_MODULES.md` section 1).

**Honesty about the numbers.** No price in this document was fetched or measured in this pass. Dollar figures are order-of-magnitude planning estimates carried over from the earlier planning draft and must be re-checked against each provider's current price page before any budget decision. Nothing here is Aurora telemetry. Everything Aurora has actually run was on one Apple M5 laptop with SQLite at no marginal cost; no real LLM, GPU, Postgres, Redis, object store, collector or hosted service was used.

## 1. Baseline (audited, `docs/CONTRACT.md` section 1)

Apple M5, 10 cores, 16 GB RAM, Metal GPU only, no CUDA, 239 GB free disk. No Docker, Postgres, Redis, Ollama or vLLM installed. Default DB is SQLite. Consequence: local inference is limited to small quantised models; anything larger needs a remote OpenAI-compatible endpoint. Missing infrastructure is reported `unavailable`/`not_configured`, never faked.

## 2. Deployment tiers

| Tier | Purpose | Stack | Status |
|---|---|---|---|
| T0 Dev laptop | Develop, test | FastAPI + SQLite + Next.js (web, optional admin), deterministic labelled fallback (`simulated=true`), optional local Ollama | verified-live (Phase 1 smoke) |
| T1 Single node (CPU) | Small team / pilot | Compose: api, web, admin, PostgreSQL+pgvector, Redis (unused by code), reverse proxy, optional Ollama/llama.cpp | compose files exist, **unverified** (never built or run) |
| T2 Hybrid | Real workloads | T1 + remote GPU inference (vLLM, self-hosted or rented) via the OpenAI-compatible adapter; optional external providers; disposable container host for the sandbox | **unverified**; vLLM/GPU **unavailable** here |
| T3 Scaled | Multi-user production | Managed Postgres, Redis shared state, Temporal, vLLM pool, object storage, OTel stack | **unavailable**: Redis shared state, Temporal adapter and multi-process support do not exist in code |

```mermaid
flowchart LR
  U[Browser] --> W[Next.js :3000]
  OP[Operator] --> AD[Admin :3001]
  W -- /api/v1 rewrite --> A[FastAPI :8000 single process]
  AD --> A
  A --> DB[(SQLite dev / PostgreSQL prod, unverified)]
  A --> OBJ[(Local objects / S3-compatible, stub-tested)]
  A --> G[Model gateway]
  G --> L[Local: Ollama / llama.cpp]
  G --> V[Self-hosted vLLM GPU]
  G --> X[Optional external provider]
  A --> O[Metrics / logs / optional OTLP]
  A -. container backend .-> DK[Docker host for the sandbox: unavailable here]
```

## 3. Technology selection

Maturity here means the technology's general maturity; "Aurora status" is what was actually exercised.

| Component | Aurora status | Why | Alternatives | Limits / risks | Infra and cost (planning only) | Security | Complexity |
|---|---|---|---|---|---|---|---|
| FastAPI (sync) | verified-live | typed, OpenAPI, simple with SQLAlchemy sync | Django, Flask | threadpool concurrency ceiling; single process required (in-process STOP, breaker, limits) | free; ~0.5 CPU / 300 MB per worker | RBAC dependency-based | Low |
| PostgreSQL + pgvector | **unverified** | one transactional store plus vectors | Qdrant, Weaviate, Milvus | never run; pgvector has no code path; RLS never executed | managed ~$30-300/mo small to mid; self-host free | RLS interface-only | Medium |
| SQLite | verified-live | zero install | n/a | single writer | free | file permissions | Low |
| Object storage (local; S3-compatible) | local verified-live; S3 with-stub | blobs with sha256 and tenant prefix | MinIO, cloud S3 | S3 never contacted | local disk; MinIO container; cloud S3 per GB + requests | secrets `SecretStr`, never logged | Low |
| Backups | SQLite verified-live; Postgres scripts never run | restore-verified encrypted backups | pgBackRest, managed PITR | storage grows with retention (default keep last 7) | disk proportional to DB size x retention | Fernet key held separately | Low |
| LangGraph | verified-live | bounded agent graphs | hand-rolled loops | cost is model tokens; quality model-limited | library only | tool allowlists enforced by Aurora | Medium |
| Qiskit/Aer, numpy, scipy | verified-live | local simulation | Cirq, JAX | <= 16 qubits; demonstration scale | CPU only | none | Low |
| Sandbox (subprocess) | verified-live, not a boundary | no extra infra | containers, gVisor, Firecracker | host-user execution | none | **weak**; see security docs | Low |
| Sandbox (container) | **unavailable** (no docker) | real isolation | gVisor, Firecracker | needs docker, local image, review | a small VM or disposable host | `--network none --read-only --cap-drop ALL` etc. | Medium |
| Temporal | **unavailable** | durable workflows | Celery, Prefect | no adapter | self-host ~2-4 vCPU + DB; Temporal Cloud usage-priced | mTLS, namespaces | High |
| vLLM | **unavailable** | high-throughput serving | TGI, SGLang, llama.cpp | needs NVIDIA/AMD GPU | rental typically ~$0.5-4/h per GPU depending on class | isolate network | Medium |
| Cloud GPU executor | **unavailable** unless `AURORA_CLOUD_GPU_*` set; stub-tested | metered remote jobs | vendor SDKs | Aurora's own generic job API; not a vendor API; unused by task kinds | `AURORA_CLOUD_GPU_PRICE_PER_HOUR_USD` is required so spend can be metered | bearer key, no redirects | Medium |
| Ollama / llama.cpp | **unavailable** (not installed) | CPU/Metal local models | LM Studio | 16 GB RAM caps ~7-8B quantised; slow | free; 4-8 GB disk per model | bind to localhost | Low |
| Redis | **unavailable** (no code uses it) | would share rate limits, STOP, breaker | Postgres | provisioned only | ~$15-50/mo managed | auth + TLS | Low |
| OpenTelemetry + Prometheus/Grafana | SDK spans verified (in-memory exporter); collector/Prometheus/Grafana **unvalidated** | vendor-neutral observability | Datadog, Sentry | cardinality, PII scrubbing | self-host free; storage grows with retention | no secrets in spans (not audited) | Medium |
| MLflow, Neo4j | not integrated | tracking, graph | W&B, Postgres CTEs | decide on demonstrated need | small VM / Neo4j Aura | | Medium |

Reference docs (not re-fetched): FastAPI https://fastapi.tiangolo.com/ ; pgvector https://github.com/pgvector/pgvector ; vLLM https://docs.vllm.ai/ ; Ollama https://github.com/ollama/ollama ; Temporal https://docs.temporal.io/ ; LangGraph https://langchain-ai.github.io/langgraph/ ; OpenTelemetry https://opentelemetry.io/docs/ ; MLflow https://mlflow.org/docs/latest/ ; Next.js https://nextjs.org/docs .

## 4. Cost model

Cost drivers in order: (1) inference tokens, (2) GPU hours, (3) managed data services, (4) observability storage, (5) operations time.

| Scenario | Monthly estimate (planning only, unverified) | Notes |
|---|---|---|
| T0 dev | $0 | existing hardware |
| T1 CPU pilot, small local model | ~$20-80 VPS or $0 on owned hardware | 7B quantised on CPU: low tokens/s, few concurrent users |
| T2 with one rented GPU, 8 h/day | ~$100-800 | depends on GPU class; spot/serverless lowers idle cost |
| External provider only | usage-based: tokens x price | Aurora records real `gateway_usage` rows and enforces budgets; fallback and stub rows are `simulated` and cost 0 |

Inference cost: `cost = in_tokens*p_in + out_tokens*p_out` from configured model prices; **unpriced models count as $0, so reported cost understates real cost** until prices are entered. Token counts are provider-reported when available, otherwise estimated (~length/4). Self-hosted GPU: `GPU $/h x hours / tokens served`; utilisation dominates. Prices are configuration, never hardcoded truth.

### 4.1 What Phases 2-9 add to token consumption (derived upper bounds, not measurements)

Agents, evaluation, learning and discovery multiply model calls. All of them go through `gateway_routing.invoke`, so per-tenant budgets and STOP apply, and each module adds its own caps:

| Source | Bound from code | Implication |
|---|---|---|
| Single roster invocation | `AgentConfig.max_tokens` default 1024 (max 32 000), `max_steps` default 8 (max 50), `max_tool_calls` default 8 | completion tokens per invocation are bounded by steps x max_tokens |
| Supervisor workflow | `RunLimits` default 20 steps, 30 tool calls, depth 3, 200 messages, 300 s; at most 8 plan steps and 1 retry round; LangGraph recursion limit 40 | roughly 20 x 1024 = ~20 k completion tokens at defaults (plus prompt/evidence tokens, which can be larger) |
| Benchmark run | one completion per item (176 items across 9 suites) plus sandbox runs for the 10 coding items | a full-suite run costs about 176 calls per model/agent per run; the regression gate needs a baseline and a candidate run (2x) |
| Learning scheduler | per-job `JobBudget` and failure policy; default daily cadence 02:00 UTC | schedule only what you will pay for; jobs stop when STOP or budget blocks (recorded as skipped) |
| Discovery / innovation / evolution | stage-by-stage with human gates; evidence-linked | cost is bounded by the number of stages and by review pacing |
| Fallback/stub | $0 | not a cost, not evidence |

Controls: per-tenant budgets (hard/soft), routing to the cheapest adequate model, per-run limits, per-job budgets, `agents:run` (analysts and above) and `eval:run` (operators and above) permissions, STOP. No real per-run cost has been measured because no real model has been called.

### 4.2 Non-token costs

- **Storage:** uploads, objects, sandbox artifacts, checkpoints and backups all grow with use; backups default to keeping the last 7. Audit, usage and task event tables grow without partitioning or physical retention jobs.
- **Telemetry:** OTel off by default; enabling it adds exporter traffic and collector/storage cost.
- **Research APIs:** the four default sources are public and free to query within their rate limits; live behaviour is unverified. Setting `AURORA_RESEARCH_CONTACT_EMAIL` is optional (polite pool) and unset by default.
- **Hugging Face:** metadata only; Aurora never downloads weights, so no bandwidth cost.
- **Webhooks:** outbound HTTP only.

## 5. Capacity and scaling

- API: scale horizontally only after shared state exists. Today STOP cache, breaker, generation registry, metrics, rate limiters and the scheduler loop are per process, so **run exactly one API process**.
- SQLite is single-node and serialises writes; Postgres removes that but is unverified.
- Streaming holds a thread per open SSE connection in the sync stack; cap concurrency.
- Embeddings and vector search: JSON vectors with brute-force numpy cosine within a tenant scope (fine for thousands of records); pgvector is not implemented.
- Backups: SQLite online backup + verification implemented; Postgres PITR and restore drills not done.

## 6. Security and governance

Controls: httpOnly cookies, RBAC with default-deny tools, audit log, secrets via environment or encrypted storage only, untrusted content never instructions, the model never authorises actions. See `docs/SECURITY_AND_SAFETY.md`. Governance references (a framework for risk review, not a certification claim): NIST AI RMF 1.0 https://www.nist.gov/itl/ai-risk-management-framework ; NIST AI 600-1 https://nvlpubs.nist.gov/nistpubs/ai/NIST.AI.600-1.pdf .

## 7. Production-ready technology vs what Aurora exercised

- Production-ready technologies chosen: FastAPI, PostgreSQL+pgvector, Next.js, SSE, vLLM, Temporal, OpenTelemetry. **Aurora exercised only FastAPI, SQLite, Next.js, SSE and its own modules.**
- Experimental/research maturity inside Aurora: discovery, innovation, cognitive (research); quantum, simulation, robotics (simulated).
- Learning is not training: saving memory does not change model weights; the only training is a numpy demonstration.

## 8. Open items

1. Confirm real prices at procurement time; none were fetched. 2. Measure real tokens per agent workflow and per benchmark run once a real model exists. 3. Decide Postgres hosting and test on it. 4. Decide whether Redis shared state is worth building before scaling beyond one process. 5. Budget a disposable host for the container sandbox. 6. `AURORA_CLOUD_ENABLED` is declared in config but read by no code; the cloud executor is governed by `AURORA_CLOUD_GPU_*` and the compute limits instead.
