"""Small helpers shared by the phase 2-9 integration flows (plain functions; no application code is imported)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

API = "/api/v1"
BUNDLED_EVAL = Path(__file__).resolve().parents[3] / "aurora" / "eval_bench" / "bundled"


def ok(r: Any, code: int | tuple[int, ...] = (200, 201, 202)) -> Any:
    """Assert the status code (with the response body in the failure message) and return the parsed JSON."""
    codes = (code,) if isinstance(code, int) else code
    assert r.status_code in codes, f"{r.request.method} {r.request.url.path} -> {r.status_code}: {r.text[:600]}"
    return r.json() if r.content and r.headers.get("content-type", "").startswith("application/json") else None


def err_code(r: Any) -> str:
    return str(r.json()["error"]["code"])


def audit_actions(c: TestClient) -> list[str]:
    body = ok(c.get(f"{API}/audit/events", params={"limit": 200}))
    return [e["action"] for e in body["items"]]


def bundled_items(suite: str) -> list[dict[str, Any]]:
    return [json.loads(ln) for ln in (BUNDLED_EVAL / f"{suite}.jsonl").read_text().splitlines() if ln.strip()]
