"""Conversations: API (auth/RBAC/tenant isolation/pagination/search) and service (context assembly)."""

from __future__ import annotations

import uuid

import pytest
from aurora.contracts.conversations import ConversationUpdate
from aurora.conversations import service
from aurora.errors import BadRequest, NotFound, ValidationFailed

API = "/api/v1/conversations"


def _create(c, **body):
    r = c.post(API, json=body)
    assert r.status_code == 201, r.text
    return r.json()


def test_module_loaded(app, client):
    st = [m for m in app.state.module_status if getattr(m, "name", None) == "conversations"
          or (isinstance(m, dict) and m.get("name") == "conversations")]
    assert st, app.state.module_status
    s = st[0]
    assert (s["status"] if isinstance(s, dict) else str(s.status)) .endswith("loaded")


def test_requires_auth_and_permission(client, as_user, make_ctx):
    assert client.get(API).status_code == 401
    as_user(make_ctx(permissions=set()))
    r = client.get(API)
    assert r.status_code == 403 and r.json()["error"]["code"] == "permission_denied"


def test_create_get_rename_pin_archive_delete(authed_client):
    c = authed_client
    conv = _create(c, title="  Hello   world ", system_prompt="be brief")
    assert conv["title"] == "Hello world" and conv["message_count"] == 0 and conv["system_prompt"] == "be brief"
    cid = conv["id"]
    assert c.get(f"{API}/{cid}").json()["id"] == cid
    r = c.patch(f"{API}/{cid}", json={"title": "Renamed", "pinned": True})
    assert r.status_code == 200 and r.json()["title"] == "Renamed" and r.json()["pinned"] is True
    assert c.patch(f"{API}/{cid}", json={"title": "   "}).status_code == 422
    assert c.patch(f"{API}/{cid}", json={"bogus": 1}).status_code == 422
    assert c.patch(f"{API}/{cid}", json={"archived": True}).json()["archived"] is True
    assert [i["id"] for i in c.get(API).json()["items"]] == []  # archived hidden by default
    assert [i["id"] for i in c.get(API, params={"archived": True}).json()["items"]] == [cid]
    assert c.delete(f"{API}/{cid}").status_code == 204
    assert c.get(f"{API}/{cid}").status_code == 404
    assert c.get(API, params={"archived": True}).json()["items"] == []
    assert c.delete(f"{API}/{cid}").status_code == 404


def test_idempotent_create(authed_client):
    h = {"Idempotency-Key": "k1"}
    a = authed_client.post(API, json={"title": "x"}, headers=h)
    b = authed_client.post(API, json={"title": "x"}, headers=h)
    assert a.json()["id"] == b.json()["id"] and b.headers["Idempotent-Replayed"] == "true"
    assert authed_client.post(API, json={"title": "y"}, headers=h).status_code == 409
    assert len(authed_client.get(API).json()["items"]) == 1


def test_list_pagination_filters_title_query(authed_client):
    c = authed_client
    ids = [_create(c, title=f"topic {i}")["id"] for i in range(5)]
    _create(c, title="100%_sure")
    p1 = c.get(API, params={"limit": 2}).json()
    assert len(p1["items"]) == 2 and p1["next_cursor"]
    p2 = c.get(API, params={"limit": 10, "cursor": p1["next_cursor"]}).json()
    seen = [i["id"] for i in p1["items"] + p2["items"]]
    assert len(seen) == len(set(seen)) == 6 and p2["next_cursor"] is None
    assert [i["title"] for i in c.get(API, params={"q": "TOPIC 3"}).json()["items"]] == ["topic 3"]
    # LIKE wildcards are escaped
    assert [i["title"] for i in c.get(API, params={"q": "%_"}).json()["items"]] == ["100%_sure"]
    assert c.get(API, params={"q": "%"}).json()["items"][0]["title"] == "100%_sure"
    c.patch(f"{API}/{ids[0]}", json={"pinned": True})
    assert [i["id"] for i in c.get(API, params={"pinned": True}).json()["items"]] == [ids[0]]
    assert c.get(API, params={"limit": 0}).status_code == 422
    assert c.get(API, params={"cursor": "garbage"}).status_code == 422


