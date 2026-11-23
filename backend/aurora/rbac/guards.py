"""Authorization dependencies and grant checks. The model/client is never the authority on permissions."""

from __future__ import annotations

from collections.abc import Callable, Iterable

from ..contracts.common import AuthContext
from ..deps import require_permissions
from ..errors import Forbidden


def require_permission(permission: str) -> Callable[..., AuthContext]:
    """FastAPI dependency: caller must hold `permission` (or '*'). Unknown permission names are not special-cased:
    a typo simply denies everyone except owners, i.e. fails closed."""
    return require_permissions(permission)


def can_grant(ctx: AuthContext, permissions: Iterable[str]) -> bool:
    """A caller may only hand out permissions they hold; '*' is grantable only by a '*' holder."""
    return all(ctx.can(p) for p in permissions)


def ensure_can_grant(ctx: AuthContext, permissions: Iterable[str], *, what: str) -> None:
    missing = sorted(p for p in set(permissions) if not ctx.can(p))
    if missing:
        raise Forbidden(f"Cannot grant {what}: you do not hold these permissions",
                        details={"missing": missing}, code="permission_denied")
