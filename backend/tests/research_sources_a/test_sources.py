"""Adapter + router tests. All network I/O is httpx.MockTransport over recorded/synthetic fixtures."""

from __future__ import annotations

import json
import os
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx
import pytest
from aurora.contracts.common import AuthContext, Availability
from aurora.contracts.research_sources import SourceName, SourceStatus
from aurora.research_sources.arxiv import ArxivSource
from aurora.research_sources.base import RateLimiter, parse_xml
from aurora.research_sources.crossref import CrossrefSource
from fastapi import FastAPI
from fastapi.testclient import TestClient

FIX = Path(__file__).parent / "fixtures"


def fx(name: str) -> bytes:
    return (FIX / name).read_bytes()


class Clock:
    def __init__(self) -> None:
        self.t = 1000.0
        self.slept: list[float] = []

    def __call__(self) -> float:
        return self.t

    def sleep(self, s: float) -> None:
        self.slept.append(s)
        self.t += s


def mk(cls: type, handler: Callable[[httpx.Request], httpx.Response], clock: Clock | None = None, **kw: Any) -> Any:
    clock = clock or Clock()
    return cls(transport=httpx.MockTransport(handler), clock=clock, sleep=clock.sleep, **kw)


# ---- arXiv ------------------------------------------------------------------------------------------------------
def test_arxiv_search_parses_and_captures_attribution() -> None:
    seen: list[httpx.Request] = []

    def h(req: httpx.Request) -> httpx.Response:
        seen.append(req)
        return httpx.Response(200, content=fx("arxiv_search.xml"))

    res = mk(ArxivSource, h).search("test", limit=2, year_from=1999, year_to=2021)
    assert res.status == SourceStatus.ok and res.total_hint == 2
    a, b = res.records
    assert a.external_id == "2101.00001" and a.title == "Test Paper On Fixtures"
    assert a.abstract == "A synthetic fixture abstract spanning lines."
    assert a.authors == ["Ada Example", "Bob Sample"] and a.doi == "10.1234/example.1"
    assert a.venue == "J. Fixtures 1 (2021)" and str(a.published_date) == "2021-01-01"
    assert a.license is None and "arXiv" in a.attribution and a.retrieved_at is not None
    assert b.external_id == "hep-th/9901001" and b.venue == "arXiv:hep-th"
    q = seen[0].url.params
    assert "submittedDate:[19990101" in q["search_query"] and q["max_results"] == "2"
    assert seen[0].url.host == "export.arxiv.org" and seen[0].url.scheme == "https"


def test_arxiv_get_found_notfound_invalid_and_api_error() -> None:
    body = {"v": fx("arxiv_search.xml")}
    a = mk(ArxivSource, lambda r: httpx.Response(200, content=body["v"]))
    rec, st, _ = a.get_with_status("arXiv:2101.00001v2")
    assert rec and rec.external_id == "2101.00001" and st == SourceStatus.ok
    body["v"] = fx("arxiv_empty.xml")
    rec, st, d = mk(ArxivSource, lambda r: httpx.Response(200, content=body["v"])).get_with_status("2101.99999")
    assert rec is None and st == SourceStatus.ok and d == "not found"
    rec, st, _ = a.get_with_status("not an id; drop")
    assert rec is None and st == SourceStatus.error
    body["v"] = fx("arxiv_error.xml")
    rec, st, _ = mk(ArxivSource, lambda r: httpx.Response(200, content=body["v"])).get_with_status("2101.00001")
    assert rec is None and st == SourceStatus.error  # API error entry is never a record


def test_xml_entities_rejected_never_parsed() -> None:
    with pytest.raises(Exception):  # noqa: B017,PT011 - defusedxml raises EntitiesForbidden / our ValueError
        parse_xml(fx("arxiv_xxe.xml"))
    res = mk(ArxivSource, lambda r: httpx.Response(200, content=fx("arxiv_xxe.xml"))).search("x")
    assert res.status == SourceStatus.error and res.records == []


def test_malformed_xml_is_error_status() -> None:
    res = mk(ArxivSource, lambda r: httpx.Response(200, content=b"<feed><oops")).search("x")
    assert res.status == SourceStatus.error and not res.records


