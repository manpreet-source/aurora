"""Alembic: upgrade/downgrade on SQLite and model/migration parity."""
from __future__ import annotations

import contextlib
import importlib
from pathlib import Path

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory
from aurora.db import Base
from aurora.modules import MODULES
from sqlalchemy import create_engine, inspect

BACKEND = Path(__file__).resolve().parents[2]


def _cfg(url: str) -> Config:
    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND / "alembic"))
    cfg.set_main_option("sqlalchemy.url", url.replace("%", "%%"))
    return cfg


@pytest.fixture
def db_url(tmp_path: Path) -> str:
    return f"sqlite:///{tmp_path / 'mig.db'}"


def _is_prod_table(name: str) -> bool:
    """Other tests register throwaway tables on the shared metadata; only module-owned tables are migrated."""
    return not (name.startswith(("scaffold_test_", "rbac_test_")) or "_test_" in name)


def _prod_metadata():
    from sqlalchemy import MetaData
    md = MetaData()
    for t in Base.metadata.sorted_tables:
        if _is_prod_table(t.name):
            t.to_metadata(md)
    return md


def _all_models() -> None:
    for m in MODULES:
        with contextlib.suppress(ModuleNotFoundError):
            importlib.import_module(f"aurora.{m.name}.models")
    importlib.import_module("aurora.idempotency")


def test_single_head() -> None:
    assert len(ScriptDirectory.from_config(_cfg("sqlite://")).get_heads()) == 1


def test_upgrade_matches_models_and_downgrade_clears(db_url: str) -> None:
    _all_models()
    cfg = _cfg(db_url)
    md = _prod_metadata()
    command.upgrade(cfg, "head")
    engine = create_engine(db_url)
    try:
        tables = set(inspect(engine).get_table_names()) - {"alembic_version"}
        assert tables == set(md.tables)
        with engine.connect() as conn:
            diff = compare_metadata(MigrationContext.configure(conn, opts={"compare_type": True}), md)
        assert diff == [], f"models drifted from migrations; generate a new revision: {diff}"
        command.downgrade(cfg, "base")
        assert set(inspect(engine).get_table_names()) - {"alembic_version"} == set()
        command.upgrade(cfg, "head")  # re-upgrade works
    finally:
        engine.dispose()


def test_postgres_ddl_compiles_from_metadata() -> None:
    """No DB connection: compile every table + index DDL with the PostgreSQL dialect."""
    from sqlalchemy.dialects import postgresql
    from sqlalchemy.schema import CreateIndex, CreateTable

    _all_models()
    md = _prod_metadata()
    dialect = postgresql.dialect()
    assert len(md.tables) > 100
    for table in md.sorted_tables:
        ddl = str(CreateTable(table).compile(dialect=dialect))
        assert "CREATE TABLE" in ddl
        assert "UUID" in ddl  # UUID ids are native, not CHAR(32)
        for idx in table.indexes:
            str(CreateIndex(idx).compile(dialect=dialect))


def test_postgres_offline_migration_sql(capsys: pytest.CaptureFixture[str]) -> None:
    """Offline `upgrade head --sql` against the postgresql dialect renders without a connection."""
    _all_models()
    command.upgrade(_cfg("postgresql+psycopg://u:p@localhost/none"), "head", sql=True)
    out = capsys.readouterr().out
    assert "CREATE TABLE audit_event" in out
    assert "CREATE TABLE agent_definition" in out
    assert "INSERT INTO alembic_version" in out


def test_every_model_table_is_migrated(db_url: str) -> None:
    _all_models()
    command.upgrade(_cfg(db_url), "head")
    engine = create_engine(db_url)
    try:
        migrated = set(inspect(engine).get_table_names())
    finally:
        engine.dispose()
    missing = set(_prod_metadata().tables) - migrated
    assert not missing, f"tables without a migration: {sorted(missing)}"
