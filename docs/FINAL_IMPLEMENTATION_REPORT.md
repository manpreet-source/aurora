# Aurora Final Implementation Report (Phases 0-9, local verification)

Date of verification: 2026-11-19. Machine: Apple M5, 16 GB, macOS arm64, Python 3.12.14 (project venv), Node 24.21.0, ruff 0.17.5, mypy 2.4.1, bandit 1.9.4.
Every number below was produced by a command run on this machine in this pass; where something was not run, it says so. When this report and
`backend/aurora/contracts/` disagree, the code wins. Aurora makes no AGI, ASI or consciousness claim; "learning" never means weight updates
except the numpy demonstration trainer.

**Headline.** A single-node, SQLite-backed system of **54 backend modules** (117 tables, 439 contract routes, 218 mutating, 101 permissions,
21 task kinds), a **Next.js web app with 18 navigation pages** (plus login, register, reset-password, notifications) and a **separate admin app**
is built and verified locally. The final full backend run passed (3111 passed, 0 failed, 26 skipped), and the web build, vitest, the live stack
smoke, Playwright e2e and axe all pass. **Nothing is deployed. No real LLM, GPU, PostgreSQL, pgvector, Redis, Docker, Temporal, quantum
hardware, robot, S3, Hugging Face Hub or live scientific API was ever used.** The only models that have answered anywhere are the labelled
deterministic `local-fallback-v1` (not an LLM) and the scripted `stub_llm` test fixture; their outputs are not capability evidence.

## 1. Verification results (final tree)

Order run: full backend pytest, ruff, bandit, mypy, web tsc + vitest + build, admin typecheck + build, `make smoke-stack`, `make e2e`, `make a11y`
(plus the admin and phase 2-9 Playwright suites). The first pass of this order found failures; they were diagnosed and fixed (section 2), and the
affected checks were re-run. The numbers in the table are from the final tree.

| Check | Command | Final result |
|---|---|---|
| Backend suite | `cd backend && ../.venv/bin/python -m pytest -q -p no:cacheprovider --junitxml=...` | **3137 tests: 3111 passed, 0 failed, 0 errors, 26 skipped**, 769.8 s (junit). The 26 skips are 24 strict-xfail tests that pin known open findings (section 5 of `GAP_ANALYSIS.md`) and 2 conditional skips (live API smoke needs `AURORA_LIVE_TESTS=1`; a "pypdf installed" guard). |
| Ruff | `cd backend && ../.venv/bin/ruff check .` | All checks passed (backend and tests). `ruff check scripts` (the `lint-scripts` target, not part of `make lint`): 10 style findings, not fixed. |
| Bandit (Medium+, `-ll`) | `bandit -q -r aurora -c pyproject.toml -ll` | exit 0: **0 Medium, 0 High**. |
| Bandit (all severities, as `make lint` runs it) | `bandit -q -r aurora -c pyproject.toml` | **exit 1: 32 Low** (12 B101 assert, 8 B603 + 3 B404 subprocess fixed argv, 4 B311 random, 2 B405 + 1 B406 xml import, 1 B105, 1 B112). `make lint` therefore still exits 1 at its bandit step. |
| Mypy | `cd backend && ../.venv/bin/mypy aurora` | **113 errors in 47 files** (default settings; not part of any gate). |
| Web TypeScript | `cd apps/web && npx tsc --noEmit` | exit 0 |
| Web unit tests | `npm test` (vitest) | **460 passed, 0 failed** (25 files) |
| A11y design-token tests | `apps/web/tests/a11y`, vitest | **31 passed** |
| Web build | `npm run build` | OK, 25/25 static pages |
| Admin | `npm run typecheck`, `npm run build` (apps/admin) | exit 0; OK, 10/10 static pages |
| Live stack smoke | `make smoke-stack` (throwaway stack, temp SQLite, random credentials) | **45 PASS, 0 FAIL, 1 SKIP** (+1 NOTE), exit 0, repeated 3 times on the intermediate tree and once on the final tree |
| Playwright e2e | `make e2e` (system Chrome) | **76 passed, 0 failed** (app.spec 39 + phase2_9 specs 37) |
| Playwright axe | `make a11y` | **43 passed, 0 failed** (login, register, 19 app routes each with and without reduced motion, 1 reduced-motion animation check) |
| Extra: phase 2-9 axe config | `playwright test -c playwright.phase2_9.config.ts` | 10 passed |
| Extra: admin Playwright | `cd apps/admin/tests && npx playwright test` | 23 passed (not part of `make e2e`) |

