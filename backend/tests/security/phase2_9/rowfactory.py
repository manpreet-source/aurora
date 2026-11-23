"""Generic junk-row factory for tenant-owned ORM models (isolation tests only: values are placeholders, never data)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

import sqlalchemy as sa
from aurora.db import Base, TenantMixin
from sqlalchemy.orm import Session

_NOW = datetime(2026, 1, 1, tzinfo=UTC)


def _table_models() -> dict[str, type[Any]]:
    return {m.class_.__tablename__: m.class_ for m in Base.registry.mappers}


def _value(col: sa.Column[Any], marker: str) -> Any:
    t = col.type
    if isinstance(t, sa.JSON) or t.__class__.__name__ in {"JSON", "JSONB"}:
        return [] if "list" in str(col.name) or col.name in {"tags", "items", "steps", "history", "files", "tools",
                                                             "authors", "labels", "agents", "outputs"} else {}
    if isinstance(t, sa.Boolean):
        return False
    if isinstance(t, sa.Integer):
        return 1
    if isinstance(t, sa.Float | sa.Numeric):
        return 0.5
    if isinstance(t, sa.DateTime) or t.__class__.__name__ == "UTCDateTime":
        return _NOW
    if isinstance(t, sa.LargeBinary):
        return b"x"
    if isinstance(t, sa.Date):
        return _NOW.date()
    if isinstance(t, sa.Uuid) or t.__class__.__name__ in {"UUID", "Uuid"}:
        return uuid.uuid4()
    if isinstance(t, sa.Enum):
        return t.enums[0]
    if isinstance(t, sa.String | sa.Text):
        n = getattr(t, "length", None)
        return marker[:n] if n else marker
    return marker


def make_row(db: Session, model: type[Any], tenant_id: uuid.UUID, *, marker: str = "x", _seen: tuple[str, ...] = ()) -> Any:
    """Insert one row of `model` for `tenant_id`, creating FK parents first. Returns the instance (flushed)."""
    tables = _table_models()
    values: dict[str, Any] = {}
    for col in model.__table__.columns:
        if col.name == "tenant_id":
            values[col.name] = tenant_id
            continue
        if col.primary_key and col.default is None and col.server_default is None and col.autoincrement is not True:
            values[col.name] = uuid.uuid4() if isinstance(col.type, sa.Uuid) else _value(col, marker)
        if (col.nullable or col.default is not None or col.server_default is not None) and (
                not col.foreign_keys or col.nullable):
            continue
        if col.foreign_keys:
            fk = next(iter(col.foreign_keys))
            parent_table = fk.column.table.name
            parent = tables.get(parent_table)
            if parent is None or parent_table in _seen:
                values[col.name] = uuid.uuid4()
                continue
            ptenant = tenant_id if issubclass(parent, TenantMixin) else None
            p = make_row(db, parent, ptenant, marker=marker, _seen=(*_seen, model.__tablename__)) if ptenant else None
            values[col.name] = getattr(p, fk.column.name) if p is not None else uuid.uuid4()
            continue
        if col.name not in values:
            values[col.name] = _value(col, marker)
    obj = model(**values)
    db.add(obj)
    db.flush()
    return obj


def import_all_models() -> None:
    import contextlib
    import importlib

    from aurora.modules import MODULES

    for spec in MODULES:
        with contextlib.suppress(ImportError):
            importlib.import_module(f"aurora.{spec.name}.models")


def tenant_models(prefixes: tuple[str, ...] | None = None) -> list[type[Any]]:
    import_all_models()
    out = []
    for m in Base.registry.mappers:
        cls = m.class_
        if issubclass(cls, TenantMixin) and (prefixes is None or cls.__module__.split(".")[1] in prefixes):
            out.append(cls)
    return sorted(out, key=lambda c: c.__tablename__)
