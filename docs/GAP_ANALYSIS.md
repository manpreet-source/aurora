# AURORA Gap Analysis

Regenerated 2026-11-19 from the CODE TREE and the verifier's own runs (supersedes every earlier version). Counts come from the code:
**54 backend modules** (`aurora.modules.MODULES`, all 54 `loaded` at startup), **117 ORM tables**, **439 contract routes** (218 mutating),
**101 RBAC permissions**, **21 registered task kinds**, **9 evaluation suites / 176 items** (`datasets/`), **18 navigation pages** plus
login, register, reset-password and notifications, and a separate admin app (`apps/admin`, 6 sections plus login). Everything ran on one Apple
M5 laptop (16 GB, no CUDA) on SQLite and local stubs. Verification numbers and commands are in `docs/FINAL_IMPLEMENTATION_REPORT.md` and
`BUILD_STATUS.md`; this file does not repeat them.

Aurora makes no AGI, ASI or consciousness claim. "Learning" never means weight updates except the numpy demonstration trainer.

## Status vocabulary (only these five are used)

| Status | Meaning |
|---|---|
| **Implemented-verified-live** | Real implementation; automated tests (and, where noted, the live stack smoke / Playwright) exercise it for real. Every dependency of the claimed behaviour is local (SQLite, filesystem, numpy, scipy, LangGraph, qiskit-aer, a real subprocess, pypdf, reportlab). |
| **Implemented-verified-with-stub** | Code exists; the external dependency (LLM provider, live scientific API, S3, HF Hub, docker, webhook receiver) was replaced by a local stub, mock transport, fake script or recorded fixture. Adapter logic is tested; the real service was never contacted. |
| **Interface-only** | A protocol, registry seam, SQL text or declared plugin exists with no working implementation behind it, or the code has never been executed. |
| **Unavailable** | The runtime reports `unavailable` / `not_configured` (HTTP 503 or `availability=unavailable`) because the dependency is absent. Never faked. |
| **Not started** | No code. |

Priority: **P0** blocks any production claim, **P1** needed for a deployable system, **P2** important quality/hardening, **P3** long-term research.
Phase = the master-plan phase in which the remaining item belongs (0-1 foundation, 2 multi-agent, 3 research/memory, 4 learning/evaluation,
5 self-evolution/training, 6 experiments/discovery, 7 simulation/innovation, 8 quantum/cognitive/robotics, 9 hardening/platform).

**The single biggest caveat:** no real LLM has ever answered anywhere in this repository. Every model-dependent behaviour was exercised
with the labelled deterministic `local-fallback-v1` (flag `simulated=true`) or the scripted `stub_llm` test fixture. Their outputs are
excluded from capability evidence. A label above "with-stub" for a model-dependent behaviour would be dishonest.

## 1. The 12 intelligence modules

