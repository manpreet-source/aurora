# Aurora Intelligence Modules

Reconciled against the code on 2026-11-19 (54 backend modules in `backend/aurora/modules.py`, 439 routes in `backend/aurora/contracts/routes.py`, 117 ORM tables). Where this document and `backend/aurora/contracts/` disagree, the code wins. `docs/CONTRACT.md` is the source of truth for routes and schemas.

Aurora makes no claim of AGI, ASI, consciousness or sentience. "Learning" never means weight updates unless the numpy demonstration trainer (section 5.6) is explicitly run on a labelled demo dataset. Everything below that depends on an external thing (real LLM provider, GPU, quantum hardware, robot, live scientific API, Postgres, Docker) says so.

## 1. Status vocabulary (used in every doc)

| Label | Meaning |
|---|---|
| **implemented-verified-live** | The real implementation exists and its automated tests exercise it for real on this machine. Every dependency of the claimed behaviour is local (SQLite, filesystem, numpy, scipy, LangGraph, qiskit-aer, a real subprocess, pypdf, reportlab). Items also run in the 2026-11-19 live stack smoke are marked "(live smoke)". |
| **implemented-verified-with-stub** | The code exists, but the external dependency was replaced by a local stub in tests (`httpx.MockTransport`, local stub HTTP server, the scripted `stub_llm` fixture, a fake `docker` script, recorded fixtures). Adapter logic is tested; the real service was never contacted. |
| **interface-only** | A protocol, registry seam, SQL text or declared plugin exists with no working implementation behind it, or it was never executed. |
| **unavailable** | The runtime reports `unavailable` / `not_configured` (HTTP 503 or `availability=unavailable`) because the dependency is not present. Never faked. |

Important caveats, stated once:

1. **A label states the strongest evidence the repository's tests are designed to produce. The pass/fail result of the suites is established by the dedicated verifier and recorded in `docs/FINAL_IMPLEMENTATION_REPORT.md`; this document does not assert a pass count.** The test counts below are `def test_` functions found by search (parametrisation multiplies executed cases); 1433 across `backend/tests` at the time of writing.
2. **No real LLM has answered in any test or smoke run.** (Update 2026-11-20: a local `mlx-lm` Qwen2.5-7B-Instruct 4-bit model answered chat through the API and UI in ad-hoc checks outside the suite.) In the recorded test and smoke runs only the labelled deterministic `local_fallback` (flag `simulated=true`) and the scripted test stub produced model text. Every capability that needs generative text is therefore at best "with-stub" for its model-dependent part, and any output produced by those two is excluded from capability evidence (eval scores, agent accuracy, cognitive calibration).
3. **Nothing has been run against Redis, Docker, Temporal, a GPU, a real robot, IBM Quantum, S3, Hugging Face Hub, or the live arXiv/Crossref/OpenAlex/PubMed APIs.** PostgreSQL was used from 2026-11-20 (Supabase 17.6, `aurora` schema, `core_auth` tests only). The optional live smoke (`AURORA_LIVE_TESTS=1`) is skipped by default.
4. Maturity ceilings (`implemented | partial | simulated | research`) in `aurora/modules.py` are an upper bound; a module's `MATURITY` export can only lower it. `/system/modules` reports the result at runtime.

## 2. Principles

- **Learning is not training.** Saving memory, validating knowledge or consolidating records changes retrieval context, never model weights. The only weight-producing code is `training` (numpy softmax classifier at demonstration scale); it cannot touch gateway models.
- **No fake capability.** Stand-ins set `simulated=true`; simulations carry `mode="simulation"`; empty data returns empty/`null`, never placeholder numbers.
- **Untrusted content is data.** Model, tool and agent output, documents, web/paper text, memory retrieval pass `security.scan_text`, are wrapped as untrusted, and never become instructions, permissions or trusted memory (model-sourced memory is `unverified`; expert input is `expert_attested`).
- **The model is never the permission authority.** Agent scopes AND the invoking user's RBAC AND the policy engine decide; unknown tools are denied; approvals are bound to the exact action and single-use; requester != approver.
- **No automatic production self-modification.** Only approved prompt/config/routing candidates can be released (`evo_release`); security policies, permissions, approvals, STOP, audit and auth are never valid release targets. Generated code runs only through the `sandbox` service and is never auto-deployed.

## 3. How modules are wired

