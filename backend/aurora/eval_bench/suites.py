"""Suite registry: JSONL datasets (`<datasets>/evaluation/*.jsonl` + bundled) and code-defined `benchmark_suite` plugins."""

from __future__ import annotations

import json
import logging
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .. import registry
from ..contracts.eval_bench import CheckerKind, SuiteCategory, SuiteOut

log = logging.getLogger("aurora.eval_bench")
BUNDLED_DIR = Path(__file__).parent / "bundled"
REQUIRED = ("id", "suite", "version", "category", "prompt", "checker")


@dataclass
class Suite:
    key: str
    category: SuiteCategory
    version: str
    items: list[dict[str, Any]]
    dataset_path: str
    licence: str
    checker_kinds: list[CheckerKind]
    plugin: Any = None  # BenchmarkSuite plugin (code-defined) or None for JSONL suites
    skipped_lines: int = 0
    errors: list[str] = field(default_factory=list)


_lock = threading.RLock()
_suites: dict[str, Suite] = {}
_datasets_dir: Path | None = None


def _valid_item(obj: Any) -> str | None:
    if not isinstance(obj, dict):
        return "not an object"
    for k in REQUIRED:
        if k not in obj:
            return f"missing {k}"
    try:
        SuiteCategory(obj["category"])
    except ValueError:
        return "unknown category"
    ck = obj["checker"]
    if not isinstance(ck, dict):
        return "checker is not an object"
    try:
        CheckerKind(str(ck.get("kind")))
    except ValueError:
        return "unknown checker kind"
    return None


def _load_file(path: Path, rel: str, out: dict[str, Suite]) -> None:
    for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            obj = json.loads(line)
        except ValueError:
            obj = None
        bad = _valid_item(obj) if obj is not None else "invalid JSON"
        if bad:
            key = path.stem
            bs = out.setdefault(key, Suite(key, SuiteCategory.reasoning, "?", [], rel, "unknown", []))
            bs.skipped_lines += 1
            bs.errors.append(f"line {n}: {bad}")
            continue
        s = out.get(obj["suite"])
        if s is None or (s.items == [] and s.version == "?"):
            s = out[obj["suite"]] = Suite(obj["suite"], SuiteCategory(obj["category"]), str(obj["version"]), [], rel,
                                          str(obj.get("licence", "unspecified")), [])
        if str(obj["version"]) != s.version or SuiteCategory(obj["category"]) != s.category:
            s.skipped_lines += 1
            s.errors.append(f"line {n}: version/category differs from the suite's first item")
            continue
        if any(i["id"] == obj["id"] for i in s.items):
            s.skipped_lines += 1
            s.errors.append(f"line {n}: duplicate id {obj['id']}")
            continue
        s.items.append(obj)
        k = CheckerKind(obj["checker"]["kind"])
        if k not in s.checker_kinds:
            s.checker_kinds.append(k)


def scan(datasets_dir: Path | None) -> dict[str, Suite]:
    found: dict[str, Suite] = {}
    roots: list[tuple[Path, str]] = [(BUNDLED_DIR, "bundled:")]  # datasets dir is scanned last and wins on key clashes
    if datasets_dir is not None:
        roots.append((datasets_dir / "evaluation", "evaluation/"))
    for root, prefix in roots:
        if not root.is_dir():
            continue
        local: dict[str, Suite] = {}
        for f in sorted(root.glob("*.jsonl")):
            try:
                _load_file(f, f"{prefix}{f.name}", local)
            except (OSError, UnicodeDecodeError) as exc:
                log.warning("eval dataset %s unreadable: %s", f, exc)
        found.update(local)
    for name, plug in registry.list_plugins("benchmark_suite").items():
        try:
            items = [i for i in plug.items() if isinstance(i, dict) and "id" in i and "prompt" in i]
            cat = SuiteCategory(str(plug.category))
        except Exception as exc:  # noqa: BLE001 - a broken plugin must not break the registry
            log.warning("benchmark_suite plugin %s failed: %s", name, exc)
            continue
        found.setdefault(plug.key, Suite(plug.key, cat, str(plug.version), items, f"plugin:{name}", "unspecified", [],
                                         plugin=plug))
    return found


def reload(datasets_dir: Path | None = None) -> dict[str, Suite]:
    global _datasets_dir
    with _lock:
        if datasets_dir is not None:
            _datasets_dir = datasets_dir
        fresh = scan(_datasets_dir)
        _suites.clear()
        _suites.update(fresh)
        return dict(_suites)


def configure(datasets_dir: Path | None) -> None:
    global _datasets_dir
    with _lock:
        _datasets_dir = datasets_dir


def all_suites() -> dict[str, Suite]:
    with _lock:
        if not _suites:
            reload()
        return dict(_suites)


def availability(s: Suite) -> tuple[bool, str | None]:
    if not s.items:
        return False, "no valid items" + (f" ({s.errors[0]})" if s.errors else "")
    if CheckerKind.unit_tests in s.checker_kinds and registry.get_service("sandbox") is None:
        return False, "sandbox module is not available: coding items cannot be executed"
    return True, None


def to_out(s: Suite) -> SuiteOut:
    ok, why = availability(s)
    return SuiteOut(key=s.key, title=s.key.replace("-", " ").title(), category=s.category, version=s.version,
                    item_count=len(s.items), dataset_path=s.dataset_path, checker_kinds=s.checker_kinds,
                    licence=s.licence, available=ok, unavailable_reason=why)