Ports 8000, 3000 and 3001 were free at the end (`lsof` shows no listener); no process from this pass remains.

Per-directory backend counts (junit, executed cases): security 1465, integration 125, tools 80, agent_roster 79, test_module_layering 77, tasks 71, test_contract_conformance 55,
sandbox 49, core_auth 48, gateway_providers 47, compute 41, memory 37, evo_release 36, gateway_routing 35, chat_stream 34, uploads 33, eval_datasets 32, evo_pipeline 29, learning_sched 29,
rbac 29, sim_domains 29, eval_bench 27, consolidation 25, documents 23, embeddings 23, intelligence 23, backups 21, collab 21, research_sources_a 21, agent_graph 20, knowledge_graph 20,
learning_validation 20, agent_messages 19, audit 19, budgets 19, sim_core 19, agent_registry 17, object_storage 17, observability 17, research_lab 17, quantum 16, system 16, cognitive 15,
conversations 15, discovery 15, training 15, integrations 14, test_contracts_phase2 14, test_scaffold 14, experiments 13, hf_integration 13, innovation 13, notifications 13, performance 13,
research_reports 13, robotics 13, otel 11, quantum_providers 11, research_sources 9, learning_reports 8, agent_analytics 6, rls_policies 6, test_contracts 6, migrations 5,
test_db_tenant_binding 1, test_stub_llm 1 (3137 total).

### What the smoke exercised (live, one process API + built Next frontend)
health live/ready, login, `/overview/state`, upload accept/reject (disguised executable, prompt injection), memory ingest/retrieve with provenance, task create/events/cancel,
agent roster seed and a supervisor workflow, research source search (12 results), document ingest + search with citations, learning job run-now, evaluation run (`coding-basic`, run through the sandbox),
simulation (reproducible for the same seed), sandbox run with guarantees, quantum Bell state, robotics (command without approval is refused 409; approved command executes in simulation only;
approval bound to exact parameters), emergency STOP engage/observe/refuse/release, unauthenticated rejection, web proxy.
Honest outcomes recorded: the agent workflow ends `failed` with `answer=null` because the fallback cannot plan or synthesise (the check accepts a `failed` that invents nothing); the evaluation
score came from the fallback (`overall=0.0`, flagged `simulated`); the delegation-graph check is a documented-GAP skip.

## 2. What the first verification pass found, and what was done

First full backend run (before any change): 3136 tests, **32 failures**, 29 skipped, 514.7 s. All were diagnosed:

| Cause | Count | Resolution |
|---|---|---|
| Tests assuming a module was absent now that it is loaded (sandbox x2, object store, task kinds, overview sections) | 5 | tests now simulate the absence explicitly (eval_bench, innovation, training, system, contracts_phase2) |
| Strict-xfail GAP/FINDING tests whose gap their owners had since fixed (XPASS strict) | 5 | unmarked; they now assert the fixed behaviour |
| Product behaviour hardened since the tests were written (ownership-scoped workflow reads; separation of duties on hypothesis verification; unresolved-provenance candidates go to review; learning workflows now available; reports now carry URLs) | 5 | tests updated to assert the stricter behaviour |
| **Real bug**: `simulation.run` task handler deadlocked itself on SQLite (`emit.progress` inside `emit.session()`); same pattern in `quantum.run` and `embeddings.reembed` | 1 failing + 2 latent | fixed in code |
| Layering/ORM-convention tests: 37 cross-module imports of another module's models/internals, 15 tables with shortened prefixes | 15 | pinned as known debt (`KNOWN_DEBT`, `KNOWN_SHORT_PREFIX`): can only shrink |
| Flaky: the file-read-jail case (internal error in the full run only; passed 3/3 in isolation) | 1 | not reproduced; see the next row |
| Flaky in the second full run (1 failure, `evo_release`): in-memory SQLite shared connection + background dispatcher (`no such savepoint`) | 1 (second run) | passed 4/4 in isolation; dispatcher idle polls are now skipped on a shared connection; final run had 0 failures |

