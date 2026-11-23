"""OpenAlex + PubMed adapters against httpx.MockTransport (no network)."""

from __future__ import annotations

import json

import httpx
from aurora.contracts.protocols import ResearchSource
from aurora.contracts.research_sources import SourceName, SourceStatus
from aurora.research_sources.openalex import OpenAlexSource, abstract_from_index
from aurora.research_sources.pubmed import PubMedSource

OA = {"meta": {"count": 42}, "results": [
    {"id": "https://openalex.org/W123", "title": "Graph nets", "doi": "https://doi.org/10.1/ABC",
     "publication_date": "2021-05-04", "cited_by_count": 7,
     "authorships": [{"author": {"display_name": "Ada L"}}, {"author": {"display_name": "Bo K"}}],
     "primary_location": {"license": "cc-by", "source": {"display_name": "J. ML"}},
     "abstract_inverted_index": {"hello": [0], "world": [1, 2]}},
    {"id": "https://openalex.org/W9", "title": None}]}

PM_SEARCH = {"esearchresult": {"count": "2", "idlist": ["222", "111"]}}
PM_XML = b"""<?xml version="1.0"?><PubmedArticleSet>
<PubmedArticle><MedlineCitation><PMID>111</PMID><Article><Journal><Title>J Med</Title><JournalIssue><PubDate>
<Year>2020</Year><Month>Mar</Month><Day>5</Day></PubDate></JournalIssue></Journal>
<ArticleTitle>First <i>study</i></ArticleTitle><Abstract><AbstractText Label="A">Alpha.</AbstractText>
<AbstractText>Beta.</AbstractText></Abstract><AuthorList><Author><LastName>Doe</LastName><ForeName>Jo</ForeName></Author>
</AuthorList></Article></MedlineCitation><PubmedData><ArticleIdList><ArticleId IdType="doi">10.2/X</ArticleId>
</ArticleIdList></PubmedData></PubmedArticle>
<PubmedArticle><MedlineCitation><PMID>222</PMID><Article><Journal><Title>J Two</Title><JournalIssue><PubDate>
<MedlineDate>2019 Dec-2020 Jan</MedlineDate></PubDate></JournalIssue></Journal><ArticleTitle>Second</ArticleTitle>
</Article></MedlineCitation></PubmedArticle></PubmedArticleSet>"""
XXE = b"""<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "boom">]><PubmedArticleSet>&a;</PubmedArticleSet>"""


def _kw(handler):
    return {"transport": httpx.MockTransport(handler), "sleep": lambda s: None}


def test_protocol_and_health_unverified():
    for cls in (OpenAlexSource, PubMedSource):
        s = cls()
        assert isinstance(s, ResearchSource)
        h = s.health()
        assert h.availability.value == "unverified" and not h.live_verified


def test_abstract_index():
    assert abstract_from_index({"a": [0], "b": [1, 2]}) == "a b b"
    assert abstract_from_index(None) == ""


def test_openalex_search_and_params():
    seen: list[httpx.Request] = []

    def h(req):
        seen.append(req)
        return httpx.Response(200, json=OA)

    s = OpenAlexSource(contact_email="x@example.org", **_kw(h))
    res = s.search("graph", limit=5, year_from=2020, year_to=2022)
    assert res.status == SourceStatus.ok and res.total_hint == 42 and len(res.records) == 1
    r = res.records[0]
    assert (r.source, r.external_id, r.doi, r.license, r.venue) == (SourceName.openalex, "W123", "10.1/abc", "cc-by", "J. ML")
    assert r.abstract == "hello world world" and r.authors == ["Ada L", "Bo K"] and r.cited_by_count == 7
    q = seen[0].url.params
    assert q["per-page"] == "5" and "from_publication_date:2020-01-01" in q["filter"] and q["mailto"] == "x@example.org"
    assert s.search("graph", limit=5, year_from=2020, year_to=2022).status == SourceStatus.cached
    assert len(seen) == 1


def test_openalex_get_errors():
    def h(req):
        if req.url.path.endswith("W404"):
            return httpx.Response(404)
        if req.url.path.endswith("W429"):
            return httpx.Response(429, headers={"retry-after": "3"})
        if req.url.path.endswith("W500"):
            return httpx.Response(200, content=b"not json")
        return httpx.Response(200, json=OA["results"][0])

    s = OpenAlexSource(**_kw(h))
    assert s.get("W123").external_id == "W123"
    assert s.get_with_status("W404")[1:] == (SourceStatus.ok, "not found")
    assert s.get_with_status("W429")[1] == SourceStatus.rate_limited
    s = OpenAlexSource(**_kw(h))  # a remote 429 now puts the whole source on cooldown; use a fresh one
    assert s.get_with_status("W500")[1] == SourceStatus.error
    assert s.get_with_status("bad id")[1] == SourceStatus.error