| # | Module | Backing code | Status | Reason / evidence limit |
|---|---|---|---|---|
| 01 | AGI Research Core | gateway_providers, gateway_routing, chat_stream, conversations, memory, tasks, agent_graph, eval_bench | **Implemented-verified-with-stub** | Fallback path and routing live (smoke, e2e); OpenAI-compatible/Anthropic adapters tested only against mock transport and a local stub server. No benchmark score for any real model exists. |
| 02 | ASI Research Engine | experiments, research_lab, research_reports, discovery | **Implemented-verified-live** (registry, reports) / **-with-stub** (model-dependent discovery stages) | Registry/report plumbing only. No ASI capability exists or is claimed. Only the `simulation` experiment executor exists. |
| 03 | Self-Evolution | evo_pipeline, evo_release, training | **Implemented-verified-live** (gated pipeline, config-level releases, numpy demo trainer) | No real fine-tuning (GPU trainer **Unavailable**). Nothing modifies production automatically; code candidates reach the sandbox only. |
| 04 | Hybrid Intelligence | collab | **Implemented-verified-live** (5 modes, feedback, expert input, review queue) | Brain-computer interface: **Not started** (a registry entry marked `experimental`, `hardware_claims=false`). |
| 05 | Quantum | quantum, quantum_providers | **Implemented-verified-live** as simulation | numpy statevector (<= 16 qubits) and local Qiskit Aer only; hardware **Unavailable**; `mode="simulation"` on every result; no advantage claim. |
| 06 | Multi-Agent | agent_registry, agent_roster, agent_messages, agent_graph, agent_analytics, tools | **Implemented-verified-with-stub** | Control flow verified with real LangGraph; agent content only ever produced by fallback/stub. Open seam gaps in section 6. |
| 07 | Universal Memory | memory, embeddings, documents, knowledge_graph, consolidation | **Implemented-verified-live** (non-neural) | Retrieval is hashed n-gram (`local-hash-v1`), labelled non-neural. pgvector **Interface-only**; neural embeddings **Unavailable**; Neo4j **Interface-only / Unavailable**. |
| 08 | Scientific Discovery | research_sources, research_lab, discovery | **Implemented-verified-with-stub** | arXiv/Crossref/OpenAlex/PubMed tested on recorded fixtures; live APIs never contacted (live smoke skipped by default). No scientific result is claimed. |
| 09 | Reality Simulation | sim_core, sim_domains | **Implemented-verified-live** as simulation | Nine models checked against closed forms; they describe models, never reality. MuJoCo/Isaac **Unavailable**. |
| 10 | Autonomous Innovation | innovation, sandbox | **Implemented-verified-live** (subprocess sandbox) | Subprocess sandbox is NOT a security boundary. Container backend **Unavailable** (no docker; tested with a fake docker script only). Approval writes a release record; nothing deploys. |
| 11 | Cognitive Research | cognitive | **Implemented-verified-with-stub** | Calibration/self-assessment computed from graded records; only synthetic fixture rows exist, no real-model graded records. No consciousness claim. |
| 12 | Safety and Governance | security, rbac, audit, core_auth, rls, backups | **Implemented-verified-live** on SQLite | RLS is SQL text only (**Interface-only**, never run on Postgres). SSO, email delivery, MFA enforcement, KMS, malware scanning, external audit: **Not started**. |

### Remaining items per module

| Module | Remaining item | Status | Reason | Dependency | Priority | Phase |
|---|---|---|---|---|---|---|
| 01 | Run adapters against a real model; record latency, cost, quality | Unavailable | no provider key, no running Ollama/vLLM | a provider (key or local server) | P0 | 2 |
| 01 | Real benchmark baselines | Unavailable | needs a real model | real model | P0 | 4 |
| 02 | Additional experiment executors beyond `simulation` | Not started | no executor with real compute | GPU / sandbox container | P2 | 6 |
| 03 | Real fine-tuning (LoRA/SFT), MLflow tracking | Unavailable / Not started | no GPU; MLflow not adopted | GPU host, MLflow | P2 | 5 |
| 03 | `evo.scan/experiment/monitor` task kinds; evo_pipeline <-> eval_bench / evo_release seams | Not started (3 strict-xfail GAP tests) | wiring between modules not built | none | P1 | 5 |
| 04 | Brain-computer interface research adapter | Not started | no hardware; research direction | BCI hardware | P3 | 8 |
| 05 | Real quantum hardware (IBM adapter never contacts IBM) | Unavailable | no credentials / hardware | IBM Quantum account | P3 | 8 |
| 05 | Qiskit Aer crashes (SIGSEGV) when circuits are built in a third new thread on macOS arm64 + CPython 3.12 | Interface-only for threaded use | environment bug, pinned by a strict xfail | qiskit upstream | P2 | 8 |
| 06 | Planner output vs `parse_plan` schema mismatch; evaluation agent gets no `context.criteria`; workflow id is not an `agent_messages` run id (delegation graph 404); synthesize node re-plans; roster `simulated` flag; analytics source table | Implemented-verified-with-stub with 7 pinned GAPs | cross-module seams unfinished | agent_graph, agent_roster, agent_messages, agent_analytics owners | P1 | 2 |
| 06 | Agents with a real LLM | Unavailable | no provider | real model | P0 | 2 |
| 07 | pgvector storage + index; neural embedding provider | Interface-only / Unavailable | no Postgres, `sentence-transformers` not installed | Postgres+pgvector, model weights | P0 / P1 | 3 |
| 07 | Neo4j backend; model-based KG extraction | Interface-only / Unavailable | no Neo4j; no real LLM | Neo4j, LLM | P3 | 3 |
| 07 | `embeddings.reembed` has no `embedding_source` plugin per owning module (GAP) | Not started | seam missing in documents/memory | embeddings owner | P2 | 3 |
| 08 | Live arXiv/Crossref/OpenAlex/PubMed verification | Unavailable | egress to paid/external services forbidden in this run | network access, polite-pool email | P1 | 3 |
| 08 | Discovery: experiments adapter needs `experiments.service` functions; nested run results dropped (2 GAPs) | Not started | seam missing | discovery, experiments owners | P2 | 6 |
| 09 | MuJoCo / Isaac adapters; validation against real-world data | Unavailable / Not started | no engines, no datasets | MuJoCo, GPU | P3 | 7 |
| 10 | Container sandbox run for real; strict isolation guarantees | Unavailable | no docker | Docker host, hardened image | P0 (before running untrusted code in production) | 7 |
| 10 | `learning_reports` reads eval runs from a table/columns that do not match `eval_bench` (GAP) | Not started | seam mismatch | learning_reports owner | P2 | 4 |
| 11 | Calibration on real-model graded records | Unavailable | needs a real LLM with graded outputs | real model | P2 | 8 |
| 12 | Postgres RLS executed and tested; Postgres migrations parity | Interface-only | no Postgres | Postgres | P0 | 9 |
| 12 | SSO, email delivery, MFA enforcement, KMS/key rotation, malware scanning, audit anchoring, pen test | Not started | out of scope for this run | infra + external review | P1 | 9 |
| 12 | Layering debt: 37 pinned cross-module import sites of another module's `models`/internals instead of its `service` (pinned in `tests/test_module_layering.py::KNOWN_DEBT`); 15 tables with shortened prefixes (`kg_*`, `tool_*`, ...) | Implemented (debt) | read-only cross-module reads | refactor + migration | P2 | 9 |