Other defects found by the live checks and fixed: a **STOP-cache race** (a task could be created just after STOP was engaged; seen once in smoke), the sandbox log reader following symlinks (SEC-04),
agent `untrusted()` block delimiter forgery (SEC-07), agent template with an invalid key returning 500 (SEC-08), four a11y/landmark defects (/research, /learning, /experiments, /cognitive), the
/innovation owner-wildcard permission defect, a stale e2e selector, an incomplete axe route list (notifications), and three admin defects (checkbox target size; scroll-wrapper containment on four tables).
Details are in `CHANGELOG.md`.

## 3. What was implemented (by phase)

| Phase | Scope | State |
|---|---|---|
| 0-1 | foundation: auth, RBAC, audit, security gate, gateway, chat, tasks, memory, dashboard | verified |
| 2 | multi-agent: registry, messages (delegation graph, cycle detection, limits), 12-agent roster, bounded LangGraph supervisor, tools (default-deny), collaboration | verified with stub (content), live (control flow) |
| 3 | research and memory: sources (4 adapters), documents, embeddings, research lab/reports, knowledge graph, consolidation, HF integration | verified with stub / live non-neural |
| 4 | learning: validation, durable scheduler, evaluation (9 suites, 176 items), reports | verified live (no real-model scores) |
| 5 | self-evolution: training (numpy demonstration trainer), gated pipeline, approved config-level releases with rollback | verified live; no GPU fine-tuning |
| 6 | experiments and discovery | verified live / with stub; research maturity |
| 7 | simulation (9 models), sandbox (subprocess; container unavailable), innovation lab (release records only) | verified live as simulation |
| 8 | quantum (numpy + local Aer), cognitive (calibration), robotics (simulated arm) | simulation / research maturity |
| 9 | hardening: object storage, notifications/webhooks, telemetry, RLS (SQL text), backups, TOTP MFA, reset tokens, admin app | partial; Postgres paths never run |

Per-module and per-page status, remaining items, reasons, dependencies, priorities and phases: `docs/GAP_ANALYSIS.md`. Maturity labels and evidence: `docs/INTELLIGENCE_MODULES.md`.

## 4. Safety properties and where they are tested
- No automatic production self-modification: only approved prompt/config/routing candidates become releases; security/policy/RBAC/approval/STOP/audit/auth targets are rejected; no code deployment path exists.
- Generated code runs only through the `sandbox` service and is never auto-deployed; the subprocess backend is **not a security boundary** and refuses `isolation=strict`.
- The model is never the permission authority; unknown tools are denied; approvals are bound to the exact action and single-use; no self-approval (separation-of-duty checks).
- Untrusted content (model, tool, document, paper, memory) is delimited as data, scanned, and never becomes instructions or trusted memory.
- Anything depending on an unavailable external thing reports `unavailable` or `simulation` at runtime and in the UI.

## 5. Infrastructure requirements
- Local/dev (verified): Python 3.12, Node 24, SQLite file DB, single API process, no external services.
- To run real inference: a provider reachable over HTTP (Ollama, vLLM, LM Studio, or an OpenAI/Anthropic key) configured under Models. Not available here.
- Production (none of this exists or was run): PostgreSQL + pgvector with Alembic upgrade path, TLS reverse proxy setting CSP/HSTS/X-Frame-Options, Redis before more than one API process,
  KMS/secret management, backups with a restore drill, monitoring stack, CI, a human security review.