def test_offline_blocked_disabled_redirect():
    def boom(req):
        raise httpx.ConnectError("no network")

    res = OpenAlexSource(**_kw(boom)).search("q")
    assert res.status == SourceStatus.offline and res.records == []
    assert OpenAlexSource(allowlist=["other.example"], **_kw(boom)).search("q").status == SourceStatus.blocked
    assert PubMedSource(enabled=False, **_kw(boom)).search("q").status == SourceStatus.disabled
    red = PubMedSource(**_kw(lambda r: httpx.Response(302, headers={"location": "https://evil.example/"})))
    assert red.search("q").status == SourceStatus.blocked
    assert red.health().availability.value == "unavailable"


def test_pubmed_search_order_and_parse():
    calls: list[str] = []

    def h(req):
        calls.append(req.url.path)
        if req.url.path.endswith("esearch.fcgi"):
            assert req.url.params["mindate"] == "2019" and req.url.params["retmax"] == "3"
            return httpx.Response(200, content=json.dumps(PM_SEARCH).encode())
        assert req.url.params["id"] == "222,111"
        return httpx.Response(200, content=PM_XML)

    s = PubMedSource(**_kw(h))
    res = s.search("cancer", limit=3, year_from=2019)
    assert [r.external_id for r in res.records] == ["222", "111"] and res.total_hint == 2
    first = res.records[1]
    assert first.title == "First study" and first.abstract == "Alpha. Beta." and first.doi == "10.2/x"
    assert first.authors == ["Jo Doe"] and first.published_date.isoformat() == "2020-03-05"
    assert first.license is None and first.url.endswith("/111/")
    assert res.records[0].published_date.year == 2019
    assert len(calls) == 2


def test_pubmed_empty_get_and_invalid():
    s = PubMedSource(**_kw(lambda r: httpx.Response(200, json={"esearchresult": {"count": "0", "idlist": []}})))
    res = s.search("zzz")
    assert res.status == SourceStatus.ok and res.records == []
    assert s.get_with_status("abc")[1] == SourceStatus.error
    g = PubMedSource(**_kw(lambda r: httpx.Response(200, content=PM_XML)))
    assert g.get("PMID:111").external_id == "111"
    assert g.get("999") is None


def test_pubmed_rejects_xxe():
    s = PubMedSource(**_kw(lambda r: httpx.Response(200, content=XXE)))
    rec, status, _ = s.get_with_status("111")
    assert rec is None and status == SourceStatus.error


def test_base_fetch_streaming_cap_cooldown_and_retry() -> None:
    import httpx
    from aurora.contracts.research_sources import SourceName, SourceStatus
    from aurora.research_sources.base import MAX_BODY_BYTES, BaseSource

    class S(BaseSource):
        name = SourceName.openalex
        base_url = "https://api.openalex.org"
        rate_per_second = 1000.0

    pulled = {"n": 0}

    class Big(httpx.SyncByteStream):
        def __iter__(self):  # noqa: ANN204
            for _ in range(200):
                pulled["n"] += 1_000_000
                yield b"x" * 1_000_000

    big = S(transport=httpx.MockTransport(lambda r: httpx.Response(200, stream=Big())), sleep=lambda s: None)
    r = big.fetch("https://api.openalex.org/x")
    assert r.status == SourceStatus.error and pulled["n"] <= MAX_BODY_BYTES + 1_000_000

    calls = {"n": 0}

    def h429(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        return httpx.Response(429, headers={"Retry-After": "3600"})

    s = S(transport=httpx.MockTransport(h429), sleep=lambda s: None)
    for _ in range(3):
        res = s.fetch("https://api.openalex.org/x")
    assert calls["n"] == 1 and res.status == SourceStatus.rate_limited and res.retry_after and res.retry_after > 3000
    assert s.retry_after_seconds() > 3000

    seq = iter([503, 503, 200])
    s2 = S(transport=httpx.MockTransport(lambda r: httpx.Response(next(seq), content=b"ok")), sleep=lambda s: None)
    assert s2.fetch("https://api.openalex.org/x").status == SourceStatus.ok
