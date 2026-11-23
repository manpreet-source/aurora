"""rls contract: Postgres row-level-security policy generation status. UNEXECUTED against real Postgres."""

from __future__ import annotations

from pydantic import Field

from .common import Schema


class RlsStatusOut(Schema):
    dialect: str  # sqlite | postgresql
    active: bool  # True only when running on Postgres AND the per-request SET app.tenant_id helper is enabled
    tenant_tables: list[str]
    tables_with_policy: list[str]
    missing_policy: list[str]  # must be empty (enforced by a unit test)
    executed_against_postgres: bool = False  # honest constant: no Postgres exists in this environment
    note: str = "Policies are generated from SQLAlchemy metadata; the SQL has never been executed against Postgres."


class RlsScriptOut(Schema):
    sql: str
    tables: list[str]
    executed_against_postgres: bool = False
    warnings: list[str] = Field(default_factory=list)
