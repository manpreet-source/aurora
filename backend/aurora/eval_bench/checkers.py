"""Deterministic answer checkers. Pure functions: (checker spec, expected, model output) -> ItemCheck.

`unit_tests` is NOT handled here: it needs the sandbox and lives in runner.py."""

from __future__ import annotations

import json
import math
import re
from typing import Any

from ..contracts.protocols import ItemCheck

MAX_OUTPUT_CHARS = 20_000
_ANSWER = re.compile(r"(?im)^\s*(?:final\s+)?answer\s*:\s*(.+?)\s*$")
_NUMBER = re.compile(r"[-+]?(?:\d[\d,]*\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")
_FENCE = re.compile(r"```(?:[a-zA-Z0-9_+-]*)\n(.*?)```", re.S)


def final_answer(output: str) -> str:
    out = output[:MAX_OUTPUT_CHARS]
    m = _ANSWER.findall(out)
    return (m[-1] if m else out).strip()


def extract_code(output: str) -> str:
    blocks = _FENCE.findall(output[:MAX_OUTPUT_CHARS])
    return (blocks[0] if blocks else output).strip("\n")


def _norm(s: str, case_sensitive: bool = False) -> str:
    s = re.sub(r"\s+", " ", s.strip()).strip(" .\"'`")
    return s if case_sensitive else s.casefold()


def _passed(ok: bool, detail: str) -> ItemCheck:
    return ItemCheck(verdict="passed" if ok else "failed", detail=detail)


def check_exact(spec: dict[str, Any], expected: Any, output: str) -> ItemCheck:
    cs = bool(spec.get("case_sensitive", False))
    accepted = [str(expected), *[str(a) for a in spec.get("accept", [])]]
    got = _norm(final_answer(output), cs)
    ok = any(got == _norm(a, cs) for a in accepted)
    return _passed(ok, "exact match" if ok else f"expected {accepted[0]!r}, got {got[:120]!r}")


def check_numeric(spec: dict[str, Any], expected: Any, output: str) -> ItemCheck:
    try:
        want = float(expected)
    except (TypeError, ValueError):
        return ItemCheck(verdict="error", detail="dataset item has a non-numeric expected value")
    nums = _NUMBER.findall(final_answer(output))
    if not nums:
        return ItemCheck(verdict="failed", detail="no number found in the answer")
    try:
        got = float(nums[-1].replace(",", ""))
    except ValueError:
        return ItemCheck(verdict="failed", detail="unparseable number in the answer")
    abs_tol, rel_tol = float(spec.get("abs_tol", 1e-6)), float(spec.get("rel_tol", 0.0))
    ok = math.isclose(got, want, rel_tol=rel_tol, abs_tol=abs_tol)
    return _passed(ok, f"got {got:g}, expected {want:g} (abs_tol={abs_tol:g}, rel_tol={rel_tol:g})")


def check_regex(spec: dict[str, Any], expected: Any, output: str) -> ItemCheck:
    pattern = spec.get("pattern") or (expected if isinstance(expected, str) else None)
    if not pattern:
        return ItemCheck(verdict="error", detail="regex checker without pattern")
    flags = re.I if spec.get("ignore_case", True) else 0
    try:
        ok = re.search(pattern, output[:MAX_OUTPUT_CHARS], flags) is not None
    except re.error as exc:
        return ItemCheck(verdict="error", detail=f"invalid pattern: {exc}")
    return _passed(ok, "pattern matched" if ok else "pattern did not match")


def check_contains(spec: dict[str, Any], expected: Any, output: str) -> ItemCheck:
    values = spec.get("values") or (expected if isinstance(expected, list) else [expected])
    values = [str(v) for v in values if v is not None]
    if not values:
        return ItemCheck(verdict="error", detail="contains checker without values")
    hay = output[:MAX_OUTPUT_CHARS].casefold()
    hits = [v for v in values if v.casefold() in hay]
    ok = bool(hits) if spec.get("mode") == "any" else len(hits) == len(values)
    return _passed(ok, f"found {len(hits)}/{len(values)} required strings")


def _parse_set(text: str) -> set[str]:
    text = text.strip()
    try:
        data = json.loads(text)
        if isinstance(data, list):
            return {_norm(str(x)) for x in data}
    except ValueError:
        pass
    text = text.strip("[]{}() ")
    return {_norm(p) for p in re.split(r"[,;\n]", text) if _norm(p)}


def check_set_match(spec: dict[str, Any], expected: Any, output: str) -> ItemCheck:
    if not isinstance(expected, list):
        return ItemCheck(verdict="error", detail="set_match needs a list `expected`")
    want = {_norm(str(x)) for x in expected}
    got = _parse_set(final_answer(output))
    ok = got == want
    return _passed(ok, "sets equal" if ok else f"missing={sorted(want - got)[:5]} extra={sorted(got - want)[:5]}")


def _find_json(text: str) -> Any:
    text = text[:MAX_OUTPUT_CHARS]
    for cand in [*_FENCE.findall(text), text]:
        cand = cand.strip()
        for i, ch in enumerate(cand):
            if ch in "[{":
                try:
                    return json.JSONDecoder().raw_decode(cand[i:])[0]
                except ValueError:
                    continue
    return None


def check_tool_trace(spec: dict[str, Any], expected: Any, output: str) -> ItemCheck:
    """The model PROPOSES a call trace as JSON [{"tool":..,"args":{..}}]; no tool is executed by the benchmark."""
    if not isinstance(expected, list):
        return ItemCheck(verdict="error", detail="tool_trace needs a list `expected`")
    data = _find_json(output)
    if isinstance(data, dict):
        data = data.get("calls") or data.get("tool_calls") or [data]
    if not isinstance(data, list) or not all(isinstance(c, dict) for c in data):
        return ItemCheck(verdict="failed", detail="output contains no JSON list of tool calls")
    if [c.get("tool") for c in data] != [e.get("tool") for e in expected]:
        return ItemCheck(verdict="failed",
                         detail=f"tool sequence {[c.get('tool') for c in data]} != {[e.get('tool') for e in expected]}")
    for got, want in zip(data, expected, strict=True):
        gargs = got.get("args") or {}
        for k, v in (want.get("args") or {}).items():
            if gargs.get(k) != v:
                return ItemCheck(verdict="failed", detail=f"argument {k!r} of {want.get('tool')!r}: {gargs.get(k)!r} != {v!r}")
    return ItemCheck(verdict="passed", detail="tool sequence and required arguments match (calls not executed)")


CHECKERS = {"exact": check_exact, "numeric": check_numeric, "regex": check_regex, "contains": check_contains,
            "set_match": check_set_match, "tool_trace": check_tool_trace}


def check_item(item: dict[str, Any], output: str) -> ItemCheck:
    spec = item.get("checker") or {}
    fn = CHECKERS.get(str(spec.get("kind")))
    if fn is None:
        return ItemCheck(verdict="error", detail=f"checker kind {spec.get('kind')!r} not supported here")
    return fn(spec, item.get("expected"), output)