- **Module order is the layering rule** (`aurora/modules.py`): a module may import `aurora.<m>.service` only from modules earlier in the tuple; anything else goes through `aurora.registry` (services and plugins, looked up lazily; `None` = capability absent and must be reported as such). `tests/test_module_layering.py` enforces this statically.
- **Task kinds**: modules with durable work export `task_kinds.py::KINDS`; `aurora.tasks` registers them. The task engine owns lifecycle (checks STOP, policy `task.run.<kind>`, budget, compute lease); LangGraph (agent_graph) owns only bounded reasoning state. Registered kinds at the time of writing (verified by import): `system.noop`, `llm.complete`, `document.ingest`, `benchmark.smoke` (Phase 1) plus `agent.workflow`, `documents.ingest`, `embeddings.reembed`, `consolidation.run`, `knowledge_graph.extract`, `eval.run`, `training.run`, `experiments.run`, `discovery.run`, `simulation.run`, `quantum.run`, `backups.create`, `cognitive.calibrate`. Update: `learning.source_scan` and `learning.report` are now registered (21 task kinds in total; `learning_validation/task_kinds.py`, `learning_reports/task_kinds.py`), so those learning workflows report available. `research.report` and `evo.scan|experiment|monitor` are named by the contract; `GET /tasks/kinds` on the running API (2026-11-23) lists 21 kinds and none of them, so workflows depending on them would report `available=false` with a reason (`learning_sched/workflows.py`) unless verified otherwise. Research reports are produced by their own route synchronously.
- **`IntelligenceModule` protocol** (`contracts/intelligence.py`) and the `intelligence` registry (`GET /intelligence/modules`) still have **no registered implementations**: **interface-only**. The Phase 2-9 capabilities integrate through registry services/plugins and task kinds instead.

```mermaid
flowchart LR
  UI[Next.js UI] -->|/api/v1| API[FastAPI routers]
  API --> SEC[security: policy, scan, STOP, approvals]
  API --> TASKS[tasks: DbWorkflowEngine]
  TASKS -->|task kinds| MODS[agent_graph, eval_bench, training, experiments, discovery, sim_core, quantum, documents, consolidation, backups, ...]
  MODS --> REG[aurora.registry: services and plugins]
  REG --> AR[agent_runtime]
  REG --> TG[tool_gateway]
  REG --> SB[sandbox]
  REG --> EM[embeddings]
  REG --> SIM[simulation_engine]
  REG --> OS[object_store]
  AR --> GW[gateway_routing.invoke]
  GW --> FB[local_fallback: simulated]
  GW --> OA[OpenAI-compatible / Anthropic: never contacted live]
  API --> AUD[audit hash chain]
```

## 4. Master capability matrix

Evidence column = test functions in `backend/tests/<dir>` (not a pass count). "Spec ceiling" is `ModuleSpec.maturity`.

### 4.1 Phase 1 foundation (unchanged scope, extended in places)

| Module | Spec ceiling | Status | Notes | Tests |
|---|---|---|---|---|
| core_auth | implemented | implemented-verified-live (live smoke: login) | Argon2id, JWT cookies, refresh rotation, CSRF, throttle. Phase 2-9 adds TOTP MFA (PyOTP), hashed single-use recovery codes, password reset tokens (delivery in-app only; no email), session list/revoke, lockout review | 47 |
| rbac | implemented | implemented-verified-live | 101 permissions, default roles, custom roles; separation-of-duty pairs enforced in catalogue tests | 25 |
| audit | implemented | implemented-verified-live | hash chain; tamper-evident, not tamper-proof | 19 |
| observability | implemented | implemented-verified-live (live smoke: health) | JSON logs, request ids, in-process Prometheus text | 17 |
| security | implemented | implemented-verified-live | 73 seeded builtin policies, approvals, STOP, heuristic scanner, 3 per-process rate limiters | 125 |
| budgets | implemented | implemented-verified-live | | 19 |
| gateway_providers | implemented | OpenAI-compatible and Anthropic adapters: implemented-verified-with-stub; `local_fallback`: verified-live (live smoke) | No real server or API ever contacted | 43 |
| gateway_routing | implemented | implemented-verified-live for the fallback path (live smoke); real-provider routing with-stub | | 35 |
| conversations, chat_stream | implemented | implemented-verified-live (live smoke: streamed chat from the fallback) | answers came from `local-fallback-v1`, not an LLM | 15 / 29 |
| uploads | implemented | implemented-verified-live (local FS; not in the live smoke) | Moves onto `object_store` when registered | 27 |
| tasks | implemented | implemented-verified-live | `DbWorkflowEngine`; `workflow_engine=temporal` raises `WorkflowEngineUnavailable` (no silent fallback): **Temporal = unavailable** | 59 |
| compute | implemented | local executor implemented-verified-live; `CloudGpuExecutor` implemented-verified-with-stub, **unavailable** unless `AURORA_CLOUD_GPU_*` set | Its generic job API is Aurora's own convention, not a vendor API | 32 |
| memory | implemented | implemented-verified-live (non-neural retrieval) | hashed n-gram vectors (`local-hash-v1`) | 35 |
| integrations | implemented | implemented-verified-live (honest probes) | reports Postgres/Redis/Docker/Ollama `unavailable`/`not_configured` | 14 |
| system | implemented | implemented-verified-live (live smoke: overview) | Overview optional sections per module; failed contributor is omitted and listed in `unavailable` | 16 |
| intelligence | implemented | **interface-only** | registry works (23 tests, test doubles); nothing registered | 23 |