## 2. The 18 navigation pages (`apps/web/app/(app)/`)

All 18 render in Chromium against the local backend with no console error, one `h1`, no horizontal scroll at 375/768/1440 px, and pass
axe (WCAG 2.0/2.1/2.2 A+AA + best-practice tags) in normal and reduced-motion modes (see the report for counts). Data shown comes from real
stored records or an explicit empty/unavailable state; nothing is mocked in the UI.

| # | Page | Status | Reason / dependency | Remaining | Priority |
|---|---|---|---|---|---|
| 1 | overview | Implemented-verified-live | live smoke + e2e + axe | none | - |
| 2 | chat (Intelligence Chat) | Implemented-verified-with-stub | streamed replies come from the labelled local fallback | real model run | P0 |
| 3 | agents (Agent Network) | Implemented-verified-with-stub | roster/workflows run on fallback/stub; workflow honestly ends `failed` without an invented answer | real model; GAPs in section 1 | P1 |
| 4 | research (Research Laboratory) | Implemented-verified-with-stub | sources use recorded fixtures; live APIs unverified | live sources | P1 |
| 5 | knowledge (Knowledge & Memory) | Implemented-verified-live | non-neural retrieval, labelled | neural embeddings, pgvector | P1 |
| 6 | learning (Continuous Learning) | Implemented-verified-live | jobs run through the task engine; scan/report kinds registered | real-model benchmarks | P2 |
| 7 | self-improvement | Implemented-verified-live | gated pipeline, approvals; no real-model baseline | `evo.*` kinds, GPU trainer | P1 |
| 8 | models (Model Centre) | Implemented-verified-with-stub | provider adapters never contacted a real service | real provider | P0 |
| 9 | experiments (Experiment Studio) | Implemented-verified-live | only the simulation executor | more executors | P2 |
| 10 | simulator (Reality Simulator) | Implemented-verified-live as simulation | models, not reality | validation vs real data | P3 |
| 11 | innovation (Innovation Lab) | Implemented-verified-live | subprocess sandbox only (not a boundary). Verifier fixed the owner-wildcard permission defect (`has()` ignored `*`) | container sandbox | P0 |
| 12 | quantum | Implemented-verified-live as simulation | no hardware | IBM account | P3 |
| 13 | cognitive | Implemented-verified-with-stub | synthetic fixture rows only | real graded records | P2 |
| 14 | robotics | Implemented-verified-live as simulation | simulated arm; `ros2`/`serial` **Unavailable** | real robot | P3 |
| 15 | security | Implemented-verified-live | policies, approvals, STOP | external review | P1 |
| 16 | analytics | Implemented-verified-live | usage dataset also needs `budgets:read` | none | - |
| 17 | task-history | Implemented-verified-live | | none | - |
| 18 | settings | Implemented-verified-live | tenant settings are stored, not applied by chat/memory/security | apply settings | P2 |

