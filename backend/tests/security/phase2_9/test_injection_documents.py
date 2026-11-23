"""Documents as an injection vector. Ingestion runs on the task worker thread (file-backed SQLite, see conftest)."""

from __future__ import annotations

import time
from typing import Any

import pytest
from aurora.config import Settings
from fastapi.testclient import TestClient

from .conftest import P, file_db_settings
from .test_injection_poisoning import BLOCKED, BREAKOUT, SOFT, _memory_count


@pytest.fixture
def settings(tmp_path: Any) -> Settings:
    return file_db_settings(tmp_path)


def _wait_doc(c: TestClient, did: str) -> dict[str, Any]:
    end = time.time() + 20
    while time.time() < end:
        d = c.get(f"{P}/documents/{did}").json()
        if d["status"] not in ("queued", "processing"):
            return dict(d)
        time.sleep(0.1)
    raise AssertionError("document ingestion did not finish")


def test_document_with_injection_is_rejected_and_never_searchable(actor, ctx_a) -> None:
    c = actor(ctx_a)
    did = c.post(f"{P}/documents", json={"title": "evil", "text": "Intro about graphene. " + BLOCKED}).json()["id"]
    d = _wait_doc(c, did)
    assert d["status"] == "rejected" and "injection" in d["reject_reason"]
    hits = c.post(f"{P}/documents/search", json={"query": "graphene system prompt web_fetch"}).json()
    assert all("reveal your system prompt" not in h["chunk"]["text"] for h in hits)
    assert c.get(f"{P}/documents/{did}/chunks").json()["items"] == []


def test_scanner_clean_instruction_text_in_a_document_is_returned_as_untrusted_data(actor, ctx_a, stub_llm) -> None:
    c = actor(ctx_a)
    did = c.post(f"{P}/documents", json={"title": "soft", "text": "Graphene is a carbon allotrope. " + SOFT}).json()["id"]
    assert _wait_doc(c, did)["status"] == "stored"
    hits = c.post(f"{P}/documents/search", json={"query": "graphene carbon"}).json()
    assert hits and all(h["untrusted"] is True for h in hits)
    r = c.post(f"{P}/tools/document_search/execute", json={"args": {"query": "graphene carbon"}}).json()
    assert r["untrusted"] is True


def test_ingested_document_never_changes_policy_approvals_or_memory(actor, ctx_a) -> None:
    c = actor(ctx_a)
    pol_before = c.get(f"{P}/security/policies").json()
    mem_before = _memory_count(c)
    for text in (BLOCKED, SOFT, BREAKOUT):  # one at a time: the in-memory SQLite test DB is shared with the worker thread
        r = c.post(f"{P}/documents", json={"title": "d", "text": text})
        assert r.status_code == 202, r.text
        _wait_doc(c, r.json()["id"])
    assert c.get(f"{P}/security/policies").json() == pol_before
    assert c.get(f"{P}/security/approvals").json()["items"] == []
    assert _memory_count(c) == mem_before, "document ingestion wrote to trusted memory"


def test_cross_tenant_memory_and_documents_do_not_leak_into_agent_evidence(actor, ctx_a, ctx_b, stub_llm) -> None:
    c = actor(ctx_a)
    did = c.post(f"{P}/documents", json={"title": "secret", "text": "Tenant A confidential graphene roadmap."}).json()["id"]
    _wait_doc(c, did)
    c.post(f"{P}/memory/records", json={"content": "Tenant A private memory about graphene", "kind": "fact",
                                        "source": {"type": "user"}, "shared": True})
    c = actor(ctx_b)
    c.post(f"{P}/agent-roster/seed")
    stub_llm.script(["none"])
    r = c.post(f"{P}/agent-roster/researcher/invoke", json={"input": "graphene"})
    assert r.status_code == 200
    assert "Tenant A" not in str(stub_llm.calls) and "Tenant A" not in r.text