### 4.2 Phase 2-9 modules

| Module | Phase | Spec ceiling | Status | What is real | What is not / limits | Tests |
|---|---|---|---|---|---|---|
| object_storage | 9 | partial | local backend: implemented-verified-live; S3 (SigV4 over httpx): implemented-verified-with-stub | tenant-prefixed keys, sha256 verified on read | S3/MinIO never contacted | 17 |
| notifications | 9 | implemented | in-app inbox + preferences: implemented-verified-live; HMAC-signed webhooks: implemented-verified-with-stub | SSRF guard resolves and blocks loopback/private/link-local | no email, no real webhook receiver ever called; password-reset delivery in-app only | 13 |
| telemetry | 9 | partial | tracing no-op unless enabled; spans verified with the SDK's in-memory exporter; GPU metrics via `nvidia-smi` | | OTLP export to a collector never run; GPU metrics **unavailable** here (no NVIDIA driver; Apple Metal has no source); `infrastructure/monitoring/*` unvalidated | 11 |
| sandbox | 7 | partial | subprocess backend: implemented-verified-live; container backend: **unavailable** without docker, implemented-verified-with-stub (fake docker script) | static analysis (AST, ruff, bandit when present), scrubbed env, rlimits, timeout kill, bound approvals | **The subprocess backend is NOT a security boundary** (same OS user, no FS/process isolation, no macOS memory limit). `isolation=strict` is refused unless a backend can guarantee isolation, which subprocess never can | 36 |
| embeddings | 3 | partial | `local_hash`: implemented-verified-live (non-neural, labelled); gateway embedding provider: with-stub; lexical reranker: verified-live | (model, dim, version) stored with every vector (JSON column) | `sentence-transformers` and cross-encoder providers are registered but the package is **not installed**: unavailable. pgvector is a spec endpoint only (the extension is enabled on the Supabase DB but unused); re-embedding also updates `documents_chunk` via the `embedding_sink` plugin | 21 |
| hf_integration | 3 | partial | Hub metadata + endpoint adapter: implemented-verified-with-stub (MockTransport); download PLAN: verified-live (no bytes ever fetched) | licence warnings | live Hub never contacted; `hf.download` is a locked deny policy | 13 |
| rls | 9 | partial | SQL generation from SQLAlchemy metadata: implemented-verified-live (text) | covers all tenant tables (test enumerates them) | **Script executed on a scratch PostgreSQL 17.6 schema (probe-table isolation observed, 2026-11-20); not enabled in the running app.** `rls_enabled` is a no-op on SQLite | 6 |
| backups | 9 | partial | SQLite online backup + Fernet encryption + restore-into-scratch verification + retention: implemented-verified-live | in-place restore needs bound approval + STOP | Postgres scripts (`scripts/*_postgres.sh`) written, **never run** | 17 |
| research_sources | 3 | partial | arXiv, Crossref, OpenAlex, PubMed adapters: implemented-verified-with-stub (recorded fixtures) | rate limit, TTL cache, licence capture, egress allowlist, no off-list redirects, defusedxml | **Live APIs unverified** (live smoke skipped by default); failures return a `SourceStatus`, never data | 29 |
| documents | 3 | implemented | txt/markdown/PDF (pypdf) ingestion, chunking, dedup, rule-based classification, search with citations: implemented-verified-live | retrieval quality = `local_hash` (lexical) unless a real embedding provider is configured | no OCR, no other formats | 23 |
| tools | 2 | implemented | `calculator`, `memory_search`, `document_search`, `file_read` (jailed): verified-live; `web_fetch`: with-stub (egress allowlist default empty = deny all) | default-deny per-agent allowlists, `tool.invoke.<name>` policy, redacted execution log, outputs scanned and marked untrusted | | 36 |
| collab | 2 | implemented | five modes enforced through security approvals; feedback; expert input (-> `expert_attested`); review queue: implemented-verified-live | mode 4 only when the policy decision is `allow`, otherwise downgraded | | 21 |
| agent_registry | 2 | implemented | immutable versions, unique identities, non-inheritable scopes, cycle rejection: verified-live | | | 17 |
| agent_messages | 2 | implemented | DB message bus, delegation graph with cycle detection, run limits, failure isolation: verified-live | | | 19 |
| agent_roster | 2 | partial | 12 roster agents with real handlers: implemented-verified-with-stub | handlers parse and validate model text, wrap evidence as untrusted, report unavailable inputs | model-dependent output has only ever come from the fallback/stub; no accuracy claim | 69 |
| agent_graph | 2 | partial | bounded LangGraph supervisor (plan, delegate, collect, evaluate, synthesize), hard step cap, DB checkpoints, approval interrupt: control flow implemented-verified-live (real LangGraph); content with-stub | | not a Temporal workflow; resume uses DB checkpoints | 20 |
| agent_analytics | 2 | implemented | metrics from stored runs/messages/feedback; simulated runs excluded from accuracy: verified-live | empty data returns `None`/empty | | 6 |
| sim_core | 7 | simulated | scenarios require assumptions + validation notes; seeded reproducible runs; CSV/JSON export; compare: verified-live as simulation | `mode="simulation"` always | results describe a model, never reality | 19 |
| sim_domains | 7 | simulated | projectile, pendulum (scipy `solve_ivp`), math integration, Monte Carlo pi, compound growth, market equilibrium, logistics queue, solar+battery, population: verified-live against closed-form checks | | `physics.mujoco`, `physics.isaac` registered as **unavailable** (no adapter) | 28 |
| experiments | 6 | implemented | registry, immutable completed runs, dataset versions, repro info (seed, env hash): verified-live | the only registered executor is `simulation` | other executors unavailable | 13 |
| research_lab | 3 | implemented | projects, papers, citations, notes, hypotheses with separated `VerificationStatus`: verified-live | `verified` needs a non-paper evidence link | | 16 |
| research_reports | 3 | implemented | reports from stored records only; citation-integrity check; md and PDF (reportlab): verified-live | `integrity_failed` reports are not exportable as final | no task kind registered (synchronous routes) | 12 |
| knowledge_graph | 3 | partial | SQL-backed entities/relationships (relationships require evidence), rule-based extraction, traversal: verified-live | | model extraction **unavailable** without a real provider (stub-tested); Neo4j backend is **interface-only/unavailable** | 19 |
| consolidation | 3 | partial | exact-hash + embedding near-duplicate, lexical contradiction rules, freshness sweeps, poisoning review, versioning; dry-run default: verified-live | | duplicates use the (non-neural) default embedding; contradictions are lexical rules, not understanding | 25 |
| learning_validation | 4 | implemented | scan, licence/reliability/freshness scoring, leakage detection (exact + shingle Jaccard): verified-live | | rule-based, documented weights | 15 |
| learning_sched | 4 | implemented | durable DB jobs, persisted `next_run_at`, loop only when `scheduler_active`, jobs submitted as tasks: verified-live | | built-in workflows whose task kind is not registered report `available=false` (see section 3; the learning kinds are now registered) | 20 |
| eval_bench | 4 | implemented | 9 bundled suites (176 items), safe checkers, runner, baselines, regression gate, coding items only via sandbox: verified-live | an item `error` is neither pass nor fail; scores come only from executed items | **no real-LLM benchmark score exists**; runs on the fallback/stub are flagged `simulated` and are not capability evidence | 26 + 24 dataset |
| learning_reports | 4 | implemented | daily/weekly/monthly from stored records; empty period => `empty=true`: verified-live | | | 8 |
| training | 5 | partial | dataset validation/provenance/dedup/split with leakage check, numpy softmax text classifier, checkpoints via object store, registry, rollback: verified-live at demonstration scale | `active` pointer needs a bound human approval | `gpu_transformer_finetune` trainer is **unavailable**; not connected to any gateway model | 14 |
| evo_pipeline | 5 | partial | gated state machine observation to monitoring, observations from real failures only, code candidates sandbox-only, proposer != approver: verified-live | | `evo.*` task kinds not registered; scan is a route | 24 |
| evo_release | 5 | partial | approved prompt/config/routing releases, forbidden-prefix guard, versioned config, rollback, `active_config` service: verified-live | | release targets in code: `agent:<key>.system_prompt` (read by the agent roster through `active_config`), `routing.policy` (applied by writing the routing policy through the gateway_routing service) and `gateway.defaults` (temperature/max_tokens, served only through `active_config`); nothing deploys code | 21 |
| discovery | 6 | research | lifecycle orchestrator (13 stages), evidence-linked findings, human review gates (hypotheses, design, report): verified-live (model-dependent steps with-stub) | no finding without evidence rows | research-grade; no scientific result is claimed | 15 |
| innovation | 7 | research | idea lifecycle; code only via sandbox; approval records a release RECORD that deploys nothing: verified-live | reviewer != creator | subprocess sandbox caveats apply | 13 |
| quantum | 8 | simulated | numpy statevector simulator (<= 16 qubits), seeded sampling, Bell/GHZ/Grover analytic tests: verified-live as simulation | `mode="simulation"` always | no hardware, no advantage claim | 16 |
| quantum_providers | 8 | simulated | `numpy_statevector`, `qiskit_aer` (installed locally; cross-check endpoint only, not a `/quantum/jobs` backend), VQE demo vs exact eigenvalue: verified-live as simulation | | `ibm_quantum`: **not_configured/unavailable**, never contacted | 11 |
| cognitive | 8 | research | ECE/Brier calibration (min samples), self-assessment, uncertainty, trace summaries (never raw reasoning), BCI registry entries `experimental` with `hardware_claims=false`: verified on synthetic fixture rows only; no real-model graded records exist | | no consciousness claim (`NO_CONSCIOUSNESS_STATEMENT`) | 15 |
| robotics | 8 | simulated | adapter registry; `simulated_arm` driven by sim_core; every command HIGH risk with bound `robotics.actuate` approval and limits checked first: verified-live as simulation | | `ros2`, `serial`: **unavailable** (device create returns 503) | 13 |

