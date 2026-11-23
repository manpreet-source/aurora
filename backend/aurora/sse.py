"""Server-Sent Events helpers. Wire format is specified in docs/CONTRACT.md section 7."""

from __future__ import annotations

import json
from collections.abc import Iterable, Iterator
from typing import Any

from fastapi.responses import StreamingResponse

SSE_HEADERS = {"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no", "Connection": "keep-alive"}


def sse_event(event: str, data: Any, *, id: str | int | None = None, retry_ms: int | None = None) -> str:
    """Encode one event. `data` is JSON-encoded on a single line."""
    out = []
    if id is not None:
        out.append(f"id: {id}")
    out.append(f"event: {event}")
    if retry_ms is not None:
        out.append(f"retry: {retry_ms}")
    out.append("data: " + json.dumps(data, separators=(",", ":"), default=str))
    return "\n".join(out) + "\n\n"


def sse_comment(text: str = "ping") -> str:
    return f": {text}\n\n"


def sse_response(gen: Iterable[str] | Iterator[str]) -> StreamingResponse:
    return StreamingResponse(gen, media_type="text/event-stream", headers=SSE_HEADERS)


def parse_sse(text: str) -> list[dict[str, Any]]:
    """Parse an SSE body into [{event, id, data}] (tests / clients). Comments are skipped."""
    events = []
    for block in text.replace("\r\n", "\n").split("\n\n"):
        ev: dict[str, Any] = {"event": "message", "id": None, "data": None}
        seen = False
        for line in block.split("\n"):
            if not line or line.startswith(":"):
                continue
            k, _, v = line.partition(":")
            v = v.lstrip(" ")
            seen = True
            if k == "data":
                ev["data"] = json.loads(v)
            elif k in ("event", "id"):
                ev[k] = v
        if seen:
            events.append(ev)
    return events
