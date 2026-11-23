"""Generate RLS SQL from SQLAlchemy metadata so no tenant-scoped table is missed.

A table is tenant-scoped when it has a `tenant_id` column. Every such table gets ENABLE + FORCE ROW LEVEL SECURITY and one
`aurora_tenant_isolation` policy (USING + WITH CHECK). A missing/empty `app.tenant_id` setting evaluates to NULL, so the
policy matches no rows (fail closed). The SQL has NEVER been executed against Postgres.
"""

from __future__ import annotations

from sqlalchemy import MetaData
from sqlalchemy.dialects import postgresql

from ..contracts.rls import RlsScriptOut, RlsStatusOut

POLICY_NAME = "aurora_tenant_isolation"
SETTING = "app.tenant_id"
_PREP = postgresql.dialect().identifier_preparer  # type: ignore[no-untyped-call]


def tenant_tables(metadata: MetaData) -> list[str]:
    return sorted(t.name for t in metadata.tables.values() if "tenant_id" in t.c)


def global_tables(metadata: MetaData) -> list[str]:
    return sorted(t.name for t in metadata.tables.values() if "tenant_id" not in t.c)


def _predicate() -> str:
    return f"tenant_id = NULLIF(current_setting('{SETTING}', true), '')::uuid"


def table_statements(table: str) -> list[str]:
    q = _PREP.quote(table)
    pred = _predicate()
    return [
        f"ALTER TABLE {q} ENABLE ROW LEVEL SECURITY;",
        f"ALTER TABLE {q} FORCE ROW LEVEL SECURITY;",
        f"DROP POLICY IF EXISTS {POLICY_NAME} ON {q};",
        f"CREATE POLICY {POLICY_NAME} ON {q} USING ({pred}) WITH CHECK ({pred});",
    ]


def generate_script(metadata: MetaData) -> RlsScriptOut:
    tables = tenant_tables(metadata)
    lines = [
        "-- AURORA row-level security. GENERATED from SQLAlchemy metadata. UNEXECUTED against real Postgres.",
        f"-- Per-request binding: SELECT set_config('{SETTING}', '<tenant uuid>', true);  (transaction-local)",
        "-- Unset/empty setting => NULL => no rows visible or writable (fail closed).",
        "-- FORCE applies policies to the table owner too; maintenance/migration roles need BYPASSRLS.",
        "BEGIN;",
    ]
    for t in tables:
        lines.append(f"-- {t}")
        lines.extend(table_statements(t))
    lines.append("COMMIT;")
    globals_ = global_tables(metadata)
    warnings = [
        "UNEXECUTED: this script has never been run against a real PostgreSQL instance.",
        "Auth lookups made before a tenant is known (login by email, token refresh) must use a BYPASSRLS role or a "
        "dedicated SECURITY DEFINER function; otherwise they see no rows under FORCE RLS.",
        f"{len(globals_)} table(s) without tenant_id get no policy: {', '.join(globals_) or 'none'}.",
    ]
    return RlsScriptOut(sql="\n".join(lines) + "\n", tables=tables, executed_against_postgres=False, warnings=warnings)


def policy_tables_in_sql(sql: str) -> list[str]:
    """Tables for which the SQL contains a CREATE POLICY (used for coverage; parses our own output)."""
    out: set[str] = set()
    for line in sql.splitlines():
        if line.startswith("CREATE POLICY "):
            rest = line.split(" ON ", 1)[1].split(" USING", 1)[0].strip()
            out.add(rest.strip('"').replace('""', '"'))
    return sorted(out)


def build_status(metadata: MetaData, *, dialect: str, binding_enabled: bool) -> RlsStatusOut:
    tables = tenant_tables(metadata)
    covered = policy_tables_in_sql(generate_script(metadata).sql)
    return RlsStatusOut(dialect=dialect, active=dialect == "postgresql" and binding_enabled, tenant_tables=tables,
                        tables_with_policy=covered, missing_policy=sorted(set(tables) - set(covered)))
