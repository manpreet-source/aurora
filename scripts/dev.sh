#!/usr/bin/env bash
# Start API (:8000) and web (:3000) for development; Ctrl-C stops both. Logs: .run/api.log .run/web.log
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"; cd "$ROOT"
mkdir -p .run
PY="$ROOT/.venv/bin"
[ -x "$PY/uvicorn" ] || { echo "missing .venv (see README)"; exit 1; }
pids=()
cleanup() { for p in "${pids[@]:-}"; do kill "$p" 2>/dev/null || true; done; wait 2>/dev/null || true; }
trap cleanup EXIT INT TERM
(cd backend && exec "$PY/uvicorn" aurora.main:app_factory --factory --port 8000) >.run/api.log 2>&1 & pids+=($!)
(cd apps/web && exec npm run dev) >.run/web.log 2>&1 & pids+=($!)
for i in $(seq 1 60); do curl -fs http://127.0.0.1:8000/api/v1/health/live >/dev/null 2>&1 && break; sleep 1; done
curl -fs http://127.0.0.1:8000/api/v1/health/live >/dev/null || { echo "API failed to start; see .run/api.log"; exit 1; }
echo "API  http://127.0.0.1:8000  (docs /docs)"; echo "Web  http://127.0.0.1:3000"; wait
