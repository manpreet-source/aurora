# Aurora

Independent, modular AI research platform: 54 backend modules, SQLite for dev/test, local stubs for everything external.
The foundation (auth + RBAC, DB, model gateway with a labelled deterministic local fallback that is NOT an LLM, streaming
chat, tasks, memory, dashboard, observability) is joined by multi-agent, research, knowledge graph, learning, evaluation,
self-evolution/training (numpy demo scale), experiments, simulation, innovation sandbox, quantum (local simulation),
cognitive, robotics adapter and hybrid collaboration modules. Per-module maturity (implemented, partial, simulated,
research) and evidence labels: [docs/INTELLIGENCE_MODULES.md](docs/INTELLIGENCE_MODULES.md); limits:
[docs/KNOWN_LIMITATIONS.md](docs/KNOWN_LIMITATIONS.md). No real LLM, GPU, quantum hardware, robot, Postgres or live
scientific API has been exercised; no AGI or consciousness claim is made. Test counts for the current tree are recorded
only in `BUILD_STATUS.md` once re-run.
Missing infrastructure is reported `unavailable`, never faked. Authoritative spec: [docs/CONTRACT.md](docs/CONTRACT.md).

## Quick start (CPU-only, SQLite, no Docker)

```bash
# one-time: Python 3.12 venv at .venv (backend/requirements.lock.txt), and `cd apps/web && npm install`
export AURORA_SEED_PASSWORD='choose-a-long-password'   # omit to get a generated one printed once
make seed          # creates tables + first tenant/owner (idempotent, no demo data)
make dev           # API :8000 + web :3000 (logs in .run/)
make smoke         # health + authenticated /overview/state + web proxy
```

Open http://localhost:3000 and log in as `admin@example.com` (override with `AURORA_SEED_EMAIL`).

| Target | Purpose |
|---|---|
| `make api` / `make web` | run one side with reload |
| `make test` | backend pytest, then web typecheck + vitest (`scripts/test.sh [pytest args]`) |
| `make e2e` / `make a11y` | Playwright e2e / axe a11y against a throwaway stack (temp SQLite DB, random credentials, built web; needs `make build` first; stops everything on exit, refuses if :8000/:3000 are busy) |
| `make smoke-stack` | `scripts/smoke.py` against a throwaway stack: health, login, uploads (valid + rejected), memory ingest/retrieve, task create/events/cancel, emergency STOP then release |
| `make verify` | lint, backend pytest, web typecheck + vitest, build, smoke, e2e, a11y (a11y uses system Chrome) |
| `make lint` / `make build` | ruff + bandit / Next production build |
| `make hardware` | print detected hardware and compute profile (JSON) |
| `make contract` | regenerate route tables in the contract |

## Configuration
All backend settings are `AURORA_*` env vars (see `.env.example`). Use a real `AURORA_SECRET_KEY` (>=32 chars) outside
dev; `AURORA_ENV=prod` refuses the dev default. Provider API keys are added via the UI/API, encrypted at rest, never
read from the repo. Point a provider at a local vLLM/Ollama OpenAI-compatible URL to get real inference.

## Production target
PostgreSQL + pgvector is the intended source of truth; SQLite is for dev/test. Postgres, Redis, Docker, GPU backends
are not set up in this repo's local environment; the dashboard reports them `unavailable`/`not_configured`.