Extra routes: `notifications` (in-app inbox; webhooks with-stub), `login`, `register`, `reset-password` (token in-app only; no email). Admin app
(`apps/admin`: tenant, users, roles, settings, audit, backups): typecheck and build pass; its own Playwright specs are not part of `make e2e`.
Not verified: WebKit/Firefox, manual screen readers, any visual regression suite.

## 3. Platform areas

| Area | Status | Evidence / reason | Dependency | Remaining | Priority | Phase |
|---|---|---|---|---|---|---|
| Database (dev/test) | Implemented-verified-live | 117 tables on SQLite, WAL, `BEGIN IMMEDIATE` short sessions | none | none | - | 1 |
| Database (production) | Interface-only | models are Postgres-portable by convention; Postgres/pgvector never executed; Alembic baseline + one revision tested on SQLite only | Postgres | parity test run, real upgrade path, image runs `alembic upgrade` | P0 | 9 |
| Tenant isolation | Implemented-verified-live (application layer) | tenant-scoped sessions, per-route tests; RLS SQL generated | Postgres for RLS | execute RLS | P0 | 9 |
| Real AI | Unavailable | no key, no Ollama/vLLM | provider | connect and measure | P0 | 2 |
| Task execution | Implemented-verified-live | `DbWorkflowEngine` (threads + DB), 21 task kinds | none | Temporal **Unavailable** (explicit error, no fallback); no standalone worker; `evo.*` and `research.report` kinds unregistered | P1 | 9 |
| Storage | Implemented-verified-live (local) / -with-stub (S3) | tenant-prefixed keys + sha256 | S3/MinIO | live S3 | P2 | 9 |
| Observability | Implemented-verified-live (logs, health, in-process metrics) / -with-stub (OTel in-memory exporter) | no collector/Prometheus/Grafana run | collector stack | validate `infrastructure/monitoring/*` | P2 | 9 |
| Auth | Implemented-verified-live | Argon2id, JWT cookies, refresh rotation + reuse detection, CSRF, TOTP MFA, reset tokens | none | SSO, email delivery, MFA enforcement, JWT key rollover: **Not started** | P1 | 9 |
| RBAC / policy / approvals / STOP / audit | Implemented-verified-live | 101 permissions, 73 seeded policies, bound single-use approvals, hash-chained audit. Verifier fixed a STOP-cache race (see changelog) | none | none | - | 1 |
| Rate limiting | Implemented-verified-live (per process) | login, scan, evaluate, research sources only | Redis for shared state | extend and share | P2 | 9 |
| Backups | Implemented-verified-live (SQLite) | online backup, Fernet encryption, restore-to-scratch | Postgres for PG scripts | Postgres scripts **never run**; no DR drill | P1 | 9 |
| Docker / compose / images | Unavailable | never built (no docker). Known by reading: backend image lacks extras and repo-root `datasets/`, runs no migrations | Docker | build and run | P1 | 9 |
| CI/CD | Not started (workflow file exists, never executed) | no hosted CI | CI host | run ruff, bandit, pytest, tsc, vitest, build, Playwright | P1 | 9 |
| Static analysis | Implemented | ruff clean (`backend`), bandit Medium+/High clean, 32 Low findings remain (`make lint` bandit step exits 1), mypy 113 errors in 47 files (default settings, not a gate) | none | triage Low findings, add mypy gate | P2 | 9 |
| Datasets / benchmarks | Implemented-verified-live | 9 suites, 176 items, CC0, answers recomputed by `scripts/validate_datasets.py`; top-level `experiments/` dir absent by design (DB-backed) | none | real-model baselines | P2 | 4 |
| Load / soak / pen test / external audit | Not started | only 6 small in-process timing tests | tooling, reviewers | run | P2 | 9 |
| Hardware (GPU/vLLM) | Unavailable | Apple Metal only; `nvidia-smi` absent | CUDA host | n/a | P2 | 5 |

## 4. Integrations

