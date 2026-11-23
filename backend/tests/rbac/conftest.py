"""RBAC test fixtures: a stub user table + store (core_auth may not be loaded) and role-bound clients."""

from __future__ import annotations

import uuid
from collections.abc import Callable, Iterator
from typing import Any

import pytest
from aurora.contracts.common import AuthContext
from aurora.db import Base, IdMixin, TenantMixin
from aurora.rbac import store as rbac_store
from sqlalchemy import JSON, select
from sqlalchemy.orm import Mapped, Session, mapped_column


class StubUser(Base, IdMixin, TenantMixin):
    __tablename__ = "rbac_test_user"
    roles: Mapped[list[Any]] = mapped_column(JSON, default=list)
    is_active: Mapped[bool] = mapped_column(default=True)


class StubStore:
    def get_roles(self, db: Session, tenant_id: uuid.UUID, user_id: uuid.UUID) -> list[str] | None:
        u = db.execute(select(StubUser).where(StubUser.id == user_id, StubUser.tenant_id == tenant_id)).scalar_one_or_none()
        return None if u is None else list(u.roles)

    def set_roles(self, db: Session, tenant_id: uuid.UUID, user_id: uuid.UUID, roles: list[str]) -> None:
        u = db.execute(select(StubUser).where(StubUser.id == user_id, StubUser.tenant_id == tenant_id)).scalar_one()
        u.roles = list(roles)
        db.flush()

    def count_active_with_role(self, db: Session, tenant_id: uuid.UUID, role: str,
                               *, exclude_user: uuid.UUID | None = None) -> int:
        rows = db.execute(select(StubUser).where(StubUser.tenant_id == tenant_id)).scalars().all()
        return sum(1 for u in rows if role in u.roles and u.is_active and u.id != exclude_user)


@pytest.fixture(autouse=True)
def _stub_store() -> Iterator[None]:
    rbac_store.set_store(StubStore())
    yield
    rbac_store.set_store(None)


@pytest.fixture
def add_user(session_factory: Any) -> Callable[..., uuid.UUID]:
    def _add(tenant_id: uuid.UUID, roles: list[str], *, active: bool = True) -> uuid.UUID:
        with session_factory() as s:
            u = StubUser(tenant_id=tenant_id, roles=roles, is_active=active)
            s.add(u)
            s.commit()
            return u.id
    return _add


@pytest.fixture
def ctx_for(make_ctx: Callable[..., AuthContext]) -> Callable[..., AuthContext]:
    return make_ctx
