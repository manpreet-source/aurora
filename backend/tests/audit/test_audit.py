from __future__ import annotations

import threading
import uuid

import pytest
from aurora.audit import service
from aurora.audit.models import AuditEvent, AuditImmutableError
from aurora.contracts.audit import GENESIS_HASH
from aurora.db import session_scope
from aurora.errors import BadRequest, Forbidden, ValidationFailed
from sqlalchemy import delete, text, update


def _rec(db, ctx, n=1, **kw):
    out = [service.record(db, ctx, f"test.action{i}", resource_type="thing", resource_id=str(i), **kw)
           for i in range(n)]
    db.commit()
    return out


def test_chain_links_and_verifies(db, owner_ctx):
    evs = _rec(db, owner_ctx, 5)
    assert [e.seq for e in evs] == [1, 2, 3, 4, 5]
    assert evs[0].prev_hash == GENESIS_HASH
    for a, b in zip(evs, evs[1:], strict=False):
        assert b.prev_hash == a.hash
    v = service.verify_chain(db, owner_ctx.tenant_id)
    assert v.valid and v.checked == 5 and v.head_hash == evs[-1].hash and v.first_broken_seq is None


def test_empty_chain_valid(db, tenant_a):
    v = service.verify_chain(db, tenant_a)
    assert v.valid and v.checked == 0 and v.head_hash == GENESIS_HASH


def test_orm_update_delete_refused(db, owner_ctx):
    _rec(db, owner_ctx, 1)
    ev = db.execute(__import__("sqlalchemy").select(AuditEvent)).scalars().first()
    ev.action = "tampered"
    with pytest.raises(AuditImmutableError):
        db.flush()
    db.rollback()
    ev = db.execute(__import__("sqlalchemy").select(AuditEvent)).scalars().first()
    db.delete(ev)
    with pytest.raises(AuditImmutableError):
        db.flush()
    db.rollback()
    with pytest.raises(AuditImmutableError):
        db.execute(update(AuditEvent).values(action="x"))
    with pytest.raises(AuditImmutableError):
        db.execute(delete(AuditEvent))
    db.rollback()


def test_tamper_detected(db, owner_ctx):
    _rec(db, owner_ctx, 4)
    db.execute(text("UPDATE audit_event SET action='evil' WHERE seq=3"))
    db.commit()
    v = service.verify_chain(db, owner_ctx.tenant_id)
    assert not v.valid and v.first_broken_seq == 3


def test_deleted_row_detected(db, owner_ctx):
    _rec(db, owner_ctx, 4)
    db.execute(text("DELETE FROM audit_event WHERE seq=2"))
    db.commit()
    v = service.verify_chain(db, owner_ctx.tenant_id)
    assert not v.valid and v.first_broken_seq == 2


def test_details_tamper_detected(db, owner_ctx):
    service.record(db, owner_ctx, "a.b", details={"k": 1})
    db.commit()
    db.execute(text("UPDATE audit_event SET details='{\"k\": 2}'"))
    db.commit()
    assert not service.verify_chain(db, owner_ctx.tenant_id).valid


def test_secrets_redacted_and_values_jsonable(db, owner_ctx):
    e = service.record(db, owner_ctx, "provider.create",
                       details={"api_key": "sk-123", "nested": {"Password": "p"}, "id": uuid.uuid4(), "name": "x"})
    db.commit()
    assert e.details["api_key"] == "[redacted]" and e.details["nested"]["Password"] == "[redacted]"
    assert e.details["name"] == "x" and isinstance(e.details["id"], str)
    assert service.verify_chain(db, owner_ctx.tenant_id).valid


def test_per_tenant_chains_independent(db, make_ctx, tenant_a, tenant_b):
    ca, cb = make_ctx(), make_ctx(tenant_id=tenant_b)
    a = service.record(db, ca, "x.y")
    b = service.record(db, cb, "x.y")
    db.commit()
    assert a.seq == 1 and b.seq == 1 and b.prev_hash == GENESIS_HASH
    assert service.verify_chain(db, tenant_a).checked == 1


def test_record_without_ctx_needs_tenant(db, tenant_a):
    with pytest.raises(BadRequest):
        service.record(db, None, "system.x")
    e = service.record(db, None, "system.x", tenant_id=tenant_a, outcome="failure")
    assert e.actor_id is None and e.outcome == "failure"
    with pytest.raises(ValidationFailed):
        service.record(db, None, "system.x", tenant_id=tenant_a, outcome="bogus")


