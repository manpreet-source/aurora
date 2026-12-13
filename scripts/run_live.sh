#!/usr/bin/env bash
# Long-running local stack: model server (MLX, if installed) + API (file SQLite) + web, each restarted if it dies.
# Keeps the Mac awake (caffeinate). Credentials for the first admin are generated once into backend/data/live-credentials (0600).
# Usage: scripts/run_live.sh start|stop|status      Logs: .run/live/*.log
set -uo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"; cd "$ROOT"
RUN="$ROOT/.run/live"; mkdir -p "$RUN" backend/data
PY=.venv/bin/python
MODEL="${AURORA_LIVE_MODEL:-mlx-community/Qwen2.5-7B-Instruct-4bit}"
supervise() { # name, command...
  local name="$1"; shift
  ( while true; do echo "[$(date +%FT%T)] start $name" >> "$RUN/$name.log"; "$@" >> "$RUN/$name.log" 2>&1; echo "[$(date +%FT%T)] $name exited $?, restarting in 5s" >> "$RUN/$name.log"; sleep 5; done ) &
  echo $! >> "$RUN/pids"
}
case "${1:-status}" in
  start)
    [ -f "$RUN/pids" ] && { echo "already started (run stop first)"; exit 1; }
    if [ ! -f backend/data/live-credentials ]; then
      printf 'email=admin@example.com\npassword=Aa1-%s\n' "$(openssl rand -hex 10)" > backend/data/live-credentials; chmod 600 backend/data/live-credentials
    fi
    EMAIL=$(grep ^email= backend/data/live-credentials | cut -d= -f2-); PW=$(grep ^password= backend/data/live-credentials | cut -d= -f2-)
    export AURORA_ENV=dev AURORA_ALLOW_REGISTRATION=false AURORA_DATABASE_URL="sqlite:///$ROOT/backend/data/live.db" AURORA_DATABASE_SCHEMA= AURORA_AUTO_CREATE_TABLES=true \
           AURORA_DATA_DIR="$ROOT/backend/data/live" AURORA_BOOTSTRAP_ADMIN_EMAIL="$EMAIL" AURORA_BOOTSTRAP_ADMIN_PASSWORD="$PW" \
           AURORA_BOOTSTRAP_ADMIN_NAME="Aurora Admin" AURORA_BOOTSTRAP_ADMIN_TENANT="Aurora"
    ( caffeinate -i -w $$ & ) 2>/dev/null
    if [ -x .venv-llm/bin/mlx_lm.server ]; then supervise model .venv-llm/bin/mlx_lm.server --model "$MODEL" --host 127.0.0.1 --port 8080; fi
    ( cd backend && supervise api ../.venv/bin/uvicorn aurora.main:create_app --factory --host 127.0.0.1 --port 8000 ) 
    ( cd apps/web && supervise web npx next start -p 3000 )
    [ "${AURORA_LEARNING:-1}" = 1 ] && supervise learning "$PY" scripts/learning_loop.py --minutes "${AURORA_LEARNING_MINUTES:-2}"
    sleep 1; echo "started; credentials: backend/data/live-credentials; web http://localhost:3000"; wait ;;
  stop)
    [ -f "$RUN/pids" ] && while read -r p; do kill -TERM -- "-$p" 2>/dev/null || kill "$p" 2>/dev/null; done < "$RUN/pids"; rm -f "$RUN/pids"
    pkill -f "uvicorn aurora.main" ; pkill -f "next start -p 3000"; pkill -f mlx_lm.server; echo stopped ;;
  status) for p in 8000 3000 8080; do lsof -ti :$p >/dev/null 2>&1 && echo "$p up" || echo "$p down"; done ;;
esac
