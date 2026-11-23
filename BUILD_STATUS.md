# Aurora Build Status

Verified 2026-11-19 on Apple M5 / macOS arm64 / Python 3.12.14 / Node 24.21.0, final tree of the Phases 2-9 completion. Every figure was produced by a command run in this
pass. Nothing is deployed. Details and the failure history of the first pass: `docs/FINAL_IMPLEMENTATION_REPORT.md`.

**Later updates (2026-11-20/21)** are listed below the table; the table itself is the 2026-11-19 run except where a row says otherwise. The full figures of the later runs are in the report's sections headed "Update 2026-11-20", "Postgres verification and final suite", "Gap closure and final checks" and "Update 2026-11-21".

| Check | Command | Result |
|---|---|---|
| Backend pytest | `cd backend && ../.venv/bin/python -m pytest -q -p no:cacheprovider --junitxml=...` | **3137 tests: 3111 passed, 0 failed, 0 errors, 26 skipped** (24 strict-xfail pinned findings, 2 conditional skips), 769.8 s |
| Ruff | `cd backend && ../.venv/bin/ruff check .` | clean |
| Bandit Medium+ | `bandit -q -r aurora -c pyproject.toml -ll` | exit 0 (0 Medium, 0 High) |
| Bandit all severities (as `make lint` runs it) | `bandit -q -r aurora -c pyproject.toml` | **exit 1: 32 Low** |
| Mypy | `cd backend && ../.venv/bin/mypy aurora` | **0 errors** (458 files; was 113 on 2026-11-19; updated 2026-11-20/21; not part of `make lint`) |
| `ruff check scripts` | `make lint-scripts` | 10 findings (not part of `make lint`) |
| Web `tsc --noEmit` | `cd apps/web && npx tsc --noEmit` | exit 0 |
| Web vitest | `npm test` | 460 passed (25 files) |
| A11y token tests | `apps/web/tests/a11y` vitest | 31 passed |
| Web build | `npm run build` | OK, 25/25 static pages |
| Admin typecheck / build | `apps/admin` | exit 0 / OK, 10/10 static pages |
| Live stack smoke | `make smoke-stack` | 45 PASS, 0 FAIL, 1 SKIP (documented GAP), exit 0 |
| Playwright e2e | `make e2e` | 76 passed, 0 failed |
| Playwright axe | `make a11y` | 43 passed, 0 failed |
| Phase 2-9 axe config / admin Playwright (extra) | `playwright test -c playwright.phase2_9.config.ts` / `apps/admin/tests` | 10 passed / 23 passed |

First pass on the unfixed tree: backend 3136 tests with 32 failures, smoke with 4 failures, e2e 1 failure, axe 8 failures (4 routes x 2 motion modes). All were diagnosed and fixed or
explained (see the report section 2 and `CHANGELOG.md`), and the affected checks re-run; the table shows the final tree.

Honest outcomes inside the green results: chat, agent workflows, evaluation and cognitive data come from the labelled local fallback or test stubs (`simulated=true`); the smoke's agent
workflow ends `failed` with no invented answer, which the check treats as the correct outcome without a real LLM; the eval score is not capability evidence.

### Changes since the table (2026-11-20/21)
- **Backend suite (in-memory SQLite):** 2026-11-20 after SEC-05/06 and gap fixes: 3138 collected, 3133 passed, 2 skipped, 2 xfail, 1 failed (the known flaky `no such savepoint`, passes alone; 747 s). 2026-11-21 run: finished with no failing test (2 xfail, 2 skipped); no totals line was printed, so the exact count is not recorded. Earlier same-day full run: 3137 collected, 3119 passed, 1 failed (since converted to a normal test). The 3111-passed figure in the table is superseded.
- **xfail:** 13 of 15 gaps fixed; 2 remain (SQLite write lock during a model call; qiskit-aer macOS segfault). SEC-05 and SEC-06 fixed.
- **Ruff** clean; **bandit** 0 High / 0 Medium / 32 Low (unchanged).
- **PostgreSQL (executed):** Supabase PG 17.6, isolated `aurora` schema, Alembic `0001`-`0003`, 118 tables, API login 200. RLS SQL executed on a scratch schema (114 policies; probe-table isolation observed). `tests/core_auth` (48) passed on Postgres via `AURORA_TEST_PG_URL`; the rest of the suite was not run there. RLS is **not enabled** in the running app; creating the non-bypass role on the live DB was not approved. pgvector 0.8.2 enabled, unused.
- **Real model:** local `mlx-lm` Qwen2.5-7B-Instruct 4-bit answered chat via API and the chat page (ad-hoc Playwright script, not in the suite). OpenRouter provider registered, live test healthy, chat awaits a second-human approval.
- **e2e:** one test fixed and re-run (passed); the other 75 e2e, 45 smoke and 43 axe results are from the earlier run. Web, e2e, smoke and axe were not re-run after the 2026-11-21 change (no frontend change).
- **New:** `AURORA_DATABASE_SYSTEM_URL` (privileged engine for pre-tenant work; tested with two engines, not against the live DB); documents `embedding_sink` (re-embed updates `documents_chunk`).

Not run (not available or out of scope): Docker/compose build, Redis, Temporal, GPU, live arXiv/Crossref/OpenAlex/PubMed, S3, Hugging Face Hub,
IBM Quantum, a real robot, WebKit/Firefox, manual screen-reader testing, load/soak tests, hosted CI, any deployment; the full backend suite on PostgreSQL; RLS enabled in the running app; any hosted LLM chat (OpenRouter awaits approval). Secrets pasted in chat still need rotation.

Ports 8000, 3000 and 3001 were free at the end of the pass.

Reproduce: `make verify` (lint step stops at the bandit Low findings), or the individual targets in `Makefile` (`smoke-stack`, `e2e`, `a11y`, `ports-clean`). Playwright suites start a throwaway
stack via `scripts/with_stack.sh` (temp SQLite, random credentials) and need a prior `npm run build` in `apps/web` and `apps/admin`.
