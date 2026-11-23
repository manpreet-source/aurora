# Aurora Testing Strategy

Reconciled with the repository on 2026-11-19. The code in `backend/aurora/contracts/` and the tests under `backend/tests/` win over this document. **This document does not record pass/fail counts for Phase 2-9.** Pass counts are produced by the dedicated verifier and recorded in `docs/FINAL_IMPLEMENTATION_REPORT.md` and `BUILD_STATUS.md`; the last recorded full run in those files (Phase 0-1: backend 775 passed; Gap analysis later reports 844; vitest 52; Playwright e2e 39; axe 41) goes stale quickly, so rerun the commands for current values. Counts below are `def test_` functions found by search (parametrised cases multiply executed tests).

Status labels: **implemented-verified-live**, **implemented-verified-with-stub**, **interface-only**, **unavailable** (`docs/INTELLIGENCE_MODULES.md` section 1). Here: **in repo** = the test files exist; **run** = a command was actually executed with the quoted result.

## 1. Principles

1. **Honesty is testable.** Every "unavailable / simulated / planned / unverified" claim has an assertion (section 5).
2. **No network, no installed infra.** Tests use temp SQLite, tmp data dirs, `httpx.MockTransport`, local stub servers, a fake `docker` script and the scripted `stub_llm` fixture. Postgres, Redis, Docker, GPU, S3, live research APIs, IBM Quantum and a real LLM are never assumed. Optional live smoke tests are gated by `AURORA_LIVE_TESTS=1` and skipped by default.
3. **Failures are loud.** No test passes by swallowing an exception; strict module loading is used where the module set matters.
4. **The model is never the authority.** Authorisation, policy and approval tests run without a model in the loop.
5. **Evidence over assertion.** Report the exact command and the real outcome; label unrun suites "unverified".
6. **A stub is not a model.** Any score or behaviour produced with `stub_llm` or the fallback proves plumbing only.

## 2. Test pyramid

```mermaid
flowchart TB
  E2E["E2E / browser + axe (apps/web/tests; run by hand or make e2e / a11y)"]
  LIVE["Live smoke: scripts/smoke.py + smoke_live.py against a running stack"]
  CT["Contract, conformance, layering, migrations"]
  INT["API / integration: TestClient + SQLite + stubs"]
  UNIT["Unit: services, state machines, analytic checks, adapters with MockTransport"]
  E2E --> LIVE --> CT --> INT --> UNIT
```

| Layer | Tooling | Scope | Status |
|---|---|---|---|
| Unit | pytest | service logic, state machines (`tasks.TRANSITIONS`, `STAGE_TRANSITIONS`), checkers, leakage detection, quantum gates, simulation closed forms, crypto, URL guards | in repo |
| Integration | pytest + `TestClient` fixtures (`client`, `authed_client`, `as_user`, `registered_client`, `db`, `session_factory`, `tenant_a/b`, `make_ctx`, `owner_ctx`, `stub_llm`) | router -> service -> DB, cookies, RBAC, audit rows, tenant isolation | in repo |
| Contract | `tests/test_contracts.py` (6), `tests/test_contracts_phase2.py` (14), `tests/test_contract_conformance.py` (2) | every route in `contracts/routes.py` exists with the declared permission/status; every route permission exists in the catalogue; roster is the 12 agents with known scopes; separation-of-duty pairs; forbidden release prefixes; evolution transitions | in repo |
| Layering | `tests/test_module_layering.py` (5) | module order = layering rule; no cross-module router/model imports; ORM naming, mixins, no SQLite-only types | in repo |
| Migrations | `tests/migrations` (5) | Alembic `0001` + `0002` up/down on SQLite; fail if models drift from head | in repo |
| Scaffold / tenancy | `tests/test_scaffold.py` (13), `tests/test_db_tenant_binding.py` (1), `tests/test_stub_llm.py` (1) | app factory, tenant binding seam | in repo |
| Performance | `tests/performance` (6) | small in-process measurements; **no numbers are claimed** | in repo |
| Frontend unit | vitest (`apps/web`) | `lib/api/**`, SSE parser, hooks, pure UI logic | in repo; last recorded run 52 passed (Phase 1) |
| Frontend static | `npm run typecheck`, `npm run build` | types, App Router build (web and admin) | run by the verifier |
| Lint/SAST | `ruff check .`, `bandit -q -r aurora -c pyproject.toml` | style, security smells | run by the verifier; at Phase 1, bandit exited 1 on 2 Low findings (`compute/hardware.py`) |
| E2E browser | Playwright, `apps/web/tests/e2e` | auth, route renders, streamed chat (fallback), keyboard, viewports | in repo; Phase 1 recorded 39 passed; **browser coverage of the ten new pages is recorded by the verifier, not here** |
| Accessibility | `@axe-core/playwright` + token contrast vitest, `apps/web/tests/a11y` | WCAG 2.2 AA tags | in repo; Phase 1 recorded 41 passed; manual screen-reader testing not done |
| Live smoke | `scripts/smoke.py`, `scripts/smoke_live.py` (Phase 2-9 checks against the real running API; honest states reported, e.g. SKIP when every research source is unavailable; `SMOKE_RESEARCH_EXPECT=1` requires research results when started with a stubbed transport) | stack-level | in repo; Phase 2-9 checks not run by this document |
| Postgres parity | same suite on PostgreSQL+pgvector | dialect differences, RLS | **never run** (CI file defines a Postgres leg, never executed) |
| Load / soak | Locust / k6 | SSE concurrency, task runner | **not done** |