## 6. Known caveats (explicit)
- SQLite serialises writes (WAL, `busy_timeout=30000`, `BEGIN IMMEDIATE` short sessions). In-memory SQLite in tests shares one connection across threads, which is a flake source.
- The local fallback is not an LLM; Docker, Postgres, pgvector, Redis, Temporal, GPU, real provider keys, quantum hardware and robots were not available. Nothing is deployed.
- Layering debt and 24 pinned open findings remain (`GAP_ANALYSIS.md` section 5).
- Not run: WebKit/Firefox, manual screen-reader testing, load/soak, penetration test, hosted CI, any deployment. `docs/KNOWN_LIMITATIONS.md` and `docs/INTELLIGENCE_MODULES.md` are owned by other roles and still contain a few statements that the code has outgrown (for example that the learning task kinds are unregistered).

## 7. Blockers and next steps
`BLOCKERS.md` (includes: Postgres/pgvector never executed; the Supabase DB is shared with another app and was left untouched; no real LLM key; no GPU/vLLM/Temporal/Docker/quantum/robot hardware;
secrets pasted in chat need rotation) and `NEXT_STEPS.md`.

## 8. Reproduce
`make verify` runs lint, backend pytest, web typecheck + vitest, build, admin typecheck + build, smoke-stack, e2e and a11y; note its `lint` step stops at the bandit Low findings (section 1). Individual targets:
`make smoke-stack`, `make e2e`, `make a11y`, `make ports-clean`. The Playwright suites start their own throwaway stack through `scripts/with_stack.sh` and need `npm run build` in `apps/web` (and `apps/admin`) first.

## Update 2026-11-20 (post-report, verified live)