| Integration | Status | Note |
|---|---|---|
| SQLite (file + in-memory) | Implemented-verified-live | dev/test only; in-memory + background threads is a documented flake source (section 7) |
| PostgreSQL / pgvector / RLS | Interface-only | never executed; **P0** |
| Redis | Not started | provisioned in compose only; no code uses it |
| Docker / container sandbox | Unavailable | fake-docker-script tests only |
| Temporal | Unavailable | `AURORA_WORKFLOW_ENGINE=temporal` raises `WorkflowEngineUnavailable` |
| OpenAI-compatible (vLLM, Ollama `/v1`, LM Studio, OpenAI) | Implemented-verified-with-stub | never contacted |
| Anthropic | Implemented-verified-with-stub | never contacted (no key) |
| Local fallback provider | Implemented-verified-live | deterministic, not an LLM, `simulated=true` |
| Hugging Face Hub (metadata, endpoint adapter, download plan) | Implemented-verified-with-stub | no bytes ever downloaded |
| arXiv, Crossref, OpenAlex, PubMed | Implemented-verified-with-stub | recorded fixtures; live unverified |
| S3-compatible object store | Implemented-verified-with-stub | hand-written SigV4 over httpx |
| Webhooks (HMAC-signed, SSRF-guarded) | Implemented-verified-with-stub | no real receiver |
| OpenTelemetry / Prometheus / Grafana | Implemented-verified-with-stub (in-memory exporter) / Unavailable (collector, Grafana) | |
| Qiskit Aer (local) | Implemented-verified-live | segfault caveat in section 1 |
| IBM Quantum | Unavailable | reports `not_configured` |
| ROS 2 / serial robot adapters | Unavailable | device create returns 503 |
| MuJoCo / Isaac | Unavailable | |
| sentence-transformers / cross-encoder | Unavailable | package not installed |
| Neo4j, MLflow | Not started | interface (Neo4j) / not adopted (MLflow) |
| NVIDIA GPU metrics | Unavailable | no driver |
| SSO / email delivery | Not started | |

## 5. Known open findings pinned by strict-xfail tests (24 xfail + 2 skip in the backend suite)

Each is a test that currently fails by design and will flip loudly when fixed: SEC-05 (evo_release default proposal reader calls a
missing function), SEC-06 (forbidden-prefix guard misses bare security names; 7 parametrised cases), 14 cross-module GAPs (multi-agent seams x6,
SQLite workflow-session lock x1, evolution seams x3, learning_reports x1, discovery x2, embeddings x1), 1 notification-handler-in-write-transaction SQLite GAP,
1 Qiskit threading environment bug (these 16 GAP rows include the notification and Qiskit ones). The 2 skips are the optional live-API smoke
(`AURORA_LIVE_TESTS=1`) and a "pypdf installed" guard. This pass closed 8 earlier findings: 5 strict-xfail tests whose gaps their owners had already fixed were unmarked
(HF token host, `agent_directory` wiring x2, learning workflows x2) and the verifier fixed SEC-04, SEC-07 and SEC-08 (see the changelog).

## 6. Production readiness

**Not ready.** Required before any production claim: a Postgres + pgvector parity run, a real-provider run with recorded results, secrets
management and rotation, TLS and network isolation, a container sandbox actually run, monitoring, backup/restore drill, CI, a human
security review and explicit approval. None of these were possible or done here.

## 7. How this file was produced

Counts and statuses were read from `aurora/modules.py`, `aurora/contracts/routes.py`, the task-kind registry (`aurora.tasks.kinds.list_kinds`
on a booted app), `apps/web/app/(app)`, `datasets/`, the junit file of the final full run and the Playwright/axe/smoke logs of this pass.
When this file and `backend/aurora/contracts/` disagree, the code wins.

## Update 2026-11-20

Postgres: Alembic `0001`-`0003` now applied to Supabase PostgreSQL 17.6 in an isolated `aurora` schema (118 tables; `public` untouched); RLS execution, the suite on Postgres and pgvector remain open (P0). A local `mlx-lm` model answered through the gateway (API-verified), so "real LLM never answered" no longer holds for the local path; OpenRouter chat awaits a second approver. SEC-05 and SEC-06 are fixed (16 xfail remain). See FINAL_IMPLEMENTATION_REPORT.md, section "Update 2026-11-20".

RLS: the generated script (114 policies) was executed on real PostgreSQL 17.6 in a scratch schema and tenant isolation, fail-closed and cross-tenant INSERT rejection were observed on a probe table. Still open: the rest of the suite on Postgres (only `tests/core_auth` ran there), RLS enabled in the running app, pgvector.

Later 2026-11-20: mypy 0 errors; 13 of the 15 strict-xfail gaps fixed (2 remain: SQLite write lock across a model call, qiskit-aer segfault on macOS arm64). A known flaky test class remains (in-memory SQLite savepoint race between the task dispatcher and the test thread). pgvector 0.8.2 is enabled in the Supabase `extensions` schema but no AURORA code uses vector columns yet.