# ---- Crossref ---------------------------------------------------------------------------------------------------
def test_crossref_search_normalises_and_skips_untitled() -> None:
    seen: list[httpx.Request] = []

    def h(req: httpx.Request) -> httpx.Response:
        seen.append(req)
        return httpx.Response(200, content=fx("crossref_search.json"))

    res = mk(CrossrefSource, h, contact_email="me@example.test").search("fixtures", limit=5, year_from=2019, year_to=2020)
    assert res.status == SourceStatus.ok and res.total_hint == 2
    assert [r.external_id for r in res.records] == ["10.1234/example.1", "10.5555/bare"]
    a, bare = res.records
    assert a.title == "A Fixture Study" and a.authors == ["Ada Example", "Consortium X"]
    assert a.abstract == "Abstract text here ." or a.abstract.startswith("Abstract text")
    assert a.license == "https://creativecommons.org/licenses/by/4.0/"  # vor preferred
    assert a.cited_by_count == 7 and str(a.published_date) == "2020-05-17" and a.venue == "Journal of Fixtures"
    assert bare.license is None and bare.cited_by_count is None and str(bare.published_date) == "2019-01-01"
    p = seen[0].url.params
    assert p["filter"] == "from-pub-date:2019,until-pub-date:2020" and p["mailto"] == "me@example.test"


def test_crossref_no_email_sent_by_default_and_get() -> None:
    seen: list[httpx.Request] = []

    def h(req: httpx.Request) -> httpx.Response:
        seen.append(req)
        return httpx.Response(200, content=fx("crossref_work.json"))

    c = mk(CrossrefSource, h)
    rec, st, _ = c.get_with_status("https://doi.org/10.1234/Example.1")
    assert rec and rec.doi == "10.1234/example.1" and st == SourceStatus.ok
    assert "mailto" not in seen[0].url.params and "mailto" not in seen[0].headers["user-agent"]
    assert seen[0].url.path == "/works/10.1234/example.1"
    assert c.get_with_status("garbage")[1] == SourceStatus.error


def test_crossref_404_is_not_found_not_error() -> None:
    rec, st, d = mk(CrossrefSource, lambda r: httpx.Response(404)).get_with_status("10.1234/missing")
    assert rec is None and st == SourceStatus.ok and d == "not found"