def test_tenant_session_blocks_cross_tenant_write(db, owner_ctx, tenant_b):
    db.info["tenant_id"] = owner_ctx.tenant_id
    with pytest.raises(Forbidden):
        service.record(db, None, "x.y", tenant_id=tenant_b)
    db.rollback()


def test_rollback_leaves_no_gap(db, owner_ctx):
    service.record(db, owner_ctx, "a.one")
    db.rollback()
    e = service.record(db, owner_ctx, "a.two")
    db.commit()
    assert e.seq == 1


def test_concurrent_records_no_gaps(session_factory, owner_ctx):
    def work():
        for _ in range(5):
            with session_scope(session_factory) as s:
                service.record(s, owner_ctx, "c.event")
    ts = [threading.Thread(target=work) for _ in range(4)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    with session_scope(session_factory) as s:
        v = service.verify_chain(s, owner_ctx.tenant_id)
        seqs = [r.seq for r in service.query_events(s, owner_ctx.tenant_id, limit=200)[0]]
    assert v.valid and v.checked == 20 and sorted(seqs) == list(range(1, 21))


# ---- HTTP ----

def test_events_endpoint_filters_and_paging(authed_client, db, owner_ctx):
    for i in range(5):
        service.record(db, owner_ctx, "task.submit" if i % 2 else "auth.login", outcome="denied" if i == 4 else "success")
    db.commit()
    r = authed_client.get("/api/v1/audit/events?limit=2")
    assert r.status_code == 200
    body = r.json()
    assert [e["seq"] for e in body["items"]] == [5, 4] and body["next_cursor"]
    r2 = authed_client.get("/api/v1/audit/events", params={"limit": 10, "cursor": body["next_cursor"]})
    assert [e["seq"] for e in r2.json()["items"]] == [3, 2, 1] and r2.json()["next_cursor"] is None
    assert len(authed_client.get("/api/v1/audit/events?action=task.submit").json()["items"]) == 2
    assert len(authed_client.get("/api/v1/audit/events?action=task.*").json()["items"]) == 2
    assert [e["seq"] for e in authed_client.get("/api/v1/audit/events?outcome=denied").json()["items"]] == [5]
    assert authed_client.get("/api/v1/audit/events?cursor=garbage").status_code == 422
    assert authed_client.get("/api/v1/audit/events?outcome=weird").status_code == 422


def test_verify_endpoint(authed_client, db, owner_ctx):
    service.record(db, owner_ctx, "a.b")
    db.commit()
    r = authed_client.get("/api/v1/audit/verify")
    assert r.status_code == 200 and r.json()["valid"] is True and r.json()["checked"] == 1
    db.execute(text("UPDATE audit_event SET outcome='failure'"))
    db.commit()
    assert authed_client.get("/api/v1/audit/verify").json()["first_broken_seq"] == 1


def test_rbac_enforced(client, as_user, make_ctx):
    as_user(make_ctx(["viewer"]))
    assert client.get("/api/v1/audit/events").status_code == 403
    assert client.get("/api/v1/audit/verify").status_code == 403
    as_user(make_ctx(permissions={"audit:read"}))
    assert client.get("/api/v1/audit/verify").status_code == 200


def test_unauthenticated_rejected(client):
    assert client.get("/api/v1/audit/events").status_code in (401, 403)


def test_endpoint_tenant_isolation(client, as_user, db, make_ctx, tenant_b):
    ca, cb = make_ctx(), make_ctx(tenant_id=tenant_b)
    service.record(db, ca, "a.secret", resource_id="A")
    service.record(db, cb, "b.only", resource_id="B")
    db.commit()
    as_user(cb)
    items = client.get("/api/v1/audit/events").json()["items"]
    assert [i["action"] for i in items] == ["b.only"]
    assert client.get("/api/v1/audit/verify").json()["checked"] == 1


def test_no_mutation_routes(client, authed_client):
    for m in ("post", "put", "patch", "delete"):
        assert getattr(authed_client, m)("/api/v1/audit/events").status_code in (404, 405, 403, 422)
    assert authed_client.delete("/api/v1/audit/events").status_code == 405


def test_module_loaded_and_overview_contributor(app, db, owner_ctx):
    st = [m for m in app.state.module_status if m.name == "audit"]
    assert st and st[0].status == "loaded"
    from aurora import registry
    fn = registry.overview_contributors()["audit"]
    service.record(db, owner_ctx, "a.b")
    db.commit()
    from aurora.contracts.system import AuditSection
    sec = AuditSection.model_validate(fn(db, owner_ctx))
    assert sec.chain_valid is True and sec.events_total == 1 and sec.last_event_at is not None
