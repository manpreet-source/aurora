"""Alembic env. Production schema is managed by migrations; dev/test may use create_all (AURORA_AUTO_CREATE_TABLES).

URL precedence: `config.set_main_option("sqlalchemy.url", ...)` (tests/programmatic) > `-x url=...` > AURORA_DATABASE_URL.
"""
from __future__ import annotations

import contextlib
import importlib

from alembic import context
from aurora.config import Settings
from aurora.db import Base, schema_connect_args
from aurora.modules import MODULES
from sqlalchemy import create_engine, text

for _m in MODULES:
    with contextlib.suppress(ModuleNotFoundError):
        importlib.import_module(f"aurora.{_m.name}.models")
importlib.import_module("aurora.idempotency")

config = context.config
url = config.get_main_option("sqlalchemy.url") or context.get_x_argument(as_dictionary=True).get("url") \
    or Settings().database_url


def include_object(obj, name, type_, reflected, compare_to):  # noqa: ANN001
    """Skip throwaway tables that tests register on the shared metadata."""
    return not (type_ == "table" and name is not None and "_test_" in name)


def render_item(type_, obj, autogen_context):  # noqa: ANN001
    """Render app TypeDecorators as their portable SQLAlchemy base so migrations never import app code."""
    if type_ == "type" and type(obj).__module__.startswith("aurora."):
        impl = obj.impl
        return f"sa.{type(impl).__name__}(timezone=True)" if type(impl).__name__ == "DateTime" else False
    return False


is_sqlite = url.startswith("sqlite")
opts = {"target_metadata": Base.metadata, "compare_type": True, "include_object": include_object, "render_item": render_item, "render_as_batch": is_sqlite}

if context.is_offline_mode():
    context.configure(url=url, literal_binds=True, dialect_opts={"paramstyle": "named"}, **opts)
    with context.begin_transaction():
        context.run_migrations()
else:
    schema = None if is_sqlite else (Settings().database_schema or None)
    engine = create_engine(url, connect_args=schema_connect_args(schema))
    try:
        with engine.connect() as conn:
            if schema:  # isolated schema: create it (additive, IF NOT EXISTS) so alembic_version lands inside it
                conn.execute(text(f'CREATE SCHEMA IF NOT EXISTS "{schema}"'))
                conn.commit()
            context.configure(connection=conn, **opts)
            with context.begin_transaction():
                context.run_migrations()
    finally:
        engine.dispose()
