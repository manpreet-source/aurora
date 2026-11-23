#!/usr/bin/env bash
# Restore a backup into a NEW scratch file and print row counts. Usage: scripts/restore_sqlite.sh <backup-file> <new-db-file>
# Never overwrites. In-place restore is only available through the API (bound approval + STOP).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
[ $# -eq 2 ] || { echo "usage: $0 <backup-file> <new-db-file>" >&2; exit 64; }
cd "$ROOT/backend"
exec "$ROOT/.venv/bin/python" -m aurora.backups.cli restore "$1" "$2"
