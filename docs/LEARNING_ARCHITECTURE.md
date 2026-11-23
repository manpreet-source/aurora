# Aurora Learning Architecture

Reconciled with the code on 2026-11-19 (modules `learning_validation`, `learning_sched`, `eval_bench`, `learning_reports`, `consolidation`, `training`, `evo_pipeline`, `evo_release`, `experiments`; datasets in `datasets/`). Where this document and `backend/aurora/contracts/` disagree, the code wins. Labels: **implemented-verified-live**, **implemented-verified-with-stub**, **interface-only**, **unavailable** (`docs/INTELLIGENCE_MODULES.md` section 1).

**What "learning" means in Aurora.** It is data curation, retrieval-context improvement, benchmarking and gated configuration change. It is **not** autonomous weight updating and not general intelligence. The only code that produces model weights is the numpy demonstration trainer (section 7), which operates on a tiny bundled dataset and is wired to no production model. No real LLM has ever answered here, so **no benchmark score for any real model exists**; benchmark runs so far used the labelled fallback or a scripted stub and are flagged `simulated`.

## 1. Principles

1. Learning is not training. Saving a memory record, accepting a validated candidate or consolidating records never changes weights.
2. Everything that enters knowledge is untrusted until validated: scan first, then licence/source/reliability/freshness scoring, then conflict check. Rejections carry reasons.
3. Scores come only from executed, checked items. An item that errored (model or sandbox unreachable) is `error`, neither a pass nor a fail. Fallback/stub output is flagged `simulated` and never counts as capability evidence.
4. No data leakage: train/validation/test splits and benchmark overlap are checked (exact hash + shingle Jaccard) before training and before accepting eval data.
5. Nothing changes production automatically. A candidate change must pass a regression gate and a bound human approval, by someone other than the proposer, and may only be prompt/config/routing level.
6. Everything is auditable, reversible (versioned config, rollback), budgeted and subject to STOP.

## 2. Pipeline overview

```mermaid
flowchart TD
  SRC[candidate knowledge: url, paper, document, upload, tool, model, user] --> VAL[learning_validation: scan, licence, scoring, conflicts]
  VAL -->|accepted| MEM[memory record: unverified unless source-verified]
  VAL -->|needs_review| REV[collab review queue]
  VAL -->|rejected, with reasons| X[kept as rejected candidate]
  MEM --> CONS[consolidation: duplicates, contradictions, freshness; dry-run default]
  SCHED[learning_sched: durable jobs] -->|submits tasks| TASKS[tasks engine]
  TASKS --> EVAL[eval_bench: run suites]
  EVAL --> BASE[baselines + regression gate]
  BASE --> EVO[evo_pipeline: gated state machine]
  EVO -->|prompt, config, routing + bound approval| REL[evo_release: staged release, rollback]
  EVO -->|code candidate| SBX[sandbox only: never deployed]
  DATA[training datasets: validated, leakage-checked splits] --> TRAIN[training: numpy trainer, demo scale]
  TRAIN --> REG[model registry: active pointer needs bound approval]
  RPT[learning_reports: daily, weekly, monthly from stored records] -.reads.-> VAL & EVAL & TASKS
```

## 3. Knowledge validation (`learning_validation`: implemented-verified-live, 15 test functions)

- Input `CandidateIn`: content (<= 20 000 chars), `source_type` in `url|paper|document|upload|tool|model|user`, source ref, licence, reliability, published date, topic.
- Steps: (1) `security.scan_text` on the content; (2) licence check against an allowlist (unknown licence rejected unless the policy allows it); (3) rule-based `ScoreBreakdown` (source weight, licence, reliability, freshness with a half-life) producing a total in 0..1 compared with `min_total_score` and a `review_band` (just-below candidates go to review instead of rejection); (4) conflict lookup against memory (evidence links, see consolidation); (5) retention per source type.
- Outcome `CandidateOut`: status, always-non-empty `reasons` for rejected/needs-review, scores, `memory_record_id` only when accepted (model-sourced stays `unverified`).
- Leakage control: `SplitIn` splits items 70/15/15 by default with a seed and optional `group_key` (near-copies stay together); `LeakageIn` reports exact and shingle-Jaccard overlap between partitions and against evaluation items.
- Limits: scoring weights and rules are documented heuristics, not a learned model; reliability is whatever the caller states for non-registered sources.

