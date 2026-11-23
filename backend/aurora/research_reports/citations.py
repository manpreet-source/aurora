"""Citation integrity: every citation in a report must resolve to a STORED source (a paper of the project)."""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence

from ..contracts.research_reports import CitationCheckOut

_REF = re.compile(r"\[ref:([^\]]+)\]")  # an experiment reference that did not resolve to a stored paper
_BRACKET = re.compile(r"\[(?:cite:|@)\s*([^\]\s]+)\s*\]", re.I)
_PAPER = re.compile(r"\bpaper:([0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12})")
_DOI = re.compile(r"\b10\.\d{4,9}/[^\s\]\)>,;\"'<]+", re.I)
_TRAIL = ".,;:)"
# bibliographic-looking forms we cannot resolve; they are always reported as unresolved, never silently passed
_OTHER = (
    re.compile(r"\barxiv:\s*\d{4}\.\d{4,5}(?:v\d+)?", re.I),
    re.compile(r"\bpmid:?\s*\d{5,9}\b", re.I),
    re.compile(r"\b[A-Z][A-Za-z\-']+ et al\.?,?\s*\(?\d{4}[a-z]?\)?"),
    re.compile(r"\b[A-Z][A-Za-z\-']+ (?:and|&) [A-Z][A-Za-z\-']+,?\s*\(\d{4}[a-z]?\)"),
)
_URL = re.compile(r"https?://[^\s\]\)>\"'<]+", re.I)


def norm_doi(value: str | None) -> str | None:
    if not value:
        return None
    m = _DOI.search(value)
    return m.group(0).rstrip(_TRAIL).lower() if m else None


def known_keys(papers: Iterable[object]) -> set[str]:
    """Identifiers that count as 'stored sources': paper ids, DOIs (incl. DOIs inside stored URLs), external ids."""
    keys: set[str] = set()
    for p in papers:
        keys.add(str(p.id).lower())  # type: ignore[attr-defined]
        for d in (norm_doi(getattr(p, "doi", None)), norm_doi(getattr(p, "url", None))):
            if d:
                keys.add(d)
        if getattr(p, "url", None):
            keys.add("url:" + str(p.url).strip().rstrip(_TRAIL).lower())  # type: ignore[attr-defined]
        if getattr(p, "retrieved_at", None) is not None:  # system-written attribution of a fetched record
            for m in _URL.finditer(str(getattr(p, "attribution", "") or "")):
                keys.add("url:" + m.group(0).rstrip(_TRAIL).lower())
        ext, src = getattr(p, "external_id", None), getattr(p, "source", None)
        # external ids only count for rows that were really fetched, and are namespaced by source
        if ext and src and getattr(p, "retrieved_at", None) is not None:
            keys.add(f"{src}:{str(ext).strip().lower()}")
            keys.add(str(ext).strip().lower())
    return keys


def extract_citations(text: str) -> tuple[list[str], list[str]]:
    """Return (citations, always_unknown). Order preserved, duplicates removed."""
    found: list[str] = []
    unknown: list[str] = []

    def take(rx: re.Pattern[str], s: str, kind: str) -> str:
        def sub(m: re.Match[str]) -> str:
            val = m.group(1).strip()
            if kind == "ref":
                unknown.append(f"ref:{val}")
            else:
                found.append(val.rstrip(_TRAIL).lower() if kind != "paper" else val.lower())
            return " "
        return rx.sub(sub, s)

    rest = take(_REF, text, "ref")
    rest = take(_BRACKET, rest, "cite")
    rest = take(_PAPER, rest, "paper")
    for m in _URL.finditer(rest):
        u = m.group(0).rstrip(_TRAIL).lower()
        if not _DOI.search(u):
            found.append("url:" + u)  # resolves only if it is the stored URL of a project paper
    rest = _URL.sub(" ", rest)
    for m in _DOI.finditer(rest):
        found.append(m.group(0).rstrip(_TRAIL).lower())
    rest = _DOI.sub(" ", rest)
    for rx in _OTHER:
        for m in rx.finditer(rest):
            unknown.append("unresolved:" + " ".join(m.group(0).split())[:120].rstrip(_TRAIL))
    return list(dict.fromkeys(found)), list(dict.fromkeys(unknown))


def check_citations(texts: Sequence[str], papers: Iterable[object]) -> CitationCheckOut:
    keys = known_keys(papers)
    cited: list[str] = []
    unknown: list[str] = []
    for t in texts:
        c, u = extract_citations(t)
        cited.extend(c)
        unknown.extend(u)
    cited = list(dict.fromkeys(cited))
    bad = list(dict.fromkeys(unknown + [c for c in cited if c not in keys]))
    total = len(set(cited) | set(unknown))
    if bad:
        detail = f"{len(bad)} citation(s) are not present in the stored sources of this project; the report is not exportable."
    elif total == 0:
        detail = "No recognised citations found. Free-text sections are user-authored and are not citation-checked; this is not an integrity guarantee."
    else:
        detail = f"All {total} citation(s) resolve to stored sources."
    return CitationCheckOut(ok=not bad, checked=total, unknown_citations=bad, detail=detail)
