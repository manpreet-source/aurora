"""audit contract. Append-only, hash-chained per tenant. No update/delete route or ORM path exists."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from .common import Schema

GENESIS_HASH = "0" * 64
# hash = sha256( prev_hash + "|" + canonical_json({seq, tenant_id, ts, actor_id, action, resource_type,
#                                                  resource_id, outcome, details, request_id}) )
# canonical_json = json.dumps(obj, sort_keys=True, separators=(",", ":"), default=str)


class AuditEventOut(Schema):
    id: uuid.UUID
    seq: int  # monotonically increasing per tenant, starting at 1
    ts: datetime
    actor_id: uuid.UUID | None
    action: str  # dotted verb, e.g. "auth.login", "task.cancel", "security.stop.engage"
    resource_type: str | None
    resource_id: str | None
    outcome: str  # success | failure | denied
    details: dict[str, Any]
    request_id: str | None
    prev_hash: str
    hash: str


class AuditVerifyOut(Schema):
    valid: bool
    checked: int
    first_broken_seq: int | None = None
    head_hash: str
