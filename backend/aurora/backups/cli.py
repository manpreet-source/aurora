"""File-level CLI (no API/DB records): `python -m aurora.backups.cli create|verify|restore ...` for SQLite files.

Uses the same online-backup + Fernet format as the API. The key comes from AURORA_ENCRYPTION_KEY / AURORA_SECRET_KEY.
`restore` writes a NEW file and refuses to overwrite an existing one (in-place restore is API-only: approval + STOP).
"""

from __future__ import annotations

import argparse
import sqlite3
import sys
import tempfile
from pathlib import Path

from sqlalchemy import create_engine

from ..config import Settings
from . import crypto, sqlite_ops


def _create(db: Path, out: Path, encrypt: bool, settings: Settings) -> int:
    eng = create_engine(f"sqlite:///{db}")
    with tempfile.TemporaryDirectory() as tmp:
        snap = Path(tmp) / "s.db"
        sqlite_ops.snapshot(eng, snap)
        if not sqlite_ops.integrity_ok(snap):
            print("integrity_check failed", file=sys.stderr)
            return 1
        counts = sqlite_ops.table_counts_file(snap)
        if encrypt:
            crypto.encrypt_file(snap, out, crypto.backup_fernet(settings))
        else:
            out.write_bytes(snap.read_bytes())
    print(f"backup written: {out} sha256={crypto.sha256_file(out)} tables={len(counts)} rows={sum(counts.values())}")
    return 0


def _restore(src: Path, dest: Path, settings: Settings) -> int:
    if dest.exists():
        print(f"refusing to overwrite {dest}", file=sys.stderr)
        return 2
    if crypto.is_encrypted_file(src):
        crypto.decrypt_file(src, dest, crypto.backup_fernet(settings))
    else:
        dest.write_bytes(src.read_bytes())
    try:
        counts = sqlite_ops.table_counts_file(dest)
        ok = sqlite_ops.integrity_ok(dest)
    except sqlite3.DatabaseError as exc:
        print(f"restored file is not a valid SQLite database: {exc}", file=sys.stderr)
        return 1
    print(f"restored to {dest}: integrity={'ok' if ok else 'FAILED'} tables={len(counts)} rows={sum(counts.values())}")
    return 0 if ok else 1


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="aurora.backups.cli")
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("create")
    c.add_argument("db", type=Path)
    c.add_argument("out", type=Path)
    c.add_argument("--no-encrypt", action="store_true")
    r = sub.add_parser("restore")
    r.add_argument("backup", type=Path)
    r.add_argument("dest", type=Path)
    a = ap.parse_args(argv)
    settings = Settings()
    if a.cmd == "create":
        return _create(a.db, a.out, not a.no_encrypt, settings)
    return _restore(a.backup, a.dest, settings)


if __name__ == "__main__":
    raise SystemExit(main())