## 3. Commands

```
make test                      # scripts/test.sh: backend pytest, then web typecheck + vitest
make lint                      # ruff check . + bandit -q -r aurora -c pyproject.toml
make verify                    # lint, backend pytest, web typecheck + vitest, build, smoke-stack, e2e, a11y
make contract                  # regenerate route tables and TypeScript types from contracts/routes.py
cd backend && ../.venv/bin/pytest tests/<module>        # scope to one module (what module owners run)
cd backend && ../.venv/bin/python -m pytest -p no:cacheprovider   # the full suite (verifier only; concurrent full runs cause flakiness)
make smoke-stack               # scripts/with_stack.sh: throwaway temp-DB API + built web, random credentials
AURORA_LIVE_TESTS=1 ../.venv/bin/pytest tests/research_sources_a   # OPTIONAL live research smoke; skipped by default
python scripts/validate_datasets.py                     # recompute every bundled eval item (datasets/evaluation)
```

Always use `/Users/adquark/Documents/Aurora/.venv`; never system Python 3.9. Never point tests at `.env` or a remote database.

## 4. Backend test inventory (functions in `backend/tests/<dir>`)

| Area | Directory (count) | Notes |
|---|---|---|
| Identity and governance | core_auth (47), rbac (25), audit (19), security (125), budgets (19) | MFA/reset/sessions/lockouts in core_auth; catalogue, separation-of-duty and policy tests |
| Gateway, chat, tasks | gateway_providers (43), gateway_routing (35), conversations (15), chat_stream (29), uploads (27), tasks (59), compute (32), memory (35), integrations (14), observability (17), system (16), intelligence (23), integration (59) | adapters tested with mock transport / stub server; only the fallback is live |
| Platform | object_storage (17), notifications (13), otel (11), rls_policies (6), backups (17), sandbox (36), embeddings (21), hf_integration (13) | S3 SigV4 and HF with MockTransport; sandbox with a fake docker script; OTel with the SDK in-memory exporter |
| Knowledge | research_sources (8) + research_sources_a (21), documents (23), research_lab (16), research_reports (12), knowledge_graph (19), consolidation (25) | recorded fixtures; PDF via pypdf/reportlab; citation integrity |
| Agents | tools (36), collab (21), agent_registry (17), agent_messages (19), agent_roster (69), agent_graph (20), agent_analytics (6) | `stub_llm`; real LangGraph |
| Learning and self-improvement | learning_validation (15), learning_sched (20), eval_bench (26) + eval_datasets (24), learning_reports (8), training (14), evo_pipeline (24), evo_release (21) | datasets recomputed; numpy trainer |
| Frontier | experiments (13), discovery (15), sim_core (19), sim_domains (28), innovation (13), quantum (16), quantum_providers (11), cognitive (15), robotics (13) | analytic checks; Qiskit Aer cross-check skipped only if Aer is not installed (it is) |
| Top-level | contracts (22 across 3 files), layering (5), conformance, scaffold (13), tenant binding (1), stub (1) | |

Total: 1433 test functions at the time of writing. Each module's tests are expected to cover at minimum: routes (status codes, permission 401/403), tenant isolation (`tenant_a`/`tenant_b`), audit on mutations, input validation, and the module's honesty states. That expectation comes from `CONTRACT.md` 15.7; this document did not verify that all 54 modules meet it individually.

### 4.1 Module-specific focus (selected)

