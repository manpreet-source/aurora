from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest
from aurora.contracts.common import AuthContext
from fastapi.testclient import TestClient

P = "/api/v1/sandbox"


@pytest.fixture(autouse=True)
def _need_sandbox(client: TestClient) -> None:
    if client.get(f"{P}/capabilities").status_code == 404:
        pytest.skip("sandbox module not loaded")


def body(code: str, **kw: Any) -> dict[str, Any]:
    return {"code": code, "purpose": "manual", **kw}


@pytest.fixture
def post_run(authed_client: TestClient, as_user: Callable[..., None], owner_ctx: AuthContext,
             make_ctx: Callable[..., AuthContext]) -> Callable[..., Any]:
    """POST /runs as the HTTP API really behaves: manual purpose, bound approval by a different approver."""
    def _p(code: str, **kw: Any) -> Any:
        b = body(code, **kw)
        r = authed_client.post(f"{P}/runs", json=b)
        if r.status_code != 409 or r.json().get("error", {}).get("code") != "approval_required":
            return r
        aid = r.json()["error"]["details"]["approval_id"]
        as_user(make_ctx(["owner"]))
        authed_client.post(f"/api/v1/security/approvals/{aid}/decide", json={"decision": "approve"})
        as_user(owner_ctx)
        return authed_client.post(f"{P}/runs", json=b | {"approval_id": aid})
    return _p


@pytest.fixture
def other_tenant_ctx(make_ctx: Callable[..., AuthContext], tenant_b: Any) -> AuthContext:
    return make_ctx(["owner"], tenant_id=tenant_b)
