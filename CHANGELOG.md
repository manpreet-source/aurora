# Changelog

## Update 2026-12-14 (live demo, self-improvement, persistence), verified on GitHub Actions and through the public URL

### Added
- `live-demo` workflow: full stack (Postgres+pgvector, Redis, API, web, admin) plus a real CPU model (Ollama `qwen2.5:1.5b-instruct`, registered as a local provider) on a GitHub runner, public through a Cloudflare quick tunnel, fronted by the stable Vercel proxy `aur0ra.vercel.app`. The public smoke (`scripts/smoke.py`) passed against it, and login plus a streamed real-model chat were checked through the Vercel address.
- Auto-renew: each run starts its successor about 45 minutes before it ends (`workflow_dispatch` with the built-in token) and the successor repoints Vercel. The admin password is a fixed repo secret (`LIVE_ADMIN_PASSWORD`), so it survives renewals. The first renewal had NOT happened yet when this was written.
- Persistent knowledge: `scripts/learning_loop.py` appends every ingested document to `backend/data/knowledge.jsonl`; the runner snapshots it with the loop state and topics to the single-commit branch `knowledge` every 10 minutes and restores it (`--replay`) at the next start.
- Self-improvement loop (`learning_loop.py --eval-every N`): every N topics it runs one rotating `*-basic` eval suite through Aurora's own `/eval` API, keeps the score trend in the state file, and queues study topics at the front of the list when a suite scores below 0.6. It measures and grows the knowledge base only; weights and code are never changed.
- `SMOKE_AGENT_POLL_TRIES` (smoke_live.py): longer waits for the agent workflow and eval run when a real CPU model is configured; the "honest failure" check now means "failed without an invented answer" for real and stub models alike.

### Fixed
- Runner disk exhaustion when pulling the model (free disk step); provider registration retry; quick-tunnel retry when trycloudflare's API fails; wait for the new tunnel hostname to resolve before the public smoke.

### Limits (unchanged, stated plainly)
- A runner lives about 6 hours; the live site depends on renewals succeeding. The database is throwaway: only documents (via `knowledge`) come back, not users, chats or tasks.
- The 1.5B CPU model is slow and weak. "Self-improving" means measuring itself and adding knowledge, not changing model weights.
- The repository was made public on 2026-12-14 (history scanned: only fake test fixtures matched secret patterns; one committed test report with a local path was untracked). Tokens used for this were pasted in chat and must be revoked.

## Unreleased (2026-11-20 to 2026-11-21), verified locally, not deployed

Sources: `docs/FINAL_IMPLEMENTATION_REPORT.md` (sections "Update 2026-11-20", "Postgres verification and final suite", "Gap closure and final checks", "Update 2026-11-21") and the appended update in `docs/GAP_ANALYSIS.md`.

### Added
- `AURORA_DATABASE_SCHEMA` setting pins `search_path` (plus `extensions`) for the app and Alembic. Alembic `0001`-`0003` applied to Supabase PostgreSQL 17.6 in an isolated `aurora` schema (118 tables); the other app's 32 `public` tables were not modified. API login against it returned 200. Rollback: `DROP SCHEMA aurora CASCADE`.
- Opt-in `AURORA_TEST_PG_URL` test mode in `tests/conftest.py`; `tests/core_auth` (48 tests) passed on Postgres. The rest of the suite was not run there.
- RLS script (114 tables, 114 policies) executed on real PostgreSQL in a scratch schema; probe-table isolation, fail-closed and cross-tenant INSERT rejection observed. RLS is not enabled in the running app; creating the non-bypass role on the live database was not approved.
- `AURORA_DATABASE_SYSTEM_URL`: optional privileged engine (BYPASSRLS role) for work with no tenant yet (auth, task dispatcher, learning scheduler). Unset = unchanged behaviour. Not exercised against the live database.
- Documents `embedding_sink` plugin: re-embedding now updates `documents_chunk.embedding/provider/model/dim/version` (previously only `embeddings_vector`, so document search could return nothing after a provider switch).
- `aurora/eval_bench/service.py` (default eval adapter for evo_pipeline); `sim_core/service.py` facade.
- Local `mlx-lm` model (Qwen2.5-7B-Instruct 4-bit) registered as a provider and answered chat via API and the chat page. OpenRouter provider registered (live test healthy); chat through it needs a second-human approval and was not exercised.
- pgvector 0.8.2 enabled in the Supabase `extensions` schema; no code uses vector columns yet.

