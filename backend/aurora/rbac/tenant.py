"""Tenant-isolation helpers shared by modules (explicit checks on top of the automatic session filter)."""

from __future__ import annotations

import uuid
from typing import Any, TypeVar

from sqlalchemy import Select, select
from sqlalchemy.orm import Session

from ..contracts.common import AuthContext
from ..errors import Forbidden, NotFound

T = TypeVar("T")


def assert_same_tenant(ctx: AuthContext, tenant_id: uuid.UUID | None) -> None:
    """Raise tenant_mismatch unless `tenant_id` is the caller's tenant."""
    if tenant_id != ctx.tenant_id:
        raise Forbidden("Resource belongs to another tenant", code="tenant_mismatch")


def scoped(stmt: Select[Any], model: Any, ctx: AuthContext) -> Select[Any]:
    """Append an explicit tenant filter to a select."""
    return stmt.where(model.tenant_id == ctx.tenant_id)


def get_in_tenant(db: Session, model: type[T], ctx: AuthContext, obj_id: uuid.UUID, *, what: str = "Resource") -> T:
    """Fetch by id within the caller's tenant; other tenants' rows are indistinguishable from missing (404)."""
    row = db.execute(select(model).where(model.id == obj_id, model.tenant_id == ctx.tenant_id)).scalar_one_or_none()  # type: ignore[attr-defined]
    if row is None:
        raise NotFound(f"{what} not found")
    return row
