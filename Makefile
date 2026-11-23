PY := .venv/bin/python
.PHONY: api api-reload web admin dev seed smoke test lint build build-admin contract hardware e2e a11y verify smoke-stack smoke-live ports-clean test-phase2 lint-scripts typecheck-admin
api:      ; cd backend && ../.venv/bin/uvicorn aurora.main:app_factory --factory --port 8000
api-reload: ; cd backend && ../.venv/bin/uvicorn aurora.main:app_factory --factory --reload --port 8000  # DEV ONLY: never together with sandboxed code execution (it can overwrite source)
web:      ; cd apps/web && npm run dev
admin:    ; cd apps/admin && npm run dev
dev:      ; scripts/dev.sh
seed:     ; $(PY) scripts/seed.py
smoke:    ; $(PY) scripts/smoke.py --web http://127.0.0.1:3000
hardware: ; $(PY) scripts/hardware_report.py
test:     ; scripts/test.sh
lint:     ; cd backend && ../.venv/bin/ruff check . && ../.venv/bin/bandit -q -r aurora -c pyproject.toml && ../.venv/bin/python -m mypy aurora
build:    ; cd apps/web && npm run build
build-admin: ; cd apps/admin && npm run build
typecheck-admin: ; cd apps/admin && npm run -s typecheck
lint-scripts: ; .venv/bin/ruff check --config backend/pyproject.toml scripts
contract: ; $(PY) scripts/gen_contract_routes.py && $(PY) scripts/gen_contract_ts.py

# Throwaway stack (temp DB, random credentials) via scripts/with_stack.sh; requires `make build` first (verify does it).
e2e:      ; scripts/with_stack.sh bash -c 'cd apps/web/tests/e2e && npx playwright test'
a11y:     ; scripts/with_stack.sh bash -c 'cd apps/web/tests/a11y && npm run test:axe'
smoke-stack: ; scripts/with_stack.sh bash -c '$(PY) scripts/smoke.py --web http://127.0.0.1:3000'
# Phase 2-9 live smoke (agents, research, documents, learning, eval, simulation, sandbox, quantum, robotics) on a throwaway stack.
# Stub provider / no egress => results are labelled simulated/unavailable by the API; nothing external is contacted.
smoke-live: ; scripts/with_stack.sh bash -c '$(PY) scripts/smoke.py --web http://127.0.0.1:3000'
# Stop leftover listeners on the dev/e2e ports (API 8000, web 3000, admin 3001). Only LISTEN sockets are signalled.
ports-clean: ; @for p in 8000 3000 3001; do pids=$$(lsof -nP -tiTCP:$$p -sTCP:LISTEN 2>/dev/null); [ -n "$$pids" ] && { echo "stopping $$pids on :$$p"; kill $$pids; } || true; done
test-phase2: ; cd backend && ../.venv/bin/pytest -q tests/agent_graph tests/research_sources tests/documents tests/learning_sched tests/eval_bench tests/sim_core tests/sandbox tests/quantum tests/robotics
verify:
	$(MAKE) lint
	cd backend && ../.venv/bin/pytest -q
	cd apps/web && npm run -s typecheck && npm test -s
	$(MAKE) build
	[ ! -d apps/admin ] || $(MAKE) typecheck-admin build-admin
	$(MAKE) smoke-stack
	$(MAKE) e2e
	$(MAKE) a11y