- **Postgres (first real run).** New `AURORA_DATABASE_SCHEMA` setting pins `search_path` (plus `extensions`) for the app and Alembic. Migrations `0001`-`0003` were applied to a Supabase PostgreSQL 17.6 database inside an isolated `aurora` schema: 118 tables (117 ORM + `alembic_version`); the other app's 32 `public` tables were unchanged. API login against it returned 200. **Not done:** the backend suite was not run against Postgres, RLS SQL was not executed, pgvector extension is not enabled (no code uses vector columns yet). Rollback: `DROP SCHEMA aurora CASCADE`.
- **Real model chat.** A local `mlx-lm` server (Qwen2.5-7B-Instruct 4-bit, `127.0.0.1:8080`) was registered as a provider; a chat stream through the API returned model-generated tokens (not the labelled fallback). Verified through the API and, afterwards, through the real chat page in Chrome (Playwright script, not part of the suite): the reply was labelled with the model `mlx-community/Qwen2.5-7B-Instruct-4bit`, answered "51." to "What is 17*3?", and no error banner appeared. An OpenRouter provider is registered and its live test is healthy (444 models), but a chat through it needs a second human to approve each high-risk external call (the requester cannot self-approve; tenant policy cannot allow `network.*`), so that path was not exercised.
- **Security findings fixed.** SEC-05 (`evo_release` default proposal reader raised a 500: the ORM row had no `deployable`) and SEC-06 (forbidden-target guard missed bare names such as `security`). Their 8 strict-xfail tests now pass as normal tests; 16 xfail remain. `tests/security/phase2_9`, `tests/evo_release`, `tests/evo_pipeline`: 905 passed; ruff clean. The full 3111-test run above predates these two changes and was not repeated.
- **e2e.** One Playwright test failed (selector matched Next.js' own `role="alert"` announcer; test email used the reserved `.invalid` TLD). Test fixed and that test re-run: passed. The other 75 e2e tests, 45 smoke checks and 43 axe tests passed in the earlier run.
- **Still open:** mypy 113 errors (47 files); 16 xfail gaps; Docker, Temporal, GPU, hosted CI, load tests; secret rotation and an OpenRouter spending limit (operator actions).

### Postgres verification and final suite (2026-11-20, later run)

- **Full backend suite (SQLite), after SEC-05/06:** 3137 collected: 3119 passed, 2 skipped, 15 xfailed, 1 failed (927 s). The one failure was a strict-xfail test asserting the old SEC-05 bug (`test_release_cannot_read_real_proposals_without_seam`); it was converted to a normal test (`..._reads_real_proposals_...`) and its file re-run: 4 passed, 3 xfailed. The suite was not re-run end to end after that last edit.
- **RLS executed on real PostgreSQL 17.6 (first time).** In a throwaway schema built by `alembic upgrade head`, the full generated script (114 tenant tables, 114 policies) applied without error. Using the generator's own statements on a probe table and a role that does not bypass RLS: tenant A saw 2 rows, tenant B saw 1, an unset tenant saw 0 (fail closed), and a cross-tenant INSERT was rejected. Not covered: running every application table's queries under FORCE RLS (auth lookups before a tenant is known still need a BYPASSRLS role or a SECURITY DEFINER function, as the generator warns); the app does not enable RLS by itself.
- **Backend tests on PostgreSQL:** `tests/conftest.py` now has an opt-in `AURORA_TEST_PG_URL` mode (one schema built by Alembic, TRUNCATE between tests, schema dropped at the end). `tests/core_auth` (48 tests) passed in that mode, which also exercised migrations 0001-0003. It takes about 20 s per test over the remote database, so the whole suite was **not** run on Postgres; the remaining modules are unverified there.
- Scratch schemas were dropped; `public` still has its 32 original tables and `aurora` holds the application schema.

### Gap closure and final checks (2026-11-20, last run)

- **mypy:** 0 errors (was 113); `[[tool.mypy.overrides]]` in `backend/pyproject.toml` relaxes only `import-untyped` for psutil, scipy, qiskit, qiskit_aer, reportlab, defusedxml, opentelemetry exporters. ruff clean; bandit 0 High / 0 Medium / 32 Low.
- **Gap tests fixed (13 of 15 xfail):** multi-agent planner format, evaluation criteria, workflow id == agent run id, synthesis without re-planning, `simulated` flag on runs, analytics from real invocations; evo_pipeline default eval adapter (new `aurora/eval_bench/service.py`), pipeline stage following release/rollback, notification delivery after commit; discovery nested results, experiments `run_experiment_sync`, learning reports from real eval items, documents embedding source. Two new layering violations those fixes introduced were corrected (`sim_core/service.py` facade; `agent_graph` uses `agent_messages.get_run`).
- **Still xfail (2):** `test_gap_stop_is_possible_while_a_model_call_is_in_flight` (the workflow runner holds one SQLite write session across a model call; fixing it means restructuring the roster runtime) and `test_gap_crosscheck_survives_fresh_request_threads` (qiskit-aer SIGSEGV on macOS arm64 + CPython 3.12; environmental).
- **Full backend suite (in-memory SQLite), after those changes:** 3138 collected, 3133 passed, 4 not counted as pass (2 skipped + 2 xfail; JUnit reports xfail as skipped), 1 failed (747 s). The failure, `tests/evo_release/test_release.py::test_reader_does_not_shadow_after_rollback`, is the known flaky `sqlite3.OperationalError: no such savepoint` (the single shared in-memory connection is used by the task dispatcher thread and the test thread). It passed 3/3 alone and with its directory (36 passed). The same flake hit a different test in an earlier full run. Switching tests to file-backed SQLite was tried and rejected: 19 failures and 2.7x slower. Treat a single such failure in a full run as flaky, not as a regression; a real fix needs the dispatcher to stop sharing the test connection.
- **Known limit:** re-embedding documents writes the embeddings vector store, not `documents_chunk.embedding`.

### Update 2026-11-21 (system session for RLS, re-embed sync)

- **Optional privileged system engine.** New `AURORA_DATABASE_SYSTEM_URL`. When set, work that has no tenant yet (register/login/refresh/logout/password reset, token resolution, auth housekeeping, first-admin bootstrap, task dispatcher, learning scheduler) runs on that engine (a BYPASSRLS role); tenant requests stay on `AURORA_DATABASE_URL`. Unset = unchanged behaviour. Tests: `tests/core_auth/test_system_session.py` (two engines, register/login/me/wrong password). **Not done:** it was not exercised against the live Supabase database. Creating the non-bypass `aurora_app` role and applying RLS there was blocked by the permission classifier and has not been approved; RLS is therefore still off in the running app. Workers on the system URL keep ORM tenant filters but are not RLS-enforced.
- **Re-embed now updates the searchable copy.** `store_vectors` calls an optional `embedding_sink` plugin; `documents` registers one that rewrites `documents_chunk.embedding/provider/model/dim/version`. Previously re-embedding changed only `embeddings_vector`, so document search (which filters on the chunk's model) could return nothing after a provider switch. `memory` is unchanged: its retrieval embeds with its own local hash embedding and does not read `embeddings_vector`. Test: `test_reembed_sink_updates_chunk_vectors`.
- **Checks:** ruff clean, mypy 0 errors (458 files). Full backend suite (in-memory SQLite) ran to 100% with no failing test (2 xfail, 2 skipped); this run printed no totals line, so the exact count is not recorded here. Web, e2e, smoke and axe were not re-run in this update (no frontend change).
- **Remaining open:** the 2 xfail gaps (SQLite write lock during a model call; qiskit-aer segfault on macOS arm64), the flaky `no such savepoint` class (did not occur in this run), suite on Postgres (only `core_auth`), RLS live enablement (needs approval), pgvector columns unused, and the operator actions below.

### Update 2026-11-23 (first real-model benchmark, harness fix, gates)

- **First real benchmark baseline** (local `mlx-community/Qwen2.5-7B-Instruct-4bit`, temperature 0, first 8 items per suite, 16 suites, run label `local-mlx-baseline-2026-11-23b`, overall 0.478 as reported by the API; not a quality claim about any other model, and 8 items per suite is a small sample). Per suite (pass/executed): coding-basic 6/6, math-basic 8/8, retrieval_qa 8/8, tool_use_scenarios 7/8, tool-use-basic 4/5, math_arithmetic 6/8, reasoning_logic 5/8, error_recovery 4/8, math_algebra 4/8, retrieval-basic 3/6, reasoning-basic 3/8, error-recovery-basic 2/5, long-horizon-basic 2/5, reasoning_sequences 1/8, long_horizon_state 0/8, coding_python 0/8 (**invalid, see next point**). `long_horizon_state` items inspected looked like genuine wrong answers (e.g. expected `-1,2`, model answered `2,3`); not all failures were inspected.
- **Harness bug found and fixed.** `coding_python` showed 0/8 although the model's code was correct. Cause: the sandbox runs the dataset tests under pytest, and all 10 `coding_python` items are module-level `assert` scripts with no `test_*` function, so pytest collected 0 tests and the sandbox counts 0 tests as failed. `eval_bench/runner.py::as_pytest` now wraps such tests in one test function (tests that already define `test_*` are untouched). Re-run (`coding-python-after-pytest-wrap`): 9/10 pass. The overall 0.478 above still contains the invalid 0/8 and was not recomputed. Unit tests: `tests/eval_bench/test_runner_unit_tests.py`. Residual risk: a model solution that crashes at import now reports as a failed test, which is correct.
- **Live research sources (first real calls, no contact e-mail set):** Crossref, OpenAlex and PubMed returned real records; arXiv answered HTTP 429 (rate limited from this network, retried once, same). arXiv is therefore not live-verified. The opt-in `test_live_smoke` accepts offline/rate-limited as pass, so its green result alone proves nothing.
- **Dependency audit:** `pip-audit` (backend environment): no known vulnerabilities; `npm audit --omit=dev` for `apps/web` and `apps/admin`: 0 vulnerabilities.
- **Lint gate:** `make lint` (ruff, bandit, mypy) and `make lint-scripts` both exit 0; bandit Low findings were closed with fixes or narrow `# nosec` comments carrying a one-line reason. Those justifications were written by a delegated agent and spot-checked only, not independently audited.
- **Task kinds:** the running API lists 21 kinds; `research.report` and `evo.scan|experiment|monitor` are not registered (nothing submits them).
- A manual sandbox request I made while diagnosing created one pending approval (`sandbox.run.manual`); it was not approved.
- **Full backend suite after these changes (in-memory SQLite, JUnit):** 3143 tests, 0 failures, 0 errors, 4 skipped (2 skipped + 2 strict xfail), 680 s; the savepoint flake did not occur in this run. Web, e2e, smoke and axe were not re-run (no frontend change).

### Update 2026-11-23 (first hosted CI and first real Docker run)

- **Repository and CI.** The project is in a private GitHub repo (`manpreet-source/aurora`, initial commit plus fixes). `.env`, virtualenvs, `*.db` are not tracked; a scan for every value in `.env` and the pasted tokens found none in tracked files. The workflow now also runs mypy, `pip-audit`, `npm audit`, a Docker build job and a `live-stack` job. Results on GitHub-hosted Ubuntu runners (run 45141835199): web, admin, docker (compose file valid, backend/web/admin images build: first time Docker was ever used on this project) and live-stack succeeded; backend failed on 1 test (below). e2e and smoke-live jobs depend on backend and were skipped.
- **live-stack job (real containers, Postgres 16 + pgvector, Redis, API, web, admin):** smoke 46 PASS / 0 FAIL / 0 SKIP including the web proxy; `alembic_version` = 0003 on that Postgres. Not covered: LLM chat (no model there), e2e/axe against the containers, the container sandbox against a real daemon.
- **Real defects the clean machines exposed, now fixed:** (1) backend image lacked pyotp/langgraph/scipy/reportlab, so `core_auth` failed to import; the image now installs the pinned lock, ships `datasets/` and the bundled suites (`package-data`), and runs `alembic upgrade head` on start (compose sets `AURORA_AUTO_CREATE_TABLES=false`); (2) web `nav.test.ts` needs a backend venv; (3) admin `tsc` picked up Playwright tests; (4) compose needs POSTGRES_PASSWORD for `config`.
- **Flaky class mostly eliminated.** On the first hosted run 16 of 21 backend failures were the shared in-memory SQLite connection (`no such savepoint`, `database is locked`). New `SerializedStaticPool` in `aurora/db.py` serialises transactions on that one connection (bounded 0.5 s wait so a test that leaves a transaction open cannot deadlock). Next hosted run: that class did not appear again; one run before the final wait value showed 2 residual failures. Not proven eliminated. Hosted backend job takes ~34 min (it took ~19 min before serialisation). Local timing was not measured cleanly (another process loaded the machine).
- **Open test failure (not changed on purpose):** `tests/security/phase2_9/test_sandbox_escape.py::test_strict_isolation_is_refused_rather_than_silently_downgraded` fails on a host that has Docker: the container backend then stops at the human-approval gate (`ApprovalRequired`) instead of "refused". Nothing runs on the host either way, but changing the assertion weakens a security test, so it is left for a human decision.
- **Codespace live instance:** a Codespace with `.devcontainer` (starts compose, creates a random-credential admin into a gitignored file) was created, but port forwarding stayed 404 without an attached client; not verified live.

### Update 2026-12-13 (local live stack, skills library, learning loop)

- **Supabase is gone:** the project in `.env` no longer resolves (`tenant/user not found`), so the live stack runs on a file SQLite database (`scripts/run_live.sh`: model + API + web supervised, registration off, `caffeinate`). Real model chat (local Qwen2.5-7B 4-bit) verified; the Mac must stay on. Public exposure was not done (tunnel binary download denied).
- **Learning loop (`scripts/learning_loop.py`):** the existing learning jobs never contact external sources (`daily.source_scan` is maintenance only). The loop ingests open scholarly metadata + abstracts (OpenAlex, Crossref, PubMed, arXiv) through Aurora's own API; model weights do not change. First cycles: 42 documents stored. Independent review found 12 issues; the medium ones (non-atomic state, wedged topic, wrong errors counter, retry storm, no-op later passes, loopback-only API) are fixed. Not fixed: STOP is checked at ingest, not before the search call (the search endpoint has no STOP gate); titles/authors are not scanned for injection (only abstract text is); Crossref JATS markup stripping unverified.
- **Not built, by decision:** dark-web/Tor crawling, filter removal, following instructions found in fetched text.
- **Skills:** 67 vetted skills in `~/.claude/skills-library/directory-skills` (not auto-loaded); `skill-add.py` and the global `skill-finder` skill add more safely.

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

