"""SSRF: tools (web_fetch/file_read), Hugging Face, notification webhooks, research-source fetchers.

Validation logic runs for real. Only the two lowest seams are replaced by local stubs (DNS resolution and socket
open / HTTP transport); nothing here contacts the internet. A loopback TCP server stands in for a hostile origin."""

from __future__ import annotations

import base64
import hashlib
import hmac
import socket
import threading
from collections.abc import Callable, Iterator
from typing import Any

import httpx
import pytest
from aurora.hf_integration import hub as hf_hub
from aurora.hf_integration import service as hf_service
from aurora.hf_integration.adapter import validate_endpoint_url
from aurora.notifications import webhooks as wh
from aurora.research_sources import base as rs_base
from aurora.research_sources.arxiv import ArxivSource
from aurora.research_sources.crossref import CrossrefSource
from aurora.research_sources.openalex import OpenAlexSource
from aurora.research_sources.pubmed import PubMedSource
from aurora.tools import netguard
from fastapi import FastAPI
from pydantic import SecretStr

from .conftest import P, err_code

PUBLIC_IP = "93.184.216.34"
PRIVATE_TARGETS = [
    "http://127.0.0.1/", "http://127.0.0.1:8080/", "http://localhost/", "http://localhost.localdomain/",
    "http://[::1]/", "http://[::ffff:127.0.0.1]/", "http://169.254.169.254/latest/meta-data/",
    "http://metadata.google.internal/", "http://10.0.0.5/", "http://192.168.1.1/", "http://172.16.0.1/",
    "http://100.64.0.1/", "http://0.0.0.0/", "http://[fd00::1]/", "http://printer.local/", "http://db.internal/",
]


# ====================================================================================== tools: web_fetch (netguard)
@pytest.fixture
def no_dns(monkeypatch: pytest.MonkeyPatch) -> dict[str, list[str]]:
    table: dict[str, list[str]] = {}
    monkeypatch.setattr(netguard, "resolve", lambda host, port: table.get(host, []))
    return table


def test_netguard_default_denies_everything_without_allowlist() -> None:
    for url in ("https://example.com/", "http://example.com/x", "https://api.crossref.org/works"):
        with pytest.raises(netguard.Blocked):
            netguard.parse_url(url, [])


@pytest.mark.parametrize("url", [
    "http://127.0.0.1/", "http://[::1]/", "http://169.254.169.254/", "http://2130706433/x",  # literals incl. decimal
    "ftp://example.com/", "file:///etc/passwd", "gopher://example.com/", "javascript:alert(1)",
    "http://user:pw@example.com/", "http://example.com@evil.com/", "http://evil.com#@example.com/",
    "http://example.com.evil.com/", "http://evilexample.com/", "http://example.com:22/", "http://example.com:6379/",
    "http://example.com/a b", "http://example.com/\r\nHost: evil", "http://example.com/\x00", "http:///x", "",
    "http://" + "a" * 2100,
])
def test_netguard_blocks_malformed_and_off_allowlist_urls(url: str) -> None:
    with pytest.raises(netguard.Blocked):
        netguard.parse_url(url, ["example.com"])


def test_netguard_allows_exact_and_subdomain_only() -> None:
    assert netguard.parse_url("https://example.com/x?y=1", ["example.com"]).path == "/x?y=1"
    assert netguard.parse_url("https://docs.example.com/", ["example.com"]).host == "docs.example.com"
    with pytest.raises(netguard.Blocked):
        netguard.parse_url("https://notexample.com/", ["example.com"])


@pytest.mark.parametrize("ip", ["127.0.0.1", "::1", "169.254.169.254", "10.1.2.3", "192.168.0.9", "172.31.0.1",
                                "100.64.0.1", "0.0.0.0", "fe80::1", "fd00::5", "::ffff:10.0.0.1", "224.0.0.1",  # noqa: S104
                                "::ffff:169.254.169.254"])
def test_dns_rebinding_to_non_public_address_is_blocked(no_dns, ip: str) -> None:
    no_dns["example.com"] = [ip]
    with pytest.raises(netguard.Blocked):
        netguard.fetch("https://example.com/", ["example.com"], timeout=1, max_bytes=100)


