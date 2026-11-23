#!/usr/bin/env bash
# SQLite online backup (encrypted unless --no-encrypt). Usage: scripts/backup_sqlite.sh <db-file> <out-file> [--no-encrypt]
# Key: AURORA_ENCRYPTION_KEY or AURORA_SECRET_KEY (same derivation as the API). Verified by backend/tests/backups.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
[ $# -ge 2 ] || { echo "usage: $0 <db-file> <out-file> [--no-encrypt]" >&2; exit 64; }
cd "$ROOT/backend"
exec "$ROOT/.venv/bin/python" -m aurora.backups.cli create "$1" "$2" "${@:3}"