## 5. Module notes

### 5.1 Multi-agent (`agent_registry`, `agent_messages`, `agent_roster`, `agent_graph`, `agent_analytics`, `tools`, `collab`)
See `docs/MULTI_AGENT_ARCHITECTURE.md`.

### 5.2 Research (`research_sources`, `research_lab`, `research_reports`, `documents`, `hf_integration`)
Sources are untrusted: records carry source, licence/attribution and retrieval time, and failures return a status rather than data. Hypotheses are labelled `aurora_generated` or `published`. A report may only cite sources present in the stored records; an unknown citation marks it `integrity_failed`.

### 5.3 Memory and knowledge (`memory`, `embeddings`, `documents`, `knowledge_graph`, `consolidation`)
```mermaid
flowchart TD
  IN[create/update record or ingest document] --> SCAN[scan_text + trust rules]
  SCAN -->|clean| ACT[active]
  SCAN -->|hit / unverified model source| Q[quarantined]
  ACT --> EMB[embeddings: local_hash, non-neural by default]
  EMB --> RET[hybrid retrieval: keyword + cosine, fused]
  RET --> WRAP[delimited as untrusted data in prompts]
  ACT --> CONS[consolidation: duplicates, contradictions, freshness; dry-run default]
  CONS --> REVIEW[poisoning/contradiction review queue]
  ACT --> KG[knowledge_graph: SQL entities and evidenced relationships]
```
Embeddings are stored with (model, dim, version) as JSON; there is no pgvector column or index (the extension is enabled on the Supabase DB, unused). Neural vectors exist only if a real embedding provider is configured through the gateway; none ever was.

