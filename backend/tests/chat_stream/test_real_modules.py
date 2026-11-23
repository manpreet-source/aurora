"""End-to-end with the real sibling modules (conversations, gateway local fallback, security, memory)."""

from __future__ import annotations

import pytest
from aurora.sse import parse_sse


@pytest.fixture
def real(authed_client):
    """Real conversations/gateway/security/memory modules; only auth is overridden (the real cookie flow hits an
    observability logging bug outside this module: KeyError 'tenant_id' in LogRecord)."""
    if authed_client.get("/api/v1/conversations").status_code != 200:
        pytest.skip("conversations not available")
    return authed_client


def test_stream_retry_export_with_real_modules(real):
    r = real.post("/api/v1/chat/stream", json={"message": "Hello Aurora"})
    assert r.status_code == 200, r.text
    ev = parse_sse(r.text)
    assert ev[0]["event"] == "meta" and ev[-1]["event"] == "done"
    meta = ev[0]["data"]
    assert meta["simulated"] is True  # no real provider configured: honest fallback
    msgs = real.get(f"/api/v1/conversations/{meta['conversation_id']}/messages").json()["items"]
    assert [m["role"] for m in msgs] == ["user", "assistant"] and msgs[1]["status"] == "complete"
    assert msgs[1]["simulated"] is True and msgs[1]["content"]
    fb = real.post(f"/api/v1/chat/messages/{meta['assistant_message_id']}/feedback", json={"rating": "up"})
    assert fb.status_code == 200
    rr = real.post(f"/api/v1/chat/messages/{meta['assistant_message_id']}/retry")
    assert parse_sse(rr.text)[-1]["event"] == "done"
    exp = real.get(f"/api/v1/chat/conversations/{meta['conversation_id']}/export")
    assert exp.status_code == 200 and "Hello Aurora" in exp.text