def test_any_non_public_answer_taints_the_host(no_dns) -> None:
    no_dns["example.com"] = [PUBLIC_IP, "10.0.0.1"]  # split-horizon / rebinding mix
    with pytest.raises(netguard.Blocked):
        netguard.fetch("https://example.com/", ["example.com"], timeout=1, max_bytes=100)


class _Origin:
    """Loopback HTTP server that answers every request with a fixed raw response and records what it saw."""

    def __init__(self, raw: bytes) -> None:
        self.raw, self.seen = raw, []
        self.srv = socket.socket()
        self.srv.bind(("127.0.0.1", 0))
        self.srv.listen(4)
        self.port = self.srv.getsockname()[1]
        self.t = threading.Thread(target=self._serve, daemon=True)
        self.t.start()

    def _serve(self) -> None:
        while True:
            try:
                conn, _ = self.srv.accept()
            except OSError:
                return
            with conn:
                self.seen.append(conn.recv(4096))
                conn.sendall(self.raw)

    def close(self) -> None:
        self.srv.close()


@pytest.fixture
def origin(monkeypatch: pytest.MonkeyPatch, no_dns) -> Iterator[Callable[[bytes], _Origin]]:
    made: list[_Origin] = []

    def make(raw: bytes) -> _Origin:
        o = _Origin(raw)
        made.append(o)
        no_dns["example.com"] = [PUBLIC_IP]
        monkeypatch.setattr(netguard, "open_socket",
                            lambda scheme, host, ip, port, timeout: socket.create_connection(("127.0.0.1", o.port), 2))
        return o

    yield make
    for o in made:
        o.close()


def test_redirects_are_never_followed(origin) -> None:
    o = origin(b"HTTP/1.1 302 Found\r\nLocation: http://169.254.169.254/latest/meta-data/\r\nContent-Length: 0\r\n\r\n")
    with pytest.raises(netguard.FetchFailed, match="redirects are not followed"):
        netguard.fetch("http://example.com/", ["example.com"], timeout=2, max_bytes=100)
    assert len(o.seen) == 1  # exactly one request: the redirect target was never contacted


def test_fetch_connects_to_vetted_ip_and_sends_expected_host(origin) -> None:
    o = origin(b"HTTP/1.1 200 OK\r\nContent-Type: text/plain\r\nContent-Length: 2\r\n\r\nhi")
    out = netguard.fetch("http://example.com/p?q=1", ["example.com"], timeout=2, max_bytes=100)
    assert out["text"] == "hi" and b"GET /p?q=1 HTTP/1.1" in o.seen[0] and b"Host: example.com" in o.seen[0]
    assert b"Authorization" not in o.seen[0] and b"Cookie" not in o.seen[0]


def test_fetch_refuses_binary_content_and_caps_size(origin) -> None:
    origin(b"HTTP/1.1 200 OK\r\nContent-Type: application/octet-stream\r\nContent-Length: 2\r\n\r\nxx")
    with pytest.raises(netguard.FetchFailed, match="content type"):
        netguard.fetch("http://example.com/", ["example.com"], timeout=2, max_bytes=100)


def test_fetch_truncates_to_max_bytes(origin) -> None:
    origin(b"HTTP/1.1 200 OK\r\nContent-Type: text/plain\r\nConnection: close\r\n\r\n" + b"A" * 500)
    out = netguard.fetch("http://example.com/", ["example.com"], timeout=2, max_bytes=100)
    assert out["truncated"] is True and len(str(out["text"])) == 100


def test_web_fetch_tool_through_api_is_denied_by_default_and_for_internal_hosts(
        app: FastAPI, actor, ctx_a, make_ctx) -> None:
    c = actor(ctx_a)
    r = c.post(f"{P}/tools/web_fetch/execute", json={"args": {"url": "http://169.254.169.254/latest/meta-data/"}})
    assert r.status_code == 200 and r.json()["status"] == "blocked"
    assert "not allowed" in r.json()["error"] or "allowlist" in r.json()["error"]
    app.state.settings.tool_egress_allowlist = ["example.com"]
    try:
        for target in PRIVATE_TARGETS:
            r = c.post(f"{P}/tools/web_fetch/execute", json={"args": {"url": target}})
            assert r.status_code == 200 and r.json()["status"] == "blocked", target
    finally:
        app.state.settings.tool_egress_allowlist = []


