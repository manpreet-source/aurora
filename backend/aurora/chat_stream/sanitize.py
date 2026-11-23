"""Output hygiene: chain-of-thought filter for streamed text, copy-safe markdown export."""

from __future__ import annotations

import re

_OPEN_RE = re.compile(r"<(think|thinking|reasoning)>", re.IGNORECASE)
_OPEN_TAGS = ("<think>", "<thinking>", "<reasoning>")


def _partial_suffix(text: str, tags: tuple[str, ...] | list[str]) -> int:
    """Length of the longest suffix of `text` that is a strict prefix of one of `tags` (case-insensitive)."""
    low = text.lower()
    best = 0
    for tag in tags:
        for k in range(min(len(tag) - 1, len(low)), 0, -1):
            if low.endswith(tag[:k]):
                best = max(best, k)
                break
    return best


class ReasoningFilter:
    """Streaming filter that removes <think>/<thinking>/<reasoning> blocks (chain-of-thought is never exposed
    or persisted). Handles tags split across chunks; an unterminated block is dropped."""

    def __init__(self) -> None:
        self._buf = ""
        self._close: str | None = None

    def feed(self, delta: str) -> str:
        self._buf += delta
        out: list[str] = []
        while True:
            if self._close is None:
                m = _OPEN_RE.search(self._buf)
                if m:
                    out.append(self._buf[:m.start()])
                    self._close = f"</{m.group(1).lower()}>"
                    self._buf = self._buf[m.end():]
                    continue
                keep = _partial_suffix(self._buf, _OPEN_TAGS)
                cut = len(self._buf) - keep
                out.append(self._buf[:cut])
                self._buf = self._buf[cut:]
                break
            idx = self._buf.lower().find(self._close)
            if idx >= 0:
                self._buf = self._buf[idx + len(self._close):]
                self._close = None
                continue
            keep = _partial_suffix(self._buf, [self._close])
            self._buf = self._buf[len(self._buf) - keep:] if keep else ""
            break
        return "".join(out)

    def flush(self) -> str:
        out = self._buf if self._close is None else ""
        self._buf = ""
        return out


# ---- copy-safe export ----------------------------------------------------------------------------------------
_INVISIBLE_RE = re.compile(r"[\u200b-\u200f\u202a-\u202e\u2060-\u2064\u2066-\u2069\ufeff\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_IMAGE_RE = re.compile(r"!\[([^\]]*)\]\(([^)\s]*)[^)]*\)")
_FORGED_HEADING_RE = re.compile(r"^(\s{0,3})(#{1,6}\s*(?:user|assistant|system|tool)\b)", re.IGNORECASE)
_FENCE_RE = re.compile(r"^\s{0,3}(```|~~~)")


def one_line(text: str, limit: int = 200) -> str:
    return _INVISIBLE_RE.sub("", " ".join(text.split()))[:limit]


def safe_markdown(text: str) -> str:
    """Neutralise things that misbehave when exported markdown is pasted elsewhere: invisible/bidi characters,
    remote images (tracking/exfiltration), raw HTML and forged role headings. Fenced code is kept verbatim apart from
    invisible characters."""
    text = _INVISIBLE_RE.sub("", text.replace("\r\n", "\n"))
    out: list[str] = []
    in_fence = False
    for line in text.split("\n"):
        if _FENCE_RE.match(line):
            in_fence = not in_fence
            out.append(line)
            continue
        if in_fence:
            out.append(line)
            continue
        line = _IMAGE_RE.sub(lambda m: f"[image removed: {m.group(1) or 'untitled'}]", line)
        line = line.replace("<", "&lt;")
        line = _FORGED_HEADING_RE.sub(lambda m: m.group(1) + "\\" + m.group(2), line)
        out.append(line)
    return "\n".join(out)


def slug(text: str, default: str = "conversation") -> str:
    s = re.sub(r"[^A-Za-z0-9._-]+", "-", one_line(text, 60)).strip("-.")
    return s or default
