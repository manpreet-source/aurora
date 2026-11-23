"""Provider API keys must never leave the server in any response, log, audit row or repr."""

from __future__ import annotations

import logging

import pytest
from aurora.contracts.gateway import ProviderCreate
from fastapi.testclient import TestClient

SECRET = "sk-TEST-SECRET-9f8e7d6c5b4a39281706"


def _create(c: TestClient, **extra):  # noqa: ANN003, ANN202
    body = {"name": "p1", "kind": "openai_compatible", "base_url": "http://127.0.0.1:9/v1", "api_key": SECRET, **extra}
    return c.post("/api/v1/providers", json=body)


def test_create_get_list_never_return_key(authed_client: TestClient) -> None:
    r = _create(authed_client)
    if r.status_code == 422 and "kind" in r.text:
        pytest.skip(f"provider kind unsupported: {r.text}")
    assert r.status_code == 201, r.text
    pid = r.json()["id"]
    assert r.json()["has_api_key"] is True
    for resp in (r, authed_client.get(f"/api/v1/providers/{pid}"), authed_client.get("/api/v1/providers")):
        assert SECRET not in resp.text
        assert "api_key" not in resp.json() if isinstance(resp.json(), dict) else True


def test_update_does_not_echo_key(authed_client: TestClient) -> None:
    r = _create(authed_client)
    assert r.status_code == 201, r.text
    pid = r.json()["id"]
    r2 = authed_client.patch(f"/api/v1/providers/{pid}", json={"api_key": SECRET + "-rotated", "name": "p2"})
    assert r2.status_code == 200, r2.text
    assert "-rotated" not in r2.text and SECRET not in r2.text


def test_secret_in_config_is_rejected(authed_client: TestClient) -> None:
    r = _create(authed_client, config={"api_key": "x"})
    assert r.status_code in (400, 422)
    assert "x\"" not in r.text or SECRET not in r.text


def test_key_encrypted_at_rest_and_not_in_audit(authed_client: TestClient, db) -> None:  # noqa: ANN001
    from aurora.gateway_providers.models import ProviderRow
    from sqlalchemy import select, text

    assert _create(authed_client).status_code == 201
    row = db.execute(select(ProviderRow).where(ProviderRow.name == "p1")).scalars().first()
    assert row is not None and row.api_key_encrypted
    assert SECRET not in row.api_key_encrypted
    # whole-database sweep: the plaintext must not appear in any text column of any table (audit included)
    for (table,) in db.execute(text("SELECT name FROM sqlite_master WHERE type='table'")).all():
        for r in db.execute(text(f'SELECT * FROM "{table}"')).all():  # noqa: S608  # nosec B608 - test-only, names from sqlite_master
            assert SECRET not in repr(tuple(r)), table


def test_audit_endpoint_has_no_secret(authed_client: TestClient) -> None:
    assert _create(authed_client).status_code == 201
    r = authed_client.get("/api/v1/audit")
    if r.status_code == 200:
        assert SECRET not in r.text


def test_not_logged(authed_client: TestClient, caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.DEBUG):
        r = _create(authed_client)
        assert r.status_code == 201
        pid = r.json()["id"]
        authed_client.post(f"/api/v1/providers/{pid}/test")
    assert SECRET not in caplog.text


def test_schema_repr_hides_key() -> None:
    body = ProviderCreate(name="x", kind="openai_compatible", api_key=SECRET)  # type: ignore[arg-type]
    assert SECRET not in repr(body)