def test_tenant_and_owner_isolation(client, app, as_user, make_ctx, tenant_b):
    a = make_ctx(["owner"])
    as_user(a)
    cid = _create(client, title="secret A")["id"]
    uid = uuid.UUID(cid)
    # other user, same tenant (analyst: chat:use, no read_all) and other tenant (owner)
    for other in (make_ctx(["analyst"], tenant_id=a.tenant_id), make_ctx(["owner"], tenant_id=tenant_b)):
        as_user(other)
        assert client.get(f"{API}/{cid}").status_code == 404
        assert client.patch(f"{API}/{cid}", json={"title": "x"}).status_code == 404
        assert client.delete(f"{API}/{cid}").status_code == 404
        assert client.get(f"{API}/{cid}/messages").status_code == 404
        assert client.get(API).json()["items"] == []
    with app.state.session_factory() as db:
        db.info["tenant_id"] = tenant_b
        other = make_ctx(["owner"], tenant_id=tenant_b)
        with pytest.raises(NotFound):
            service.add_message(db, other, uid, "user", "intrusion")
        with pytest.raises(NotFound):
            service.assemble_context(db, other, uid)


def test_read_all_can_read_but_not_write(client, as_user, make_ctx):
    owner = make_ctx(["owner"])
    as_user(owner)
    cid = _create(client, title="shared")["id"]
    reader = make_ctx(permissions={"chat:use", "chat:read_all"}, tenant_id=owner.tenant_id)
    as_user(reader)
    assert client.get(f"{API}/{cid}").status_code == 200
    assert client.get(f"{API}/{cid}/messages").status_code == 200
    assert client.patch(f"{API}/{cid}", json={"title": "x"}).status_code == 404
    assert client.delete(f"{API}/{cid}").status_code == 404


def test_messages_oldest_first_pagination_and_auto_title(authed_client, app, owner_ctx):
    cid = uuid.UUID(_create(authed_client)["id"])
    with app.state.session_factory() as db:
        db.info["tenant_id"] = owner_ctx.tenant_id
        service.add_message(db, owner_ctx, cid, "user", "\n  What is\n the capital of France? " + "x" * 100)
        for i in range(4):
            service.add_message(db, owner_ctx, cid, "assistant", f"a{i}", model_name="m", simulated=True)
        db.commit()
    conv = authed_client.get(f"{API}/{cid}").json()
    assert conv["message_count"] == 5 and conv["last_message_at"] is not None
    assert conv["title"].startswith("What is the capital") and len(conv["title"]) <= 60
    p1 = authed_client.get(f"{API}/{cid}/messages", params={"limit": 2}).json()
    p2 = authed_client.get(f"{API}/{cid}/messages", params={"limit": 10, "cursor": p1["next_cursor"]}).json()
    assert [m["role"] for m in p1["items"] + p2["items"]] == ["user", "assistant", "assistant", "assistant", "assistant"]
    assert [m["content"] for m in p2["items"]] == ["a1", "a2", "a3"] and p2["next_cursor"] is None
    assert p1["items"][1]["simulated"] is True and p1["items"][1]["model_name"] == "m"


def test_rename_stops_auto_title(authed_client, app, owner_ctx):
    cid = uuid.UUID(_create(authed_client, title="Mine")["id"])
    with app.state.session_factory() as db:
        db.info["tenant_id"] = owner_ctx.tenant_id
        service.add_message(db, owner_ctx, cid, "user", "something else")
        db.commit()
    assert authed_client.get(f"{API}/{cid}").json()["title"] == "Mine"


def test_search_scoped_escaped_snippet(client, app, as_user, make_ctx, tenant_b):
    a = make_ctx(["owner"])
    b = make_ctx(["owner"], tenant_id=tenant_b)
    as_user(a)
    cid = uuid.UUID(_create(client, title="T")["id"])
    gone = uuid.UUID(_create(client, title="G")["id"])
    with app.state.session_factory() as db:
        db.info["tenant_id"] = a.tenant_id
        service.add_message(db, a, cid, "user", "I love <script>alert(1)</script> pineapple pizza & 50% off")
        service.add_message(db, a, cid, "system", "pineapple in a system message")
        service.add_message(db, a, gone, "user", "pineapple in deleted")
        db.commit()
    client.delete(f"{API}/{gone}")
    r = client.get(f"{API}/search", params={"q": "PINEAPPLE"})
    assert r.status_code == 200
    items = r.json()["items"]
    assert len(items) == 1 and items[0]["conversation_title"] == "T" and items[0]["role"] == "user"
    sn = items[0]["snippet"]
    assert "<mark>pineapple</mark>" in sn and "<script>" not in sn and "&lt;script&gt;" in sn
    assert len(sn) <= 240
    assert client.get(f"{API}/search", params={"q": "50%"}).json()["items"][0]["snippet"].count("<mark>") == 1
    assert client.get(f"{API}/search", params={"q": "%"}).json()["items"][0]["snippet"].count("<mark>") == 1
    assert client.get(f"{API}/search").status_code == 422
    as_user(b)
    assert client.get(f"{API}/search", params={"q": "pineapple"}).json()["items"] == []