## 4. Consolidation (`consolidation`: implemented-verified-live, partial maturity, 25 test functions)

Exact normalised-hash and embedding-cosine near-duplicates (the default embedding is non-neural), lexical contradiction rules (negation, numeric mismatch, antonym list) with evidence links, freshness sweeps, a poisoning-review queue, record versioning. `consolidation.run` is **dry-run by default**; nothing mutates memory unless started with `dry_run=false` by a holder of the manage permission. `consolidation.purge` is a policy requiring approval. Contradiction detection is not semantic understanding.

## 5. Scheduler (`learning_sched`: implemented-verified-live, 20 test functions)

DB-backed jobs with cadence `manual | interval | daily | weekly | monthly`, UTC hour, weekday/day-of-month, per-job budget and failure policy. `next_run_at` is persisted, so the schedule resumes after restart. The loop runs only when `settings.scheduler_active` (default on except `env=test`; `AURORA_SCHEDULER_ENABLED`, `AURORA_SCHEDULER_TICK_SECONDS=30`). The scheduler never runs work itself: it submits tasks, so STOP, policy `task.run.<kind>`, budget and lease apply.

Built-in workflows (`GET /learning/workflows` shows live availability):

| Workflow | Task kind | Registered now? |
|---|---|---|
| daily.source_scan | `learning.source_scan` | **no module registers it: reported `available=false`** |
| daily/weekly/monthly.report | `learning.report` | **no: `available=false`** (reports are created synchronously via `POST /learning/reports`) |
| weekly.consolidation | `consolidation.run` (dry-run) | yes |
| monthly.benchmark | `eval.run` (needs `suite_keys`) | yes |

