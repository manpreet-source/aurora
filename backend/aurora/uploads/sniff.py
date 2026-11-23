"""Magic-byte content sniffing, filename sanitising and text extraction. Pure functions, no I/O."""

from __future__ import annotations

import io
import json
import logging
import re
import unicodedata
from pathlib import PurePosixPath

from ..contracts.conversations import ALLOWED_UPLOAD_TYPES

log = logging.getLogger(__name__)

MAX_FILENAME = 120
PREVIEW_CHARS = 2048
_TEXT_TYPES = {"text/plain", "text/markdown", "text/csv", "application/json"}
_WINDOWS_RESERVED = {"con", "prn", "aux", "nul", *(f"com{i}" for i in range(1, 10)), *(f"lpt{i}" for i in range(1, 10))}


def sanitize_filename(raw: str | None) -> str:
    """Strip path components, control/unsafe chars, leading dots; cap at 120 chars keeping the extension."""
    name = unicodedata.normalize("NFKC", raw or "")
    name = name.replace("\\", "/").split("/")[-1]
    name = re.sub(r"[\x00-\x1f\x7f]", "", name)
    name = re.sub(r"[^\w.\- ()\[\]]", "_", name, flags=re.UNICODE).strip(" .")
    if not name:
        return "upload"
    p = PurePosixPath(name)
    stem, ext = p.stem, p.suffix
    if stem.lower() in _WINDOWS_RESERVED:
        stem = f"_{stem}"
    if len(ext) > 16:
        ext = ext[:16]
    stem = stem[: MAX_FILENAME - len(ext)] or "upload"
    return f"{stem}{ext}"


def extension(filename: str) -> str:
    return PurePosixPath(filename).suffix.lower()


def _sniff_binary(data: bytes) -> str | None:
    if data.startswith(b"%PDF-"):
        return "application/pdf"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    return None


def decode_text(data: bytes) -> str | None:
    """Strict UTF-8 (BOM tolerated); None if not clean text (NUL bytes or invalid UTF-8)."""
    if b"\x00" in data:
        return None
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return None


def sniff_type(data: bytes, filename: str) -> str | None:
    """Content type from the bytes (the client-claimed type is never consulted). The extension only disambiguates
    among text subtypes. Returns None when the content is not an allowed type or contradicts the extension."""
    ext = extension(filename)
    binary = _sniff_binary(data)
    if binary is not None:
        return binary if ext in ALLOWED_UPLOAD_TYPES[binary] else None
    text = decode_text(data)
    if text is None:
        return None
    for ctype in _TEXT_TYPES:
        if ext in ALLOWED_UPLOAD_TYPES[ctype]:
            if ctype == "application/json":
                try:
                    json.loads(text)
                except ValueError:
                    return None
            return ctype
    return None


def extract_text(data: bytes, content_type: str, *, limit: int = 200_000) -> str | None:
    """Plain text for text types, and for PDF when `pypdf` is installed. None when not extractable (images, no lib)."""
    if content_type in _TEXT_TYPES:
        return (decode_text(data) or "")[:limit]
    if content_type == "application/pdf":
        try:
            from pypdf import PdfReader  # optional dependency
        except ImportError:
            return None
        try:
            reader = PdfReader(io.BytesIO(data))
            if reader.is_encrypted:
                return None
            parts: list[str] = []
            total = 0
            for page in reader.pages:
                t = page.extract_text() or ""
                parts.append(t)
                total += len(t)
                if total >= limit:
                    break
            return "\n".join(parts)[:limit]
        except Exception:  # noqa: BLE001 - malformed PDF: report as not extractable, but log it
            log.warning("pdf text extraction failed", exc_info=True)
            return None
    return None


def chunk_text(text: str, size: int = 4000, max_chunks: int = 20) -> list[str]:
    """Paragraph-aware chunks of <= size chars (hard split for oversized paragraphs)."""
    chunks: list[str] = []
    cur = ""
    for para in re.split(r"\n\s*\n", text):
        para = para.strip()
        if not para:
            continue
        while len(para) > size:
            if cur:
                chunks.append(cur)
                cur = ""
            chunks.append(para[:size])
            para = para[size:]
        if len(cur) + len(para) + 2 > size and cur:
            chunks.append(cur)
            cur = para
        else:
            cur = f"{cur}\n\n{para}" if cur else para
    if cur:
        chunks.append(cur)
    return chunks[:max_chunks]
