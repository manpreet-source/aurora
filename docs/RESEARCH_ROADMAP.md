# Aurora Research Roadmap

Reconciled with the code on 2026-11-19. This is a roadmap and an honest status ledger, not a promise. Labels: **implemented-verified-live**, **implemented-verified-with-stub**, **interface-only**, **unavailable** (`docs/INTELLIGENCE_MODULES.md` section 1). Where this document and `backend/aurora/contracts/` disagree, the code wins.

Aurora is a research and engineering platform. It makes no claim of AGI, ASI, consciousness or sentience; its "research" modules are instruments for recording, simulating, evaluating and reviewing, with every result tied to stored evidence. No research result is claimed anywhere in this repository.

## 1. Principles

1. Honesty before ambition: a capability is only labelled as far as it was exercised. Stand-ins are labelled `simulated`; models of the world are labelled `simulation`.
2. Evidence over assertion: findings, reports and hypotheses link to stored records; a discovery cannot be concluded without evidence rows; `verified` requires evidence other than a paper.
3. Humans review: review gates and bound approvals sit at hypotheses, design, report, release and self-improvement steps.
4. Reproducibility: seeds, environment hash, dataset versions and immutable completed runs.
5. Safety before autonomy: STOP, budgets, sandbox, separation of duties; nothing deploys code automatically; nothing self-modifies production.
6. No research theatre: no placeholder charts, scores or activity; empty means empty.

## 2. Phase ledger (original master plan vs reality)

```mermaid
flowchart LR
  P0[0 audit, contract] --> P1[1 foundation] --> P2[2 agents, tools, collab] --> P3[3 research, knowledge] --> P4[4 learning, evaluation] --> P5[5 training, self-improvement]
  P5 --> P6[6 experiments, discovery] --> P7[7 simulation, innovation, sandbox] --> P8[8 quantum, cognitive, robotics] --> P9[9 platform hardening]
```

| Phase | Scope delivered in code | Status | What blocks "done" for real |
|---|---|---|---|
| 0 | Audit, vision, contract | implemented (docs) | n/a |
| 1 | Auth, RBAC, audit, security gate, gateway, chat, tasks, memory, UI | verified-live on SQLite (live smoke 2026-11-19); providers verified-with-stub | no real LLM, no Postgres |
| 2 | tools, collab, agent registry/messages/roster/graph/analytics | agents with-stub; registry/bus/collab verified-live | no real LLM; Temporal unavailable |
| 3 | research sources, research lab/reports, documents, embeddings, HF, knowledge graph, consolidation | sources with-stub (live unverified); lab/reports/documents/graph/consolidation verified-live; neural embeddings unavailable | live APIs unexercised; no neural embeddings; Neo4j unavailable |
| 4 | learning validation, scheduler, eval_bench, learning reports | verified-live; two built-in workflows lack a registered task kind | no real-LLM benchmark scores |
| 5 | training, evo_pipeline, evo_release | verified-live at demo scale | no GPU; no real fine-tuning; no real-model evidence for the regression gate |
| 6 | experiments, discovery | verified-live (research maturity) | only the `simulation` executor; no scientific result |
| 7 | sim_core, sim_domains, sandbox, innovation | simulation verified-live against closed forms; sandbox subprocess live but not a boundary; container unavailable | no docker; MuJoCo/Isaac unavailable |
| 8 | quantum, quantum_providers, cognitive, robotics | simulation only; IBM `not_configured`; real robots unavailable | no hardware, no advantage claim |
| 9 | object_storage, notifications, telemetry, rls, backups, MFA/reset, admin console | local paths verified-live; S3/webhooks with-stub; RLS and Postgres scripts never executed; OTel collector never run | Postgres, Redis, Docker, CI never run |

## 3. Technology selection (research-relevant)

| Technology | Use | Status | Why / alternatives / limits |
|---|---|---|---|
| LangGraph 1.2.23 | bounded supervisor graph | live | explicit state, checkpoints; alternatives hand-rolled, AutoGen; agent quality is model-limited |
| numpy / scipy | simulation kernels, trainer, stats | live | checkable; alternatives JAX/SymPy; demonstration scale |
| Qiskit 2.6.2 + Aer 0.18.4 | cross-check for the numpy statevector simulator, VQE demo | live (local simulator) | IBM hardware adapter `not_configured`; https://docs.quantum.ibm.com |
| MuJoCo / Isaac | rigid-body physics | **unavailable** (declared, no adapter) | https://mujoco.readthedocs.io |
| arXiv / Crossref / OpenAlex / PubMed | literature | with-stub; live unverified | rate limits, licences; https://info.arxiv.org/help/api/ , https://api.crossref.org , https://docs.openalex.org , https://www.ncbi.nlm.nih.gov/books/NBK25501/ |
| pgvector | vector search | interface-only | needs Postgres |
| MLflow, Neo4j | tracking, graph | not integrated | adopt only on demonstrated need |
| Temporal | durable workflows | unavailable | adapter not written |

URLs not re-fetched in this pass; verify before citing.

## 4. Capability ledger and open research questions