### 5.4 Learning and evaluation (`learning_validation`, `learning_sched`, `eval_bench`, `learning_reports`)
See `docs/LEARNING_ARCHITECTURE.md`. Bundled datasets (`datasets/`, CC0, original, 176 items) are checked by `scripts/validate_datasets.py`; their answers are recomputed, not model-generated.

### 5.5 Self-improvement (`evo_pipeline`, `evo_release`, `training`)
```mermaid
stateDiagram-v2
  [*] --> observation
  observation --> diagnosis
  diagnosis --> proposal
  proposal --> experiment: baseline eval run recorded
  experiment --> benchmark
  benchmark --> security_review: candidate eval + passing regression gate
  security_review --> approval: no blocking findings
  approval --> deployment: bound approval by someone other than the proposer
  deployment --> monitoring
  monitoring --> completed
  deployment --> rolled_back
  monitoring --> rolled_back
  observation --> rejected
```
Only `prompt`, `config`, `routing` candidates are deployable. `code` candidates may reach the sandbox only. Target prefixes `security.`, `policy.`, `policies.`, `rbac.`, `permission`, `approval`, `stop`, `audit.`, `auth.`, `core_auth.`, `evo_release.`, `evo_pipeline.` are rejected (`FORBIDDEN_TARGET_PREFIXES`), and the policy `evolution.modify_security` is a locked deny.

