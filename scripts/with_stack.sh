#!/usr/bin/env bash
# Start a throwaway stack (temp-DB API :8000 + built Next frontend :3000), run the given command, always stop it.
# Usage: scripts/with_stack.sh <command...>   Needs a prior `npm run build` in apps/web.
# Exports to the command: AURORA_E2E_EMAIL/PASSWORD, A11Y_EMAIL/PASSWORD, AURORA_SEED_EMAIL/PASSWORD (random, per run).
set -uo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"; cd "$ROOT"
API_PORT="${API_PORT:-8000}"; WEB_PORT="${WEB_PORT:-3000}"; ADMIN_PORT="${ADMIN_PORT:-3001}"
# Admin app (apps/admin) is started only when it has been built (apps/admin/.next); WITH_ADMIN=0 disables it.
WITH_ADMIN="${WITH_ADMIN:-1}"; [ -d apps/admin/.next ] || WITH_ADMIN=0
ports=("$API_PORT" "$WEB_PORT"); [ "$WITH_ADMIN" = 1 ] && ports+=("$ADMIN_PORT")
for p in "${ports[@]}"; do
  if lsof -nP -iTCP:"$p" -sTCP:LISTEN >/dev/null 2>&1; then echo "port $p is already in use; refusing to start" >&2; exit 2; fi
done
[ -d apps/web/.next ] || { echo "apps/web/.next missing: run 'npm run build' in apps/web first" >&2; exit 2; }
TMP="$(mktemp -d "${TMPDIR:-/tmp}/aurora-stack.XXXXXX")"
set -m  # each background job gets its own process group so we can kill the whole tree
pids=()
cleanup() {
  trap - EXIT INT TERM
  for p in "${pids[@]:-}"; do [ -n "$p" ] && kill -TERM -- "-$p" 2>/dev/null; done
  sleep 1
  for p in "${pids[@]:-}"; do [ -n "$p" ] && kill -KILL -- "-$p" 2>/dev/null; done
  wait 2>/dev/null
  rm -rf "$TMP"
}
trap cleanup EXIT INT TERM
export AURORA_ENV=dev
export AURORA_DATABASE_URL="sqlite:///$TMP/aurora.db"
export AURORA_DATA_DIR="$TMP/data"
export AURORA_SEED_EMAIL="e2e@example.com"
export AURORA_SEED_PASSWORD="$(python3 -c 'import secrets;print(secrets.token_urlsafe(18))')"
export AURORA_E2E_EMAIL="$AURORA_SEED_EMAIL" AURORA_E2E_PASSWORD="$AURORA_SEED_PASSWORD"
export A11Y_EMAIL="$AURORA_SEED_EMAIL" A11Y_PASSWORD="$AURORA_SEED_PASSWORD"
export AURORA_API_ORIGIN="http://127.0.0.1:$API_PORT" ADMIN_URL="http://127.0.0.1:$ADMIN_PORT" WITH_ADMIN
PY="$ROOT/.venv/bin/python"
"$PY" scripts/seed.py >"$TMP/seed.log" 2>&1 || { cat "$TMP/seed.log" >&2; exit 1; }
(cd backend && exec "$ROOT/.venv/bin/uvicorn" aurora.main:app_factory --factory --port "$API_PORT" >"$TMP/api.log" 2>&1) & pids+=($!)
(cd apps/web && exec node node_modules/next/dist/bin/next start -p "$WEB_PORT" >"$TMP/web.log" 2>&1) & pids+=($!)
if [ "$WITH_ADMIN" = 1 ]; then
  (cd apps/admin && exec node node_modules/next/dist/bin/next start -p "$ADMIN_PORT" >"$TMP/admin.log" 2>&1) & pids+=($!)
fi
ready=0
for _ in $(seq 1 90); do
  if curl -fs "http://127.0.0.1:$API_PORT/api/v1/health/live" >/dev/null 2>&1 && curl -fs -o /dev/null "http://127.0.0.1:$WEB_PORT/login" 2>/dev/null \
     && { [ "$WITH_ADMIN" != 1 ] || curl -s -o /dev/null "http://127.0.0.1:$ADMIN_PORT/" 2>/dev/null; }; then ready=1; break; fi
  sleep 1
done
if [ "$ready" != 1 ]; then echo "stack failed to start" >&2; tail -30 "$TMP"/*.log >&2; exit 1; fi
echo "stack up (temp DB $TMP; admin=$WITH_ADMIN)"
"$@"; rc=$?
exit "$rc"
