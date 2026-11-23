#!/usr/bin/env bash
# UNVERIFIED: written but never executed against a PostgreSQL server (none available in the dev environment).
# Restores a dump into a NEW scratch database (default). Usage:
#   PGHOST=... PGUSER=... scripts/restore_postgres.sh <dump[.enc]> <new-database-name>
# Refuses to restore into an existing database; point the app at it only after checking the printed table counts.
set -euo pipefail
for c in pg_restore createdb psql; do command -v "$c" >/dev/null || { echo "$c not found" >&2; exit 127; }; done
SRC="${1:?usage: $0 <dump[.enc]> <new-database-name>}"; DB="${2:?new database name}"
[ -f "$SRC.sha256" ] && ( cd "$(dirname "$SRC")" && shasum -a 256 -c "$(basename "$SRC").sha256" )
TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT; umask 077
D="$SRC"
if [[ "$SRC" == *.enc ]]; then
  : "${AURORA_BACKUP_PASSPHRASE:?set AURORA_BACKUP_PASSPHRASE to decrypt}"
  D="$TMP/dump"; openssl enc -d -aes-256-cbc -pbkdf2 -pass env:AURORA_BACKUP_PASSPHRASE -in "$SRC" -out "$D"
fi
if psql -d postgres -Atc "select 1 from pg_database where datname='$DB'" | grep -q 1; then
  echo "database $DB already exists; refusing to overwrite" >&2; exit 2
fi
createdb "$DB"
pg_restore --no-owner --dbname "$DB" "$D"
psql -d "$DB" -Atc "select relname, n_live_tup from pg_stat_user_tables order by relname" | head -50
