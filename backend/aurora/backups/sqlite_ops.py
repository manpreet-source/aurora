"""SQLite online backup (sqlite3 backup API), row counting and in-place restore."""

from __future__ import annotations

import sqlite3
import time
from pathlib import Path

from sqlalchemy.engine import Engine


def is_sqlite(engine: Engine) -> bool:
    return engine.dialect.name == "sqlite"


def snapshot(engine: Engine, dest: Path) -> None:
    """Consistent online copy of the live database into `dest` (works with open connections / in-memory DBs)."""
    raw = engine.raw_connection()
    try:
        src: sqlite3.Connection = raw.driver_connection  # type: ignore[assignment]
        dst = sqlite3.connect(dest)
        try:
            src.backup(dst)
        finally:
            dst.close()
    finally:
        raw.close()


def table_counts_conn(conn: sqlite3.Connection) -> dict[str, int]:
    names = [r[0] for r in conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
    return {n: int(conn.execute('SELECT COUNT(*) FROM "' + n.replace('"', '""') + '"').fetchone()[0]) for n in names}  # noqa: S608  # nosec B608 - table name comes from sqlite_master and is identifier-quoted


def table_counts_file(path: Path) -> dict[str, int]:
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        return table_counts_conn(conn)
    finally:
        conn.close()


def integrity_ok(path: Path) -> bool:
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        return conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    finally:
        conn.close()


def table_counts_engine(engine: Engine) -> dict[str, int]:
    raw = engine.raw_connection()
    try:
        return table_counts_conn(raw.driver_connection)  # type: ignore[arg-type]
    finally:
        raw.close()


def overwrite_live(engine: Engine, source_db: Path, *, timeout: float = 15.0) -> None:
    """Replace the live database content with `source_db` using the backup API (destination = live connection).

    Bounded: if another connection holds the write lock past `timeout` seconds the call raises instead of spinning
    forever on SQLITE_BUSY. Callers must have ended their own transaction first."""
    src = sqlite3.connect(f"file:{source_db}?mode=ro", uri=True)
    raw = engine.raw_connection()
    deadline = time.monotonic() + timeout

    def _progress(status: int, remaining: int, total: int) -> None:
        if time.monotonic() > deadline:
            raise TimeoutError(f"restore timed out after {timeout}s waiting for the database write lock")

    try:
        src.backup(raw.driver_connection, pages=256, progress=_progress, sleep=0.05)  # type: ignore[arg-type]
    finally:
        raw.close()
        src.close()


def diff_counts(expected: dict[str, int], got: dict[str, int]) -> dict[str, tuple[int, int]]:
    return {t: (expected.get(t, 0), got.get(t, 0)) for t in sorted(set(expected) | set(got))
            if expected.get(t, 0) != got.get(t, 0)}