### Fixed
- SEC-05 (`evo_release` default proposal reader raised 500) and SEC-06 (forbidden-target guard missed bare names such as `security`).
- 13 of 15 strict-xfail gaps: multi-agent planner format, evaluation criteria, workflow id == agent run id, synthesis without re-planning, `simulated` flag on runs, analytics from real invocations, evo_pipeline eval adapter, pipeline stage following release/rollback, notification delivery after commit, discovery nested results, experiments `run_experiment_sync`, learning reports from real eval items, documents embedding source. Two layering violations those fixes introduced were corrected.
- mypy: 113 errors to 0 (458 files); `[[tool.mypy.overrides]]` relaxes only `import-untyped` for a short list of third-party packages.
- e2e test fixed (selector matched Next.js' own `role="alert"`; test email used the reserved `.invalid` TLD); that test passed on re-run.

### Still open
- 2 xfail gaps: SQLite write lock held across a model call; qiskit-aer segfault on macOS arm64 + CPython 3.12.
- Flaky `no such savepoint` class in in-memory SQLite tests (one failure on 2026-11-20, none in the 2026-11-21 run).
- Full suite on Postgres; RLS enabled in the running app; pgvector columns; Docker, Temporal, GPU, hosted CI, real quantum/robot hardware; no deployment; secrets pasted in chat must be rotated; OpenRouter spending limit.
- Registered task kinds include `learning.source_scan` and `learning.report` (21 task kinds); earlier statements that they are unregistered were wrong and are corrected in the docs.

## 0.2.0 (Phases 2-9 completed locally), verified 2026-11-19, not deployed

### Added (all on SQLite and local stubs; see `docs/GAP_ANALYSIS.md` for per-item status)
- Backend grew from 16 to **54 modules** (117 tables, 439 contract routes, 101 permissions, 21 task kinds): object_storage, notifications, telemetry, sandbox, embeddings,
  hf_integration, rls, backups, research_sources, documents, tools, collab, agent_registry, agent_messages, agent_roster (12 agents), agent_graph (bounded LangGraph supervisor),
  agent_analytics, sim_core, sim_domains (9 models), experiments, research_lab, research_reports, knowledge_graph, consolidation, learning_validation, learning_sched, eval_bench
  (9 suites, 176 items), learning_reports, training (numpy demonstration trainer), evo_pipeline, evo_release, discovery, innovation, quantum, quantum_providers, cognitive, robotics.
- Web: the ten former status pages (agents, research, learning, self-improvement, experiments, simulator, innovation, quantum, cognitive, robotics) are real pages with honest
  empty/unavailable states; `notifications` and `reset-password` routes; separate admin app (`apps/admin`, 6 sections plus login).
- Scripts and Makefile targets: `smoke-stack`, `smoke-live`, `e2e`, `a11y`, `ports-clean`, `verify`.

### Fixed in the final verification pass
Backend (application code):
- `sim_core` task handler self-deadlocked on SQLite by calling `emit.progress` inside `emit.session()`; async simulation runs stayed `queued`. Same pattern fixed in `quantum` (`quantum.run`) and `embeddings` (`embeddings.reembed`).
- STOP cache race (`security/service.py`): a state read that raced with engage/release could repopulate the 1 s cache with the stale "not stopped" state, so a task could be created just after STOP was engaged
  (seen once in `make smoke-stack`). A generation counter now prevents a racing read from caching; engage/release clear the cache. Regression test `tests/security/test_stop_cache_race.py`.
- Sandbox log reader followed symlinks planted by hostile code (SEC-04): now opens with `O_NOFOLLOW`.
- `untrusted()` in the agent roster did not neutralise the closing delimiter (SEC-07): `<<<` inside content is now replaced.
- Agent template instantiate with an invalid key returned 500 (SEC-08): now 422.
- In-memory SQLite shared-connection flake: the task dispatcher skips idle polls on a shared connection (submissions still wake it).
- Four Medium/High bandit findings (B608, B314, B108, B103) closed with justified inline suppressions; no behaviour change.

Frontend:
- `/research`: nested `<main>` landmark replaced by a labelled `<section>` (axe landmark rules).
- `/learning`: nested `ToastProvider` removed (duplicate Notifications landmark).
- `/experiments`: heading order (`h3` -> `h2`).
- `/cognitive` and learning `Stat`: hint paragraph moved inside `<dd>` (axe `definition-list`).
- `/innovation`: permission helper ignored the owner wildcard `*`, so owners saw "not available to your role"; fixed with a unit test and the e2e `test.fail` marker removed.

Tests and scripts (stale assumptions after modules became real):
- Tests that assumed the sandbox / object store / task kinds / overview sections were absent now simulate absence explicitly (eval_bench, innovation, training, system, contracts_phase2).
- sim_core tests use a file-backed DB (async runs use worker threads). Added assertions for ownership-scoped workflow reads, separation of duties on hypothesis verification, unresolved-provenance candidates going to review.
- 5 strict-xfail GAP tests whose gaps were closed by their owners were unmarked and now assert the fixed behaviour.
- `test_module_layering.py`: layering debt and short table prefixes are pinned (`KNOWN_DEBT`, `KNOWN_SHORT_PREFIX`) so they can only shrink; new violations and stale entries fail.
- `scripts/smoke_live.py`: workflow check accepts an honest `failed` (no invented answer) when no real LLM is configured; the delegation-graph check is reported as a documented GAP skip; the learning job is created with `cadence: manual` (a disabled job cannot be run).
- e2e: nav link name `Model Centre`; axe failure messages now include the offending HTML.

### Docs
- Rewrote `docs/GAP_ANALYSIS.md`, `docs/FINAL_IMPLEMENTATION_REPORT.md`, `BUILD_STATUS.md`, `IMPLEMENTATION_PROGRESS.md`, `BLOCKERS.md`, `NEXT_STEPS.md` from the code and the verifier's own runs.

### Known issues
See `BLOCKERS.md` and `docs/KNOWN_LIMITATIONS.md`.

## 0.1.0 (Phase 0 + Phase 1), verified 2026-11-19, not deployed

- Backend (FastAPI, sync SQLAlchemy 2, SQLite): core_auth, rbac, audit, observability, security, budgets, gateway_providers, gateway_routing, conversations, chat_stream, uploads,
  tasks (`DbWorkflowEngine`), compute, memory, integrations, system. Baseline Alembic revision.
- Labelled deterministic local fallback model (`local-fallback-v1`, `simulated=true`, not an LLM).
- Web UI (Next.js 16 / React 19 / Tailwind 4): 18 routes with status-only pages for planned modules.
- Phase 1 verification: backend 775 passed, vitest 52, e2e 39, axe 41 (4 real a11y defects fixed: register link, models headings, analytics scroll region, task-history toast landmark).
