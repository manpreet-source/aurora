"""Per-request `SET app.tenant_id` helper. No-op on every dialect except PostgreSQL."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import text

from .generator import SETTING


def apply_tenant_setting(connection: Any, tenant_id: uuid.UUID) -> bool:
    """Transaction-local set_config (is_local=true). Returns False (no-op) when the dialect is not PostgreSQL."""
    if connection.dialect.name != "postgresql":
        return False
    connection.execute(text("SELECT set_config(:k, :v, true)"), {"k": SETTING, "v": str(tenant_id)})
    return True
