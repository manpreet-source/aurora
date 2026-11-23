# Aurora Next Steps

Ordered by value for moving from "verified locally (SQLite, a partly Postgres-verified schema, one local model)" to something deployable. Status as of 2026-11-21. Nothing below was started in this pass
unless the changelog says so. Item references: P0 blocks any production claim, P1 needed to deploy, P2 quality/hardening, P3 research.

## Do first (human action)
1. **Rotate every secret that was pasted in chat** and keep new ones in a secret manager (P0). Give Aurora its **own** PostgreSQL; the shared Supabase database was used
   (with authorisation) only inside an isolated `aurora` schema and should not be the deployment target. Set an OpenRouter spending limit if that provider is kept.

## P0: make the claims real
2. **Postgres parity (partly done).** Done: migrations `0001`-`0003` applied on PostgreSQL 17.6; RLS SQL executed on a scratch schema; `tests/core_auth` passes on Postgres. Remaining: run the rest of the
   backend suite on Postgres (about 20 s per test over the remote DB, so use a local/nearby instance) and fix dialect differences; get human approval to create the non-bypass `aurora_app` role, set `AURORA_DATABASE_SYSTEM_URL`
   to a BYPASSRLS role and enable RLS in the running app, then test it end to end; run the Postgres backup/restore scripts; use pgvector (extension enabled, no vector columns yet); make the image run `alembic upgrade head`.
3. **Use real models beyond the one local check.** A local MLX model (Qwen2.5-7B-Instruct 4-bit) answers chat via API and UI. Remaining: have a second human approve OpenRouter external calls (or use another provider) and exercise it; record real latency,
   token accounting and cost; run the 9 evaluation suites against a real model to get the **first real benchmark baseline**; re-run the agent workflows against a real model (they ended `failed` honestly on the fallback).
4. **Run the container sandbox for real** on a Docker host with a hardened image, then exercise `isolation=strict`. Until then never run untrusted code outside it.

## P1: deployability
5. **Close the 2 remaining strict-xfail gaps** (13 of 15 were fixed on 2026-11-20): the SQLite write lock held across a model call (needs restructuring the roster runtime) and the qiskit-aer segfault on macOS arm64 + CPython 3.12 (environmental).
   Each test flips loudly when fixed; remove its marker then.
6. **CI.** Execute `.github/workflows/ci.yml` on a host: ruff, bandit, mypy, pytest (SQLite and Postgres jobs), tsc, vitest, build, Playwright e2e + axe for web and admin, `pip-audit`, `npm audit`.
7. **Auth hardening.** SSO, email delivery for reset tokens, MFA enforcement, JWT key rollover, KMS for provider keys, upload malware scanning, reverse proxy with CSP/HSTS/X-Frame-Options,
   Redis-backed rate limits, STOP cache and breaker state (removes the single-API-process restriction).
8. **Live source checks.** Run the opt-in live smoke (`AURORA_LIVE_TESTS=1`) against arXiv, Crossref, OpenAlex and PubMed with a polite-pool contact; record real results.
9. **Docker images.** Build and run backend, web and admin images (known: backend image lacks the optional extras and repo-root `datasets/`); validate `infrastructure/monitoring/*` against a real collector, Prometheus and Grafana.

## P2: quality
10. **Static analysis gate.** Triage the 32 Low bandit findings (justified `nosec` or fixes) and make `make lint` pass; mypy is at 0 errors, so add it to the gate; fix the `ruff check scripts` findings (10 at the last count).
11. **Pay down layering debt** (`KNOWN_DEBT` in `tests/test_module_layering.py`): expose read helpers on each module's `service` and import those; rename the 15 short-prefixed tables with a migration.
12. **Quality of retrieval and search.** Neural embeddings (install `sentence-transformers` or use a provider), pgvector columns and index (extension enabled, unused), full-text search for conversations/memory/tasks, apply tenant settings (default model, retention).
13. **Testing breadth.** Run the admin app's Playwright specs in CI, add WebKit/Firefox, manual screen-reader passes, load and soak tests, a penetration test and an external audit.
14. **Fix the shared-connection flake class** (`no such savepoint`): a plain switch to file-backed SQLite was tried and rejected (19 failures, 2.7x slower); the dispatcher needs to stop sharing the test connection.

## P3: research directions (only after real models and hardware exist)
15. Real fine-tuning (LoRA/SFT) on a GPU host with MLflow tracking; real calibration of the cognitive module on graded real-model outputs; Neo4j backend; MuJoCo/Isaac adapters and validation of simulation
    models against real data; IBM Quantum adapter run; a real robot behind `ros2` with a hardware interlock; a BCI research adapter. Keep the no-AGI/no-consciousness statements.