- **security / approvals:** default-deny, locked policies cannot be loosened, approval single-use/bound/expiring, requester != approver, STOP, scanner rules, rate limiters.
- **sandbox:** static analysis blocks, scrubbed env, timeouts, rlimits (POSIX only), strict refused when isolation cannot be guaranteed, truthful guarantee report, fake-docker container command line, forged junit never counted as pass.
- **tools:** unknown tool denied, allowlist default-deny, `web_fetch` denies with empty allowlist, `file_read` jail and env-file refusal, redacted logs, outputs marked untrusted.
- **agents:** scope AND user RBAC, no scope inheritance (`delegate` only on supervisor), cycle rejection with recorded edges, limits, failure isolation, step cap, STOP and cancel between nodes, checkpoint/resume, approval interrupt.
- **eval_bench:** safe checkers, item `error` is not a pass or fail, scores from executed items only, `simulated` flag, regression gate verdicts (pass/fail/inconclusive); datasets recomputed (reference passes, wrong solution and empty stub fail).
- **evo_pipeline/evo_release:** every transition and gate, proposer != approver, approval bound to proposal hash, forbidden target prefixes, rollback, code candidates never deployable.
- **training:** leakage-refusing split, checkpoint sha256, `active` needs a bound approval, cannot touch gateway models.
- **quantum/sim:** Bell, GHZ, Grover and closed-form physics/economics/queueing results; seeded reproducibility; `mode="simulation"` always.
- **robotics:** every command HIGH risk, limits before approval, real adapters 503.
- **backups:** restore into scratch DB with row-count verification, encryption, retention, in-place restore gated.
- **rls:** every tenant table has a policy in the generated SQL; applying the binding is a no-op on SQLite. **Execution against Postgres is not tested.**

## 5. Honesty and safety test suite

| Claim | How it is asserted |
|---|---|
| Fallback is labelled | `simulated=true` on messages and usage; label text; UI badge |
| Unavailable is explicit | integrations probes, embeddings providers, quantum providers (`ibm_quantum` not_configured), sim domains (MuJoCo/Isaac), robotics real adapters (503), training GPU trainer, Neo4j backend, container sandbox, `workflow_engine=temporal` error |
| No fabricated data | empty periods return `empty=true`; analytics return `None`/empty without data; research failures return `SourceStatus`, never records |
| Simulation never presented as reality | `mode="simulation"`, required assumptions |
| No consciousness claim | `NO_CONSCIOUSNESS_STATEMENT` present in cognitive output |
| Untrusted is data | scanner + delimiter tests for chat, uploads, memory, documents, tool output, agent evidence |
| Unknown tools denied | tool gateway and policy tests |
| No self-approval / no self-modification | approval tests; forbidden-prefix tests; `evolution.modify_security` deny |
| Learning != training | saving memory leaves any model version unchanged; trainer cannot reference gateway models |

## 6. LLM-specific testing

- With the stub (`stub_llm`) or the fallback, tests prove plumbing: prompts contain untrusted wrappers, outputs are parsed and validated, citations are checked against evidence ids, limits and STOP stop the flow.
- **Caveat:** `stub_llm` monkeypatches `aurora.gateway_routing.invoke.complete`, so tests that use it **bypass the gateway's STOP/budget/breaker/usage path**; those behaviours are covered by `gateway_routing` and `chat_stream` tests, not by agent tests.
- **No real-LLM test exists.** Prompt-injection robustness, hallucination rate, benchmark accuracy and agent quality of a real model are untested. The first real-model run should follow the checklist in `docs/AI_MODEL_STRATEGY.md` section 10.

## 7. Concurrency, durability and failure tests

Task engine claim/heartbeat/cancel/recover, SQLite write serialisation, scheduler `next_run_at` persistence and compare-and-set claim, agent run limits, per-module failure isolation, circuit-breaker states. SQLite behaviour is the only one tested; Postgres MVCC, multi-process STOP/limiter sharing and distributed locks are untested.

## 8. Frontend tests

- vitest: API client (error envelope), SSE parsing, hooks, pure logic of chat, task history, knowledge, overview, analytics, core-viz, auth guard (Phase 1: 8 files, 52 tests). No React component tests (`@testing-library/react` is not installed).
- The ten former status pages and the admin console have feature code in `apps/web/features/*` and `apps/admin`; **their automated test coverage and browser behaviour are not asserted by this document.**
- Axe and e2e suites exist and ran at Phase 1 on Chromium/system Chrome only; WebKit/Firefox and manual screen-reader checks were not done.

## 9. CI and gates

`.github/workflows/ci.yml` defines backend (ruff, bandit, pytest), web (typecheck, vitest, build), e2e/a11y and a `smoke-live` job. **It has never been executed** (no hosted CI). Rules: no `xfail`/`skip` to hide failures without a linked reason (current skips: POSIX-only tests, Aer-not-installed, live smoke without `AURORA_LIVE_TESTS=1`); flaky tests are fixed or quarantined with a note; coverage (`pytest-cov`) is informational. `mypy` is installed but not part of the gate and was not run.

## 10. Known gaps

- No Postgres/pgvector, Redis, Docker, GPU, S3, live research API, IBM Quantum or real robot test runs.
- No real-LLM test, benchmark baseline, red-team or bias/harm evaluation.
- No load or soak tests; no hosted CI; no dependency audit.
- Retrieval is lexical by default, so semantic-quality tests do not exist.
- Web URLs above were not re-fetched; verify before citing (https://fastapi.tiangolo.com/tutorial/testing/ , https://nextjs.org/docs/app/guides/testing/vitest , https://playwright.dev/docs/intro).
