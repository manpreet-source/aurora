"""Pure pipeline stages: extract, normalise, chunk, classify. No DB, no network."""

from __future__ import annotations

import hashlib
import io
from dataclasses import dataclass

from ..contracts.documents import DocClass

SUPPORTED_TYPES = ("text/plain", "text/markdown", "application/pdf")
MAX_PDF_PAGES = 500
CLASSIFIER = "rule_based_keywords_v1"


class ExtractError(Exception):
    """Validation/extraction failure; the message becomes the recorded reject reason."""


@dataclass(frozen=True)
class Extracted:
    text: str
    page_starts: list[int]  # char offset where each page (1-based) begins; empty for non-paged formats


def normalise(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n").replace("\x00", "")


def content_hash(text: str) -> str:
    """Hash of whitespace-collapsed, case-preserved text: identical content re-flowed differently still dedups."""
    return hashlib.sha256(" ".join(text.split()).encode()).hexdigest()


def extract(data: bytes, content_type: str) -> Extracted:
    if content_type in ("text/plain", "text/markdown"):
        try:
            return Extracted(normalise(data.decode("utf-8")), [])
        except UnicodeDecodeError as exc:
            raise ExtractError("File is not valid UTF-8 text") from exc
    if content_type == "application/pdf":
        return _extract_pdf(data)
    raise ExtractError(f"Unsupported content type {content_type!r}; supported: {', '.join(SUPPORTED_TYPES)}")


def _extract_pdf(data: bytes) -> Extracted:
    try:
        from pypdf import PdfReader
    except ImportError as exc:  # pragma: no cover - pypdf is pre-installed
        raise ExtractError("PDF extraction unavailable: pypdf is not installed") from exc
    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            raise ExtractError("Encrypted PDFs are not supported")
        if len(reader.pages) > MAX_PDF_PAGES:
            raise ExtractError(f"PDF has more than {MAX_PDF_PAGES} pages")
        parts: list[str] = []
        starts: list[int] = []
        pos = 0
        for page in reader.pages:
            starts.append(pos)
            t = normalise(page.extract_text() or "")
            parts.append(t)
            pos += len(t) + 2  # joined with a blank line
        return Extracted("\n\n".join(parts), starts)
    except ExtractError:
        raise
    except Exception as exc:  # noqa: BLE001 - malformed PDFs raise many pypdf-specific errors
        raise ExtractError(f"PDF could not be parsed ({type(exc).__name__})") from exc


@dataclass(frozen=True)
class RawChunk:
    index: int
    text: str
    start: int
    end: int
    page: int | None


def _break_point(text: str, start: int, end: int) -> int:
    """Prefer a paragraph, then sentence, then word boundary in the latter half of the window."""
    floor = start + (end - start) // 2
    for sep in ("\n\n", "\n", ". ", " "):
        i = text.rfind(sep, floor, end)
        if i != -1:
            return i + len(sep)
    return end


def chunk(text: str, size: int, overlap: int, page_starts: list[int] | None = None) -> list[RawChunk]:
    if size < 1 or not 0 <= overlap < size:
        raise ValueError("require 0 <= overlap < size")
    out: list[RawChunk] = []
    seen: set[str] = set()
    n, pos = len(text), 0
    while pos < n:
        end = n if n - pos <= size else _break_point(text, pos, pos + size)
        piece = text[pos:end]
        h = hashlib.sha256(" ".join(piece.split()).encode()).hexdigest()
        if piece.strip() and h not in seen:  # chunk-level dedup within the document
            seen.add(h)
            page = None
            if page_starts:
                page = max(i for i, s in enumerate(page_starts, 1) if s <= pos)
            out.append(RawChunk(len(out), piece, pos, end, page))
        if end >= n:
            break
        pos = max(end - overlap, pos + 1)
    return out


_RULES: dict[DocClass, tuple[str, ...]] = {
    DocClass.scientific: ("abstract", "doi:", "et al", "methodology", "hypothesis", "references", "arxiv",
                          "we propose", "experiment", "dataset", "p-value"),
    DocClass.code: ("def ", "import ", "function ", "return ", "class ", "#include", "```", "const ", "=> ", "{"),
    DocClass.legal: ("hereby", "agreement", "liability", "pursuant", "governing law", "indemnif", "whereas",
                     "jurisdiction", "terms and conditions"),
    DocClass.business: ("revenue", "invoice", "quarter", "stakeholder", "kpi", "budget", "customer", "market",
                        "profit", "roadmap"),
}


def classify(text: str) -> DocClass:
    """Keyword-count heuristic (labelled rule-based in the document source): needs >= 3 hits and a clear winner."""
    if not text.strip():
        return DocClass.unknown
    low = text.lower()
    scores = {c: sum(low.count(k) for k in kws) for c, kws in _RULES.items()}
    best = max(scores, key=lambda c: scores[c])
    ordered = sorted(scores.values(), reverse=True)
    if ordered[0] >= 3 and ordered[0] > ordered[1]:
        return best
    return DocClass.general


