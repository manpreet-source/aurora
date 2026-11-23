#!/usr/bin/env bash
# Starts the full Aurora stack (Postgres+pgvector, Redis, API with `alembic upgrade head`, web, admin) inside a Codespace.
# Throwaway: random secrets are generated here and kept only in this machine's gitignored .env / .live-credentials.
set -euo pipefail
cd "$(dirname "$0")/.."
LOGDIR=/tmp/aurora-live-log; mkdir -p "$LOGDIR"; LOG="$LOGDIR/start.log"
# Read-only progress page on forwarded port 9999 (private to the codespace owner) so the build can be observed remotely.
(cd "$LOGDIR" && nohup python3 -m http.server 9999 --bind 127.0.0.1 >/dev/null 2>&1 &)
exec > >(tee -a "$LOG") 2>&1
echo "start.sh: $(date -u +%FT%TZ) begin"
if [ ! -f .env ]; then
  {
    echo "POSTGRES_PASSWORD=$(openssl rand -hex 16)"
    echo "AURORA_SECRET_KEY=$(openssl rand -hex 32)"
    echo "AURORA_BOOTSTRAP_ADMIN_EMAIL=admin@example.com"
    echo "AURORA_BOOTSTRAP_ADMIN_PASSWORD=Aa1-$(openssl rand -hex 10)"
    echo "AURORA_BOOTSTRAP_ADMIN_NAME=Live Admin"
    echo "AURORA_BOOTSTRAP_ADMIN_TENANT=Aurora Live"
  } > .env
  chmod 600 .env
fi
docker compose up -d --build postgres redis api web admin
for i in $(seq 1 120); do
  curl -fs http://127.0.0.1:8000/healthz >/dev/null && curl -fs -o /dev/null http://127.0.0.1:3000/login && break
  sleep 5
done
PW=$(grep '^AURORA_BOOTSTRAP_ADMIN_PASSWORD=' .env | cut -d= -f2-)
printf 'email: admin@example.com\npassword: %s\n' "$PW" > .live-credentials
chmod 600 .live-credentials
docker compose ps
echo "READY: open the forwarded port 3000; credentials are in .live-credentials"