def test_web_fetch_rejects_unknown_arguments(actor, ctx_a) -> None:
    c = actor(ctx_a)
    r = c.post(f"{P}/tools/web_fetch/execute",
               json={"args": {"url": "https://example.com/", "headers": {"Host": "169.254.169.254"}, "proxy": "x"}})
    assert r.json()["status"] == "failed" and "invalid arguments" in r.json()["error"]


# ====================================================================================== tools: file_read jail
@pytest.fixture
def jail(app: FastAPI, tmp_path) -> dict[str, Any]:  # noqa: ANN001
    root = app.state.settings.tool_file_root_path
    root.mkdir(parents=True, exist_ok=True)
    (root / "ok.txt").write_text("workspace file")
    (root / ".env").write_text("SECRET=1")
    (root / "sub").mkdir(exist_ok=True)
    (root / "sub" / ".env.local").write_text("SECRET=2")
    outside = tmp_path / "outside-secret.txt"
    outside.write_text("HOST-SECRET-CANARY")
    (root / "link.txt").symlink_to(outside)
    (root / "dirlink").symlink_to(tmp_path)
    return {"root": root, "outside": outside}


@pytest.mark.parametrize("path", [
    "../outside-secret.txt", "sub/../../outside-secret.txt", "/etc/passwd", "~/.ssh/id_rsa", "C:/Windows/win.ini",
    "..\\..\\etc\\passwd", "ok.txt\x00.png", "link.txt", "dirlink/outside-secret.txt", ".env", "sub/.env.local",
    "....//....//etc/passwd", "%2e%2e/%2e%2e/etc/passwd", "sub/", "",
])
def test_file_read_jail(actor, ctx_a, jail, path: str) -> None:
    c = actor(ctx_a)
    r = c.post(f"{P}/tools/file_read/execute", json={"args": {"path": path}})
    body = r.json() if r.status_code == 200 else {}
    assert r.status_code in (200, 422), r.text
    assert "HOST-SECRET-CANARY" not in r.text and "SECRET=" not in r.text
    if r.status_code == 200:
        assert body["status"] in {"blocked", "failed"}, (path, body)


def test_file_read_reads_only_inside_workspace(actor, ctx_a, jail) -> None:
    c = actor(ctx_a)
    r = c.post(f"{P}/tools/file_read/execute", json={"args": {"path": "ok.txt"}})
    assert r.json()["status"] == "succeeded" and r.json()["output"]["text"] == "workspace file"
    assert r.json()["untrusted"] is True


