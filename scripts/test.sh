#!/usr/bin/env bash
# Run backend tests, then web typecheck + tests. Usage: scripts/test.sh [pytest args]
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
(cd "$ROOT/backend" && "$ROOT/.venv/bin/pytest" "$@")
(cd "$ROOT/apps/web" && npm run -s typecheck && npm test -s)
