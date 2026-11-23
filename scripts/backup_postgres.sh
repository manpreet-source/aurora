#!/usr/bin/env bash
# UNVERIFIED: written but never executed against a PostgreSQL server (none available in the dev environment).
# Usage: PGHOST=... PGUSER=... PGDATABASE=... [PGPASSWORD via ~/.pgpass or env] scripts/backup_postgres.sh <out-dir> [keep-last]
# Creates <out-dir>/aurora-<UTC timestamp>.dump (pg_dump custom format), encrypts it with openssl AES-256-CBC+PBKDF2 when
# AURORA_BACKUP_PASSPHRASE is set (the API's Fernet format is NOT used here), writes a .sha256, and rotates old files.
set -euo pipefail
command -v pg_dump >/dev/null || { echo "pg_dump not found" >&2; exit 127; }
OUT="${1:?usage: $0 <out-dir> [keep-last]}"; KEEP="${2:-7}"
: "${PGDATABASE:?set PGDATABASE (and PGHOST/PGUSER/PGPASSWORD as needed)}"
mkdir -p "$OUT"; umask 077
TS="$(date -u +%Y%m%dT%H%M%SZ)"; F="$OUT/aurora-$TS.dump"
pg_dump --format=custom --no-owner --file "$F"
if [ -n "${AURORA_BACKUP_PASSPHRASE:-}" ]; then
  openssl enc -aes-256-cbc -pbkdf2 -salt -pass env:AURORA_BACKUP_PASSPHRASE -in "$F" -out "$F.enc"
  rm -f "$F"; F="$F.enc"
else
  echo "WARNING: AURORA_BACKUP_PASSPHRASE not set; dump is NOT encrypted" >&2
fi
( cd "$OUT" && shasum -a 256 "$(basename "$F")" > "$(basename "$F").sha256" )
echo "wrote $F"
# retention: keep the newest $KEEP dumps
ls -1t "$OUT"/aurora-*.dump* 2>/dev/null | grep -v '\.sha256$' | tail -n +"$((KEEP + 1))" | while read -r old; do rm -f "$old" "$old.sha256"; done