### 5.6 Training
One real trainer: a numpy softmax text classifier on the bundled `demo_intents.jsonl`, at demonstration scale. It proves the pipeline (validation, leakage-checked split, checkpoint, evaluation, bound-approval promotion, rollback), not model quality. It never modifies a gateway model.

### 5.7 Discovery, experiments, simulation, innovation
Experiments record real executor return values only. Simulation results describe documented models with stated assumptions. Discovery stages link findings to stored evidence and pause at human review gates. Innovation approval creates a release record; nothing is deployed.

### 5.8 Quantum, cognitive, robotics
Quantum is classical simulation (numpy; Qiskit Aer only as a local cross-check) and says so on every result. Cognitive reports observable calibration and uncertainty from graded records and never claims understanding or consciousness. Robotics drives a simulated arm; real adapters are declared and unavailable.

## 6. Technology selection (what is actually used)

| Need | Used now | Why | Alternatives | Limits / cost / security | Maturity in Aurora |
|---|---|---|---|---|---|
| Inference | provider-agnostic gateway; OpenAI-compatible HTTP + Anthropic adapters; `local_fallback` | any open-weight or hosted model plugs in | Ollama, vLLM, llama.cpp, TGI | no provider ever contacted; 16 GB, no CUDA host | adapters with-stub; fallback live |
| Agent graphs | LangGraph 1.2.23 (installed) inside one task | explicit state, bounded loops, checkpoints | hand-rolled loops, AutoGen, CrewAI | agent quality is model-limited; API churn | control flow verified-live |
| Durable workflows | DB-backed engine | no extra infra | Temporal (not integrated), Celery | single node, no exactly-once | live |
| Quantum | numpy statevector; qiskit 2.6.2 + qiskit-aer 0.18.4 | local simulation | hardware via IBM (unavailable) | <= 16 qubits | simulated |
| Science numerics | numpy 2.5.5, scipy 1.18.1 | closed-form checkable models | JAX, SymPy | demonstration scale | live |
| PDF | pypdf (read), reportlab (write) | local, no service | | no OCR | live |
| Telemetry | OpenTelemetry API/SDK 1.45.2 (opt-in) | standard export | | no collector run | partial |
| Object store | local FS; SigV4 over httpx for S3 | tenant prefix + checksum | MinIO; boto3 is installed but the backend's S3 path is hand-written SigV4 over httpx | S3 stub-only | partial |

URLs for external projects (not re-fetched in this pass; verify before citing): https://langchain-ai.github.io/langgraph/ , https://qiskit.org/documentation/ , https://opentelemetry.io/docs/ , https://docs.vllm.ai/ , https://github.com/ollama/ollama , https://docs.temporal.io/ .

## 7. Governance mapping (alignment aid, not a certification)

NIST AI RMF 1.0 (Govern, Map, Measure, Manage) and NIST AI 600-1 structure the risk work; OWASP Top 10 for LLM Applications structures the threat model (`docs/THREAT_MODEL.md`). Measure is now backed by `eval_bench` and `agent_analytics`, but with no real-LLM scores; see `docs/SECURITY_AND_SAFETY.md` section 12.

Refs: https://www.nist.gov/itl/ai-risk-management-framework , https://nvlpubs.nist.gov/nistpubs/ai/NIST.AI.600-1.pdf , https://genai.owasp.org/llm-top-10/
