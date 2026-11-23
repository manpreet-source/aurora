"""arXiv adapter (Atom feed from the public API at export.arxiv.org, parsed with defusedxml)."""

from __future__ import annotations

import re
from datetime import date
from typing import Any

from ..contracts.research_sources import SourceName, SourceRecord, SourceSearchResult, SourceStatus
from .base import BaseSource, parse_xml

ATOM = "{http://www.w3.org/2005/Atom}"
OS = "{http://a9.com/-/spec/opensearch/1.1/}"
ARXIV = "{http://arxiv.org/schemas/atom}"
API_URL = "https://export.arxiv.org/api/query"

_NEW_ID = re.compile(r"^\d{4}\.\d{4,5}(v\d+)?$")
_OLD_ID = re.compile(r"^[a-z\-]+(\.[A-Z]{2})?/\d{7}(v\d+)?$")
_WS = re.compile(r"\s+")


def _clean(s: str | None) -> str:
    return _WS.sub(" ", s or "").strip()


def valid_arxiv_id(value: str) -> bool:
    return bool(_NEW_ID.match(value) or _OLD_ID.match(value))


def _strip_version(i: str) -> str:
    return re.sub(r"v\d+$", "", i)


def parse_feed(data: bytes, retrieved_at: Any, attribution: str) -> tuple[list[SourceRecord], int | None]:
    root = parse_xml(data)
    total_el = root.find(f"{OS}totalResults")
    total = int(total_el.text) if total_el is not None and (total_el.text or "").strip().isdigit() else None
    out: list[SourceRecord] = []
    for e in root.findall(f"{ATOM}entry"):
        eid = _clean(e.findtext(f"{ATOM}id"))
        if "/api/errors" in eid:  # arXiv reports API errors as an entry; never turn that into a record
            raise ValueError(f"arXiv API error: {_clean(e.findtext(f'{ATOM}summary'))[:200]}")
        ext = _strip_version(eid.rsplit("/abs/", 1)[-1]) if "/abs/" in eid else ""
        title = _clean(e.findtext(f"{ATOM}title"))
        if not ext or not title:
            continue
        pub = _clean(e.findtext(f"{ATOM}published"))[:10]
        try:
            pdate: date | None = date.fromisoformat(pub)
        except ValueError:
            pdate = None
        doi = _clean(e.findtext(f"{ARXIV}doi")) or None
        journal = _clean(e.findtext(f"{ARXIV}journal_ref")) or None
        prim = e.find(f"{ARXIV}primary_category")
        venue = journal or (f"arXiv:{prim.get('term')}" if prim is not None and prim.get("term") else "arXiv")
        out.append(SourceRecord(
            source=SourceName.arxiv, external_id=ext, title=title,
            authors=[_clean(a.findtext(f"{ATOM}name")) for a in e.findall(f"{ATOM}author") if _clean(a.findtext(f"{ATOM}name"))],
            abstract=_clean(e.findtext(f"{ATOM}summary")), published_date=pdate, doi=doi,
            url=f"https://arxiv.org/abs/{ext}", venue=venue,
            license=None,  # the per-paper licence is not in the Atom feed; never guessed
            attribution=attribution, cited_by_count=None, retrieved_at=retrieved_at))
    return out, total


class ArxivSource(BaseSource):
    name = SourceName.arxiv
    base_url = API_URL
    rate_per_second = 1 / 3  # arXiv API terms: at most one request every three seconds
    attribution = ("Thank you to arXiv for use of its open access interoperability. Metadata via the arXiv API "
                   "(arxiv.org); the licence of each paper is chosen by its authors and is not captured here.")

    def _search(self, query: str, limit: int, year_from: int | None, year_to: int | None) -> SourceSearchResult:
        q = f"all:{_clean(query).replace(chr(34), ' ')}"
        if year_from or year_to:
            q += f" AND submittedDate:[{year_from or 1991}01010000 TO {year_to or 2200}12312359]"
        r = self.fetch(self.base_url, {"search_query": q, "start": 0, "max_results": limit,
                                       "sortBy": "relevance", "sortOrder": "descending"})
        if r.status != SourceStatus.ok or r.response is None:
            return SourceSearchResult(status=r.status, detail=r.detail)
        recs, total = parse_feed(r.response.content, self.now(), self.attribution)
        return SourceSearchResult(records=recs, status=SourceStatus.ok, total_hint=total)

    def _get(self, external_id: str) -> tuple[SourceRecord | None, SourceStatus, str]:
        ext = external_id.removeprefix("arXiv:").removeprefix("arxiv:")
        if not valid_arxiv_id(ext):
            return None, SourceStatus.error, "not a valid arXiv identifier"
        r = self.fetch(self.base_url, {"id_list": ext, "max_results": 1})
        if r.status != SourceStatus.ok or r.response is None:
            return None, r.status, r.detail
        recs, _ = parse_feed(r.response.content, self.now(), self.attribution)
        return (recs[0] if recs else None), SourceStatus.ok, ("" if recs else "not found")