# ---- failure modes (never data) -----------------------------------------------------------------------------------
def test_offline_error_statuses_return_no_records() -> None:
    def boom(req: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("no network")

    a = mk(ArxivSource, boom)
    res = a.search("x")
    assert res.status == SourceStatus.offline and res.records == []
    assert a.health().availability == Availability.unavailable and not a.health().live_verified
    assert mk(CrossrefSource, lambda r: httpx.Response(500)).search("x").status == SourceStatus.error
    assert mk(CrossrefSource, lambda r: httpx.Response(200, content=b"not json")).search("x").status == SourceStatus.error


def test_remote_429_and_retry_after() -> None:
    c = mk(CrossrefSource, lambda r: httpx.Response(429, headers={"Retry-After": "12"}))
    assert c.search("x").status == SourceStatus.rate_limited
    assert c.fetch("https://api.crossref.org/works").retry_after == 12.0


def test_redirects_and_off_allowlist_blocked() -> None:
    calls: list[str] = []

    def h(req: httpx.Request) -> httpx.Response:
        calls.append(str(req.url))
        return httpx.Response(302, headers={"Location": "https://evil.example/x"})

    a = mk(ArxivSource, h)
    assert a.search("x").status == SourceStatus.blocked and calls == [a.base_url + "?" + calls[0].split("?", 1)[1]]
    c = mk(CrossrefSource, lambda r: httpx.Response(200), allowlist=["only.example"])
    assert c.search("x").status == SourceStatus.blocked
    assert mk(CrossrefSource, lambda r: httpx.Response(200)).fetch("http://api.crossref.org/works").status == SourceStatus.blocked


def test_disabled_source() -> None:
    c = mk(CrossrefSource, lambda r: httpx.Response(200), enabled=False)
    assert c.search("x").status == SourceStatus.disabled
    assert c.health().availability == Availability.not_configured


# ---- rate limit + cache ---------------------------------------------------------------------------------------------
def test_rate_limiter_spacing_and_local_rate_limit() -> None:
    clk = Clock()
    rl = RateLimiter(0.5, clk)
    assert rl.reserve(10) == 0.0 and rl.reserve(10) == 2.0
    assert rl.reserve(1) is None  # next slot is 4s away
    clk.t += 10
    assert rl.reserve(1) == 0.0

    n = {"c": 0}

    def h(req: httpx.Request) -> httpx.Response:
        n["c"] += 1
        return httpx.Response(200, content=fx("arxiv_empty.xml"))

    a = mk(ArxivSource, h, clk)  # 1 req / 3s, max_wait 5s
    a.search("a"); a.search("b")  # noqa: E702 - second waits 3s via fake sleep
    assert clk.slept == [3.0]
    a.max_wait_seconds = 2.0
    r = a.search("c")  # would wait 3s > 2s
    assert r.status == SourceStatus.rate_limited and n["c"] == 2


def test_cache_hit_and_ttl_expiry() -> None:
    clk = Clock()
    n = {"c": 0}

    def h(req: httpx.Request) -> httpx.Response:
        n["c"] += 1
        return httpx.Response(200, content=fx("crossref_search.json"))

    c = mk(CrossrefSource, h, clk, cache_ttl=60)
    assert c.search("Q").status == SourceStatus.ok
    second = c.search("q")
    assert second.status == SourceStatus.cached and len(second.records) == 2 and n["c"] == 1
    assert c.health().cache_entries == 1
    clk.t += 61
    assert c.search("q").status == SourceStatus.ok and n["c"] == 2


def test_errors_are_not_cached() -> None:
    state = {"code": 500}

    def h(req: httpx.Request) -> httpx.Response:
        return httpx.Response(state["code"], content=fx("crossref_search.json"))

    c = mk(CrossrefSource, h)
    assert c.search("q").status == SourceStatus.error
    state["code"] = 200
    assert c.search("q").status == SourceStatus.ok


# ---- router -------------------------------------------------------------------------------------------------------
@pytest.fixture
def seeded(app: FastAPI, authed_client: TestClient) -> TestClient:
    def h(req: httpx.Request) -> httpx.Response:
        if req.url.host == "export.arxiv.org":
            return httpx.Response(200, content=fx("arxiv_search.xml"))
        if req.url.path.endswith("/works"):
            return httpx.Response(200, content=fx("crossref_search.json"))
        return httpx.Response(404)

    from aurora.research_sources.pubmed import (
        PubMedSource,  # part B adapter: pinned to the mock so nothing hits the network
    )

    app.state.research_sources = {"arxiv": mk(ArxivSource, h), "crossref": mk(CrossrefSource, h),
                                  "pubmed": mk(PubMedSource, h)}
    return authed_client


def test_router_health_lists_all_four_honestly(seeded: TestClient) -> None:
    r = seeded.get("/api/v1/research/sources")
    assert r.status_code == 200
    by = {x["source"]: x for x in r.json()}
    assert set(by) == {s.value for s in SourceName}
    assert by["arxiv"]["availability"] == "unverified" and by["arxiv"]["live_verified"] is False
    for x in r.json():
        assert x["availability"] != "available"


def test_router_search_merges_and_reports_partial_errors(seeded: TestClient) -> None:
    r = seeded.post("/api/v1/research/sources/search", json={"query": "fixtures", "sources": ["arxiv", "crossref", "pubmed"]})
    assert r.status_code == 200, r.text
    j = r.json()
    assert {x["source"] for x in j["results"]} == {"arxiv", "crossref"} and len(j["results"]) == 4
    assert all(x["attribution"] and x["retrieved_at"] for x in j["results"])
    assert [(e["source"], e["status"]) for e in j["errors"]] == [("pubmed", "error")]
    r2 = seeded.post("/api/v1/research/sources/search", json={"query": "fixtures", "sources": ["arxiv"]})
    assert r2.json()["from_cache"] == ["arxiv"]
    r3 = seeded.post("/api/v1/research/sources/search", json={"query": "fixtures", "sources": ["arxiv"], "use_cache": False})
    assert r3.json()["from_cache"] == []


def test_router_search_audited_and_validated(seeded: TestClient, db: Any) -> None:
    from aurora.audit.models import AuditEvent
    from sqlalchemy import select

    assert seeded.post("/api/v1/research/sources/search", json={"query": "x", "year_from": 2020, "year_to": 2010}).status_code == 422
    assert seeded.post("/api/v1/research/sources/search", json={"query": ""}).status_code == 422
    assert seeded.post("/api/v1/research/sources/search", json={"query": "audit me", "sources": ["arxiv"]}).status_code == 200
    ev = db.execute(select(AuditEvent).where(AuditEvent.action == "research.source.search")).scalars().all()
    assert ev and ev[-1].details["query"] == "audit me"


def test_router_lookup_statuses(app: FastAPI, authed_client: TestClient) -> None:
    mode = {"m": "ok"}

    def h(req: httpx.Request) -> httpx.Response:
        if mode["m"] == "offline":
            raise httpx.ConnectError("x")
        if mode["m"] == "404":
            return httpx.Response(404)
        return httpx.Response(200, content=fx("crossref_work.json"))

    app.state.research_sources = {"crossref": mk(CrossrefSource, h)}
    url = "/api/v1/research/sources/lookup"
    ok = authed_client.get(url, params={"source": "crossref", "external_id": "10.1234/example.1"})
    assert ok.status_code == 200 and ok.json()["doi"] == "10.1234/example.1"
    app.state.research_sources["crossref"].cache.clear()
    mode["m"] = "404"
    assert authed_client.get(url, params={"source": "crossref", "external_id": "10.1234/zzz"}).status_code == 404
    mode["m"] = "offline"
    r = authed_client.get(url, params={"source": "crossref", "external_id": "10.1234/yyy"})
    assert r.status_code == 503 and r.json()["error"]["code"] == "unavailable"
    assert authed_client.get(url, params={"source": "nope", "external_id": "1"}).status_code == 422


def test_router_rbac_and_unauthenticated(app: FastAPI, client: TestClient, as_user: Callable[..., None],
                                         make_ctx: Callable[..., AuthContext]) -> None:
    assert client.get("/api/v1/research/sources").status_code in (401, 403)
    as_user(make_ctx(permissions={"research:read"}))
    assert client.get("/api/v1/research/sources").status_code == 200
    assert client.post("/api/v1/research/sources/search", json={"query": "x"}).status_code == 403
    assert client.get("/api/v1/research/sources/lookup", params={"source": "arxiv", "external_id": "1"}).status_code == 403
    as_user(make_ctx(permissions={"research:source"}))
    assert client.get("/api/v1/research/sources").status_code == 403


def test_query_log_tenant_isolated(seeded: TestClient, db: Any, make_ctx: Callable[..., AuthContext],
                                   as_user: Callable[..., None]) -> None:
    import uuid

    from aurora.research_sources.models import SourceQuery
    from sqlalchemy import select

    seeded.post("/api/v1/research/sources/search", json={"query": "tenant-a", "sources": ["arxiv"]})
    other = uuid.uuid4()
    db.info["tenant_id"] = other
    assert db.execute(select(SourceQuery)).scalars().all() == []


# ---- optional live smoke (skipped unless AURORA_LIVE_TESTS=1) ---------------------------------------------------------
@pytest.mark.skipif(os.environ.get("AURORA_LIVE_TESTS") != "1", reason="live smoke test: set AURORA_LIVE_TESTS=1")
def test_live_smoke() -> None:
    a, c = ArxivSource(), CrossrefSource()
    ra = a.search("quantum error correction", limit=2)
    rc = c.search("quantum error correction", limit=2)
    assert ra.status in (SourceStatus.ok, SourceStatus.offline, SourceStatus.rate_limited), ra
    assert rc.status in (SourceStatus.ok, SourceStatus.offline, SourceStatus.rate_limited), rc
    for s, r in ((a, ra), (c, rc)):
        if r.status == SourceStatus.ok:
            assert r.records and r.records[0].title and r.records[0].attribution
            s.mark_live_verified()
            assert s.health().live_verified
    json.dumps([x.model_dump(mode="json") for x in ra.records + rc.records])