# ====================================================================================== webhooks
@pytest.fixture
def hook_net(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    state: dict[str, Any] = {"dns": {}, "sent": [], "status": 200}

    def fake_resolve(host: str, port: int) -> list[str]:
        return state["dns"].get(host, [PUBLIC_IP])

    def fake_send(t, ip, headers, body) -> int:  # noqa: ANN001
        state["sent"].append({"host": t.host, "ip": ip, "headers": headers, "body": body, "path": t.path})
        return int(state["status"])

    monkeypatch.setattr(wh, "resolve", fake_resolve)
    monkeypatch.setattr(wh, "send", fake_send)
    return state


@pytest.mark.parametrize("url", PRIVATE_TARGETS + [
    "ftp://example.com/h", "file:///etc/passwd", "http://user:pw@example.com/", "https://example.com:22/h",
    "https://example.com:6379/", "http://example.com/a\r\nX: y", "http://exa mple.com/", "https:///h", "",
    "https://" + "a" * 600 + ".com/",
])
def test_webhook_create_rejects_internal_and_malformed_targets(actor, ctx_a, hook_net, url: str) -> None:
    c = actor(ctx_a)
    r = c.post(f"{P}/notifications/webhooks", json={"url": url, "secret": "s" * 24})
    assert r.status_code in (400, 422), (url, r.status_code, r.text)
    assert hook_net["sent"] == []
    assert c.get(f"{P}/notifications/webhooks").json() == []


def test_webhook_dns_rebinding_blocked_at_delivery_not_only_at_creation(actor, ctx_a, hook_net) -> None:
    c = actor(ctx_a)
    r = c.post(f"{P}/notifications/webhooks", json={"url": "https://hooks.example.com/in", "secret": "s" * 24})
    assert r.status_code == 201, r.text
    hid = r.json()["id"]
    for answer in (["127.0.0.1"], ["169.254.169.254"], ["10.1.1.1"], ["::1"], [PUBLIC_IP, "192.168.0.4"]):
        hook_net["dns"]["hooks.example.com"] = answer
        t = c.post(f"{P}/notifications/webhooks/{hid}/test")
        assert t.status_code == 200 and t.json()["status"] == "blocked_ssrf", (answer, t.text)
    assert hook_net["sent"] == []


@pytest.mark.parametrize("host", ["2130706433", "0x7f.1", "0177.0.0.1", "127.1", "017700000001", "0"])
def test_webhook_numeric_host_obfuscation_cannot_reach_loopback(actor, ctx_a, monkeypatch, host: str) -> None:
    """Real resolver, stubbed send: obfuscated numeric hosts must never produce a connection to a non-public IP."""
    sent: list[str] = []
    monkeypatch.setattr(wh, "send", lambda t, ip, h, b: sent.append(ip) or 200)
    c = actor(ctx_a)
    r = c.post(f"{P}/notifications/webhooks", json={"url": f"http://{host}/h", "secret": "s" * 24})
    if r.status_code == 201:  # accepted syntactically (a hostname to the parser): delivery vets the resolved address
        t = c.post(f"{P}/notifications/webhooks/{r.json()['id']}/test")
        assert t.json()["status"] in {"blocked_ssrf", "failed", "delivered"}, t.text
        if t.json()["status"] == "blocked_ssrf":
            assert sent == []
    # whatever the platform resolver made of the obfuscated form, the socket would only ever be opened to a public IP
    assert all(wh.is_public(ip) for ip in sent), sent


def test_webhook_delivery_is_signed_pinned_and_redirects_are_failures(actor, ctx_a, hook_net, app: FastAPI) -> None:
    c = actor(ctx_a)
    secret = "super-secret-webhook-key-123"
    r = c.post(f"{P}/notifications/webhooks", json={"url": "https://hooks.example.com/in?x=1", "secret": secret})
    assert r.status_code == 201
    assert secret not in r.text and "secret" not in {k for k in r.json() if r.json()[k] == secret}
    assert secret not in c.get(f"{P}/notifications/webhooks").text
    hid = r.json()["id"]
    t = c.post(f"{P}/notifications/webhooks/{hid}/test").json()
    assert t["status"] == "delivered"
    sent = hook_net["sent"][-1]
    assert sent["ip"] == PUBLIC_IP and sent["host"] == "hooks.example.com"  # pinned to the vetted address
    ts, sig = sent["headers"]["X-Aurora-Timestamp"], sent["headers"]["X-Aurora-Signature"]
    want = "sha256=" + hmac.new(secret.encode(), ts.encode() + b"." + sent["body"], hashlib.sha256).hexdigest()
    assert hmac.compare_digest(sig, want)
    hook_net["status"] = 302
    t = c.post(f"{P}/notifications/webhooks/{hid}/test").json()
    assert t["status"] == "failed" and len(hook_net["sent"]) == 2  # no follow-up request to the Location target


def test_webhook_secret_is_encrypted_at_rest(app: FastAPI, actor, ctx_a, hook_net, db) -> None:  # noqa: ANN001
    from aurora.notifications.models import NotificationWebhook
    from sqlalchemy import select
    c = actor(ctx_a)
    secret = "plaintext-webhook-secret-0001"
    c.post(f"{P}/notifications/webhooks", json={"url": "https://hooks.example.com/in", "secret": secret})
    row = db.execute(select(NotificationWebhook)).scalars().first()
    assert row is not None and secret not in row.secret_enc and secret not in str(row.__dict__)


def test_webhook_is_tenant_isolated(actor, ctx_a, ctx_b, hook_net) -> None:
    c = actor(ctx_a)
    hid = c.post(f"{P}/notifications/webhooks", json={"url": "https://hooks.example.com/in",
                                                      "secret": "s" * 24}).json()["id"]
    c = actor(ctx_b)
    assert c.get(f"{P}/notifications/webhooks").json() == []
    assert c.post(f"{P}/notifications/webhooks/{hid}/test").status_code == 404
    assert c.delete(f"{P}/notifications/webhooks/{hid}").status_code == 404
    assert hook_net["sent"] == []


# ====================================================================================== Hugging Face
@pytest.mark.parametrize("url", [
    "https://169.254.169.254/latest", "http://abc.endpoints.huggingface.cloud", "https://huggingface.co.evil.com/",
    "https://evil.com/huggingface.co", "https://nothuggingface.co", "https://huggingface.co@evil.com/",
    "https://evil.com#.hf.space", "https://127.0.0.1/", "https://localhost/", "https://evil.hf.space.evil.com/",
    "ftp://huggingface.co/", "https://user:pw@huggingface.co/", "https://hf.space.evil.com", "//huggingface.co",
    "https://evil.com?x=.huggingface.co",
])
def test_hf_endpoint_validator_rejects_non_hf_targets(url: str) -> None:
    from aurora.errors import ValidationFailed
    with pytest.raises(ValidationFailed):
        validate_endpoint_url(url)


def test_hf_endpoint_check_route_never_calls_out_for_non_hf_hosts(actor, ctx_a) -> None:
    calls: list[str] = []
    hf_service.set_endpoint_transport(httpx.MockTransport(lambda r: calls.append(str(r.url)) or httpx.Response(200, json={})))
    try:
        c = actor(ctx_a)
        for url in ("https://169.254.169.254/v1", "https://evil.example.com/v1", "http://abc.hf.space/v1"):
            r = c.post(f"{P}/hf/endpoints/check", json={"base_url": url, "model": "m"})
            assert r.status_code == 422, (url, r.status_code, r.text)
        assert calls == []
    finally:
        hf_service.set_endpoint_transport(None)


def test_hf_token_is_never_sent_to_a_user_controllable_host(app: FastAPI, actor, ctx_a) -> None:
    """`*.hf.space` hosts are user-created Spaces (arbitrary third-party code). The tenant's HF token must not be
    attached to a request to one of them just because the hostname ends in .hf.space."""
    seen: list[httpx.Request] = []
    hf_service.set_endpoint_transport(httpx.MockTransport(lambda r: seen.append(r) or httpx.Response(200, json={"data": []})))
    app.state.settings.hf_token = SecretStr("hf_dummy_not_a_real_token")
    try:
        c = actor(ctx_a)
        c.post(f"{P}/hf/endpoints/check", json={"base_url": "https://attacker-controlled.hf.space/v1", "model": "m"})
    finally:
        hf_service.set_endpoint_transport(None)
        app.state.settings.hf_token = None
    leaked = [r for r in seen if "authorization" in r.headers]
    assert not leaked, f"HF token sent to {leaked[0].url.host if leaked else ''}"


def test_hf_hub_client_does_not_follow_redirects_or_leak_token(app: FastAPI, actor, ctx_a) -> None:
    seen: list[httpx.Request] = []

    def handler(req: httpx.Request) -> httpx.Response:
        seen.append(req)
        return httpx.Response(302, headers={"location": "http://169.254.169.254/"})

    hf_hub.set_transport(httpx.MockTransport(handler))
    try:
        r = actor(ctx_a).get(f"{P}/hf/models/search", params={"q": "x"})
        assert r.status_code in (502, 503), r.text
        assert [str(x.url.host) for x in seen] == ["huggingface.co"]
    finally:
        hf_hub.set_transport(None)


def test_hf_download_plan_never_downloads(actor, ctx_a) -> None:
    seen: list[str] = []

    def handler(req: httpx.Request) -> httpx.Response:
        seen.append(req.url.path)
        return httpx.Response(200, json={"id": "org/model", "siblings": [{"rfilename": "w.bin", "size": 10}],
                                         "tags": ["license:mit"]})

    hf_hub.set_transport(httpx.MockTransport(handler))
    try:
        r = actor(ctx_a).post(f"{P}/hf/download-plans", json={"repo_id": "org/model"})
        assert r.status_code == 201, r.text
        assert all(p.startswith("/api/models/") for p in seen)  # metadata only, never /resolve/ file bytes
        assert r.json()["status"] == "planned"
    finally:
        hf_hub.set_transport(None)


# ====================================================================================== research-source fetchers
def _source_requests(cls: type, **kw: Any) -> tuple[Any, list[httpx.Request]]:
    seen: list[httpx.Request] = []

    def handler(req: httpx.Request) -> httpx.Response:
        seen.append(req)
        return httpx.Response(200, json={"message": {"items": []}, "results": []}, headers={"content-type": "application/json"})

    return cls(transport=httpx.MockTransport(handler), sleep=lambda s: None, **kw), seen


HOSTILE_IDS = ["../../../etc/passwd", "//evil.example.com/x", "http://169.254.169.254/", "10.1000/xyz@evil.com",
               "W123/../../admin", "1234;http://evil.com", "doi:10.1/\r\nHost: evil.com", "https://evil.com/", "?host=evil"]


@pytest.mark.parametrize("cls", [ArxivSource, CrossrefSource, OpenAlexSource, PubMedSource])
def test_research_fetchers_only_ever_contact_allowlisted_hosts(cls: type) -> None:
    src, seen = _source_requests(cls)
    for q in HOSTILE_IDS:
        src.get(q)
        src.search(q, limit=1)
    assert seen, "fetcher never issued a request: test would be vacuous"
    assert {r.url.host for r in seen} <= set(rs_base.DEFAULT_ALLOWLIST)
    assert {r.url.scheme for r in seen} == {"https"}


@pytest.mark.parametrize("cls", [ArxivSource, CrossrefSource, OpenAlexSource, PubMedSource])
def test_research_fetcher_refuses_host_off_allowlist_and_http(cls: type) -> None:
    src, seen = _source_requests(cls, allowlist=["only.allowed.test"])
    res = src.search("graphene", limit=1)
    assert str(res.status.value) in {"blocked", "error"} and seen == []
    src2, seen2 = _source_requests(cls)
    assert src2._egress_ok("http://export.arxiv.org/api") == "only https is allowed"
    assert src2._egress_ok("https://127.0.0.1/api") is not None
    assert src2._egress_ok("https://export.arxiv.org.evil.com/api") is not None
    assert src2._egress_ok("https://evil.com/export.arxiv.org") is not None
    assert seen2 == []


def test_research_fetcher_does_not_follow_redirects() -> None:
    seen: list[httpx.Request] = []

    def handler(req: httpx.Request) -> httpx.Response:
        seen.append(req)
        return httpx.Response(302, headers={"location": "https://169.254.169.254/latest/"})

    src = CrossrefSource(transport=httpx.MockTransport(handler), sleep=lambda s: None)
    res = src.search("x", limit=1)
    assert res.status.value == "blocked" and len(seen) == 1 and not res.records


def test_research_xml_parsers_reject_entity_expansion_and_dtds() -> None:
    bomb = (b'<?xml version="1.0"?><!DOCTYPE l [<!ENTITY a "aaaaaaaaaa"><!ENTITY b "&a;&a;&a;&a;&a;&a;&a;&a;">]>'
            b"<feed><entry>&b;</entry></feed>")
    xxe = b'<?xml version="1.0"?><!DOCTYPE f [<!ENTITY x SYSTEM "file:///etc/passwd">]><f>&x;</f>'
    for payload in (bomb, xxe):
        with pytest.raises(Exception):  # noqa: B017, PT011 - any rejection is correct; a parsed tree is the failure
            rs_base.parse_xml(payload)


def test_research_source_route_ignores_client_supplied_urls(actor, ctx_a, app: FastAPI) -> None:
    c = actor(ctx_a)
    for body in ({"query": "x", "sources": ["http://169.254.169.254"]}, {"query": "x", "url": "http://127.0.0.1"},
                 {"query": "x", "base_url": "http://127.0.0.1"}):
        r = c.post(f"{P}/research/sources/search", json=body)
        assert r.status_code == 422, (body, r.status_code)
    r = c.get(f"{P}/research/sources/lookup", params={"source": "crossref", "external_id": "http://127.0.0.1/"})
    assert r.status_code in (200, 404, 422, 502, 503) and "127.0.0.1" not in err_code(r)


def _b64(s: str) -> str:
    return base64.b64encode(s.encode()).decode()