Plugins of kind `learning_workflow` can add workflows. A workflow whose task kind is not registered cannot execute: the list marks it unavailable and no result is invented (the exact failure recorded on a run of such a job comes from the scheduler's dispatch path, which this document did not exercise). Jobs execute with the creator's identity, so the creator must hold `tasks:create` and any permission the task kind itself requires.

## 6. Evaluation (`eval_bench`: implemented-verified-live, 26 + 24 dataset test functions)

- Bundled CC0 suites in `datasets/evaluation/` (version 1.0.0, 176 items): `math_arithmetic` (40), `math_algebra` (22), `reasoning_logic` (24), `reasoning_sequences` (18), `long_horizon_state` (16), `retrieval_qa` (20, fictional "Port Halden" corpus), `tool_use_scenarios` (12), `error_recovery` (14), `coding_python` (10). Answers are recomputed or constructed (safe AST evaluation, brute-forced puzzles, simulator replay, tool-trace validation against declared schemas), not model-generated; `scripts/validate_datasets.py` is the reference checker.
- Checkers: `exact`, `numeric`, `regex`, `contains`, `set_match`, `tool_trace`, `unit_tests`. Coding items run only through the sandbox (`sandbox.run.eval`); a missing/forged report is never counted as a pass.
- Runner: asks a model via `gateway_routing.invoke` or an agent via `agent_runtime`; records per-item verdicts `passed|failed|error|skipped`; `simulated` flagged from the provider label.
- Baselines (`POST /eval/baselines`) and comparison; the **regression gate** (`POST /eval/gate`) compares a candidate run with a baseline per suite, default `max_regression=0.02`, `require_same_versions=true`, verdict `pass|fail|inconclusive` (inconclusive when nothing comparable executed).
- Limits: suites are small and covered only by deterministic checks; they say nothing about open-ended quality; two `error_recovery` items are judged by a written rationale (`verify.type=reviewed`). Running them against the fallback measures the fallback, not an LLM.

## 7. Training (`training`: implemented-verified-live at demonstration scale, 14 test functions)

- Dataset registry with validation, provenance, dedup and a leakage-checked split; `training.run` task kind; checkpoints stored through `object_storage` (sha256-verified); model versions with stages and rollback.
- Trainers (plugin `trainer`): `numpy_softmax` (a real softmax text classifier on bundled `demo_intents.jsonl`; proves the pipeline, not model quality) and `gpu_transformer_finetune` (**unavailable**: no GPU/CUDA, no code path).
- Safety: a job refuses to start if splits leak; the registry `active` stage needs a bound, single-use human approval (`training.promote`, locked policy); the registry cannot reference or alter gateway models.
- Compute: no GPU on this machine (Apple M5, Metal only, no CUDA); a cloud GPU executor exists only as a configurable adapter tested against a local stub.

## 8. Self-improvement (`evo_pipeline` + `evo_release`: implemented-verified-live, partial maturity, 24 + 21 test functions)

```mermaid
stateDiagram-v2
  [*] --> observation
  observation --> diagnosis: at least one real observation linked
  diagnosis --> proposal: diagnosis text + candidate kind
  proposal --> experiment: baseline eval run recorded
  experiment --> benchmark: experiment run (sandbox run for code)
  benchmark --> security_review: candidate eval + passing regression gate
  security_review --> approval: no blocking findings
  approval --> deployment: bound approval, decider != proposer (via evo_release)
  deployment --> monitoring: release active
  monitoring --> completed
  deployment --> rolled_back
  monitoring --> rolled_back
  observation --> rejected
```

- Observations derive from **real** failed tasks, tool executions and low eval results (`POST /evolution/observations/scan`); nothing is fabricated.
- Candidate kinds: `prompt`, `config`, `routing` are deployable; `code` reaches the sandbox only and is never deployable (`DEPLOYABLE_KINDS`).
- Release (`evo_release`) needs a decided bound approval; versioned config with automatic/manual rollback; release targets in code are `agent:<key>.system_prompt` (read by the roster via the `active_config` service), `routing.policy` (applied by writing the routing policy through the gateway_routing service) and `gateway.defaults` (temperature/max_tokens, served only through `active_config`).
- Hard prohibition: `FORBIDDEN_TARGET_PREFIXES` (`security.`, `policy.`, `policies.`, `rbac.`, `permission`, `approval`, `stop`, `audit.`, `auth.`, `core_auth.`, `evo_release.`, `evo_pipeline.`) are rejected and tested; `evolution.modify_security` is a locked deny; `evolution:approve`/`release` are approver-only permissions that analysts and operators do not hold, and the proposer may not approve even as `admin` (service check).
- No automatic production self-modification exists. The `evo.*` task kinds named in the contract are not registered; the pipeline is driven by routes.

## 9. Reports (`learning_reports`: implemented-verified-live, 8 test functions)

Daily/weekly/monthly reports are built only from stored job, validation, eval and usage records, with record references per section and markdown export. An empty period returns `empty=true` with a plain statement; no placeholder numbers. A `learning.report_created` event is emitted for notifications.

## 10. Technology selection

| Choice | Why | Alternatives | Limits | Status |
|---|---|---|---|---|
| DB-backed scheduler + task engine | no extra infra, restart-safe `next_run_at` | Temporal schedules, cron, Celery beat | single node | live |
| Rule-based validation | deterministic, explainable | ML classifiers | false negatives, documented weights | live |
| numpy softmax trainer | verifiable, CPU-only | PyTorch/transformers fine-tuning (needs GPU) | toy scale | live (demo) |
| MLflow lineage | model/eval tracking | W&B, DVC | not integrated; local registry tables only | not integrated |
| Temporal | durable learning workflows | | **unavailable** | interface-only |

## 11. Governance and security

Permissions: `learning:review|manage|run`, `eval:run|manage`, `evolution:propose|review|approve|release|rollback`, `training:run|manage`; `evolution:propose` and `evolution:approve|release` never held together by a non-wildcard, non-admin role. Policies: `learning.*`, `eval.*`, `evolution.*`, `training.*` families, plus locked `training.promote`, `evolution.approve`, `evolution.release`, `evolution.modify_security`. NIST AI RMF alignment (Measure and Manage functions) is an intent, not a conformance claim: https://www.nist.gov/itl/ai-risk-management-framework .

## 12. Limitations

1. No real-LLM evaluation exists; any score on file is for the fallback/stub and flagged. 2. Eval suites are small and rule-checkable. 3. Validation and contradiction rules are heuristic. 4. Training is a demonstration. 5. Scheduler workflows `daily.source_scan` and `*.report` have no registered task kind. 6. Everything runs on one process and SQLite; no durable-workflow guarantees. 7. External sources feeding learning (arXiv etc.) are live-unverified.
