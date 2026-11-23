"""Where user->role assignments live. core_auth owns the users table; rbac reaches it through this seam."""

from __future__ import annotations

import uuid
from typing import Protocol

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..errors import Unavailable


class UserRoleStore(Protocol):
    def get_roles(self, db: Session, tenant_id: uuid.UUID, user_id: uuid.UUID) -> list[str] | None:
        """Roles of the user, or None if the user does not exist in that tenant."""

    def set_roles(self, db: Session, tenant_id: uuid.UUID, user_id: uuid.UUID, roles: list[str]) -> None: ...

    def count_active_with_role(self, db: Session, tenant_id: uuid.UUID, role: str,
                               *, exclude_user: uuid.UUID | None = None) -> int: ...


class CoreAuthStore:
    """Default store: `aurora.core_auth.models.User` (columns id, tenant_id, roles: list[str], is_active)."""

    @staticmethod
    def _user_model():  # noqa: ANN205
        try:
            from ..core_auth.models import User  # lazy: L2 module, may be absent
        except ImportError as exc:
            raise Unavailable("User store (core_auth) is not available", code="unavailable") from exc
        return User

    def get_roles(self, db: Session, tenant_id: uuid.UUID, user_id: uuid.UUID) -> list[str] | None:
        user = self._user_model()
        row = db.execute(select(user).where(user.id == user_id, user.tenant_id == tenant_id)).scalar_one_or_none()
        return None if row is None else list(row.roles or [])

    def set_roles(self, db: Session, tenant_id: uuid.UUID, user_id: uuid.UUID, roles: list[str]) -> None:
        user = self._user_model()
        row = db.execute(select(user).where(user.id == user_id, user.tenant_id == tenant_id)).scalar_one()
        row.roles = list(roles)
        db.flush()

    def count_active_with_role(self, db: Session, tenant_id: uuid.UUID, role: str,
                               *, exclude_user: uuid.UUID | None = None) -> int:
        user = self._user_model()
        rows = db.execute(select(user).where(user.tenant_id == tenant_id)).scalars().all()
        return sum(1 for u in rows if role in (u.roles or []) and getattr(u, "is_active", True)
                   and u.id != exclude_user)


_store: UserRoleStore = CoreAuthStore()


def get_store() -> UserRoleStore:
    return _store


def set_store(store: UserRoleStore | None) -> None:
    """Swap the store (tests, alternative identity backends). None restores the core_auth default."""
    global _store
    _store = store or CoreAuthStore()