def test_snippet_bounded_for_long_escaped_content():
    long = ("<&>" * 400) + " needle " + ("<&>" * 400)
    sn = service.make_snippet(long, "needle")
    assert len(sn) <= 240 and "<mark>needle</mark>" in sn and "<&>" not in sn


def test_context_assembly(app, authed_client, owner_ctx):
    cid = uuid.UUID(_create(authed_client, system_prompt="SYS")["id"])
    with app.state.session_factory() as db:
        db.info["tenant_id"] = owner_ctx.tenant_id
        service.add_message(db, owner_ctx, cid, "user", "q1")
        a1 = service.add_message(db, owner_ctx, cid, "assistant", "a1")
        service.add_message(db, owner_ctx, cid, "user", "q2")
        service.add_message(db, owner_ctx, cid, "assistant", "", status="streaming")
        service.add_message(db, owner_ctx, cid, "assistant", "boom", status="error")
        part = service.add_message(db, owner_ctx, cid, "assistant", "par", status="streaming")
        service.update_message(db, owner_ctx, part.id, content="partial", status="stopped")
        h = service.history(db, owner_ctx, cid)
        assert [(m.role, m.content) for m in h] == [("system", "SYS"), ("user", "q1"), ("assistant", "a1"),
                                                     ("user", "q2"), ("assistant", "partial")]
        assert [m.content for m in service.history(db, owner_ctx, cid, limit=2)] == ["SYS", "q2", "partial"]
        r = service.assemble_context(db, owner_ctx, cid, before_message_id=a1.id)
        assert [m.content for m in r] == ["SYS", "q1"]
        big = service.assemble_context(db, owner_ctx, cid, max_tokens=1)
        assert [m.content for m in big] == ["SYS", "partial"]  # newest always kept, rest trimmed
        with pytest.raises(BadRequest):
            service.assemble_context(db, owner_ctx, cid, before_message_id=uuid.uuid4())


def test_update_message_and_validation(app, authed_client, owner_ctx):
    cid = uuid.UUID(_create(authed_client)["id"])
    with app.state.session_factory() as db:
        db.info["tenant_id"] = owner_ctx.tenant_id
        with pytest.raises(ValidationFailed):
            service.add_message(db, owner_ctx, cid, "god", "x")
        with pytest.raises(ValidationFailed):
            service.add_message(db, owner_ctx, cid, "user", "x", status="weird")
        m = service.add_message(db, owner_ctx, cid, "assistant", "a", status="streaming")
        u = service.update_message(db, owner_ctx, m.id, content="ab", status="complete", prompt_tokens=3,
                                   completion_tokens=2, feedback="up")
        assert (u.content, u.status.value, u.prompt_tokens, u.feedback) == ("ab", "complete", 3, "up")
        assert service.update_message(db, owner_ctx, m.id, feedback=None).feedback is None
        with pytest.raises(ValidationFailed):
            service.update(db, owner_ctx, cid, ConversationUpdate(system_prompt="x" * 8001))


def test_audit_records_without_content(authed_client):
    cid = _create(authed_client, title="audited")["id"]
    authed_client.delete(f"{API}/{cid}")
    r = authed_client.get("/api/v1/audit/events")
    if r.status_code != 200:
        pytest.skip("audit API unavailable")
    actions = [e["action"] for e in r.json()["items"]]
    assert "conversation.create" in actions and "conversation.delete" in actions
    assert "audited" not in r.text


def test_overview(app, authed_client, owner_ctx):
    from aurora.registry import overview_contributors
    _create(authed_client, title="o")
    with app.state.session_factory() as db:
        db.info["tenant_id"] = owner_ctx.tenant_id
        res = overview_contributors()["conversations"](db, owner_ctx)
    assert res["total"] == 1