| Module | Honest current state | Next direction | Experimental risk |
|---|---|---|---|
| Multi-agent | 12 roster agents, bounded supervisor, limits, review; runs only on fallback/stub | connect a real model; measure single-agent vs supervisor on `eval_bench` | coordination gains unproven; prompt injection across agents |
| Research | literature adapters with fixtures; project/paper/hypothesis records; evidence-only reports | one gated live smoke per source; citation-integrity metrics | source bias, licence limits |
| Learning | validation, scheduler, consolidation, benchmarks, reports | real-model baselines; paraphrase-level leakage detection | eval overfitting, poisoning |
| Self-improvement | gated pipeline, config releases, rollback | real regression evidence; larger held-out suites | reward hacking, eval gaming, collusion between approvers |
| Experiments / discovery | immutable runs, lifecycle with review gates | more executors (each must report availability) | spurious significance; no domain result exists |
| Simulation | 9 documented models with closed-form checks | validated domain models, sensitivity analysis | model fidelity; "looks right" bias |
| Innovation | idea lifecycle, sandboxed prototypes, release records | container sandbox on a disposable host | unsafe generated code |
| Quantum | exact simulation to 16 qubits; Qiskit cross-check; VQE demo | optional IBM adapter behind explicit credentials | no practical advantage is claimed |
| Cognitive | calibration (ECE/Brier), self-assessment, uncertainty, trace summaries | collect graded records at volume; label-quality analysis | terminology must not imply consciousness; small samples |
| Robotics | simulated arm, approval-gated commands | real adapter only after hardware interlocks and an external safety review | safety; sim-to-real gap |
| Hybrid collaboration | five modes, feedback, expert input, review queue | measure review latency and agreement | automation bias |

## 5. Memory and retrieval roadmap

1. [implemented-verified-live] Memory records with provenance, trust, expiry, quarantine; hybrid non-neural retrieval; documents with citations; consolidation (dry-run default); SQL knowledge graph with evidenced relationships.
2. [unavailable] Neural embeddings: needs a real embedding provider (gateway) or `sentence-transformers` installed; re-embed task exists.
3. [interface-only] pgvector index and Postgres FTS.
4. [not done] Retrieval evaluation (recall@k on a held-out set) before changing defaults.

## 6. Governance and risk

Aligned (not certified) with the NIST AI RMF 1.0 and Generative AI Profile (https://www.nist.gov/itl/ai-risk-management-framework , https://doi.org/10.6028/NIST.AI.600-1) and the OWASP Top 10 for LLM Applications (https://owasp.org/www-project-top-10-for-large-language-model-applications/).

| RMF function | Practice | Status |
|---|---|---|
| Govern | honesty rule, contract change process, RBAC, separation of duties, audit chain, runbooks | implemented |
| Map | maturity and availability labels, threat model, known limitations | implemented |
| Measure | eval/analytics mechanisms from real records; no real-LLM scores; no bias/harm evaluation | partial |
| Manage | STOP, budgets, approvals, rollback, backups, incident runbook | implemented |

## 7. Cost and infrastructure posture

Runs CPU-only on one machine (SQLite, labelled fallback, optionally a local OpenAI-compatible endpoint). Production target (Postgres+pgvector, Redis, Temporal, GPU node) is `unavailable` until configured and has never been run. See `docs/COST_AND_INFRASTRUCTURE_PLAN.md`.

## 8. Remaining roadmap (ordered by value)

1. Connect one real model; baseline `eval_bench`; record real scores with run ids.
2. Run the stack in Docker with Postgres+pgvector; execute migrations, RLS and the whole suite on Postgres.
3. Run the optional live smoke (`AURORA_LIVE_TESTS=1`) against arXiv, Crossref, OpenAlex, PubMed; record the outcome.
4. Register the missing task kinds (`learning.source_scan`, `learning.report`, `evo.*`, `research.report`) or remove the workflows.
5. Container sandbox on a disposable host; review the guarantee report.
6. Neural embeddings and pgvector; retrieval evaluation.
7. Shared state (Redis) for rate limits, STOP, breaker; remove the single-process restriction.
8. Independent security review; red-team and bias/harm evaluation.
9. Only then consider GPU fine-tuning, Temporal, Neo4j, real robot adapters.

## 9. Exit criteria per phase (what "done" would mean)

- Phase 2: workflow survives restart (resume from checkpoint); step budget enforced; denied tool call audited; **and** a non-simulated run exists.
- Phase 3: a live source query succeeds (or is recorded unavailable); every default change backed by a retrieval eval.
- Phase 4: baseline scores from a real model with run ids; regression gate verified on real runs.
- Phase 5: no model promoted without an eval gate, bound approval and rollback path (mechanism exists; real-model evidence does not).
- Phases 6-8: results exist only as stored, reproducible records with stated assumptions.
- Phase 9: Postgres, Docker, CI executed; restore drill; pen test.

## 10. Reconciliation notes

Verified by import on 2026-11-19: 54 modules, 439 routes, 117 tables, 13 Phase 2-9 task kinds registered (plus 4 Phase 1 kinds), 101 permissions, 73 builtin policies. Not verified here: browser behaviour of the ten new web pages (see the verifier's report), live external APIs, Postgres.
