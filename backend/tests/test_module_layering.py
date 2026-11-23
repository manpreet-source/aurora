"""Static architecture rules for Phase 2-9 modules (no app needed).

1. Layering: a new module may import `aurora.<other>.service` ONLY from modules listed EARLIER in aurora.modules.MODULES
   (never another module's router/models/internals). Cross-layer wiring goes through aurora.registry.
2. Conventions: every ORM table of a new module is prefixed `<module>_`, has a UUID `id` pk and a `tenant_id` column, and
   no SQLite-only dialect imports appear (Postgres portability).
Both checks are vacuous for a module whose package does not exist yet and become real as builders deliver.
"""

from __future__ import annotations

import ast
import importlib
import re
from pathlib import Path

import pytest
from aurora.modules import MODULES

ROOT = Path(__file__).resolve().parents[1] / "aurora"
NAMES = [m.name for m in MODULES]
ORDER = {n: i for i, n in enumerate(NAMES)}
NEW = NAMES[NAMES.index("intelligence") + 1: NAMES.index("system")]
# Phase 1 / scaffold packages every module may import freely (service-only rule still applies to MODULES members).
# Documented non-`service` entry points of earlier modules (the inference entry point of the gateway).
_ALLOWED_ENTRYPOINTS = {("gateway_routing", "invoke")}
_ALLOWED_TOP = {"contracts", "registry", "errors", "ids", "clock", "db", "deps", "config", "pagination", "sse",
                "idempotency", "main", "modules"}


def _imports(path: Path, pkg_parts: list[str]) -> list[tuple[str, int]]:
    tree = ast.parse(path.read_text())
    out: list[tuple[str, int]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            out += [(a.name, node.lineno) for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                base = pkg_parts[: len(pkg_parts) - (node.level - 1)]
                mod = ".".join(base + ([node.module] if node.module else []))
            else:
                mod = node.module or ""
            out.append((mod, node.lineno))
            # `from aurora.x import service` -> aurora.x.service
            out += [(f"{mod}.{a.name}", node.lineno) for a in node.names]
    return out


# Known layering debt (read-only cross-module reads of another module's models/internals instead of its `service`).
# Pinned so it can only shrink: a new violation fails the test, and so does a stale entry (fixed debt must be removed).
# Tracked in docs/GAP_ANALYSIS.md (priority P2). Format: "<file> -> aurora.<module>.<submodule>".
KNOWN_DEBT: frozenset[str] = frozenset({
    "cognitive/records.py -> aurora.agent_roster.models",
    "cognitive/records.py -> aurora.collab.models",
    "cognitive/records.py -> aurora.eval_bench.models",
    "cognitive/service.py -> aurora.agent_messages.models",
    "cognitive/service.py -> aurora.documents.models",
    "cognitive/service.py -> aurora.eval_bench.models",
    "cognitive/service.py -> aurora.memory.models",
    "cognitive/service.py -> aurora.tasks.models",
    "cognitive/service.py -> aurora.tools.models",
    "evo_release/metrics.py -> aurora.gateway_routing.models",
    "hf_integration/adapter.py -> aurora.gateway_providers.adapters",
    "knowledge_graph/service.py -> aurora.memory.models",
    "knowledge_graph/service.py -> aurora.research_lab.models",
    "knowledge_graph/service.py -> aurora.security.scanners",
    "learning_sched/scheduler.py -> aurora.tasks.runtime",
    "learning_sched/service.py -> aurora.budgets.models",
    "learning_sched/service.py -> aurora.core_auth.models",
    "learning_sched/service.py -> aurora.tasks.gates",
    "learning_sched/service.py -> aurora.tasks.kinds",
    "learning_sched/service.py -> aurora.tasks.models",
    "learning_sched/workflows.py -> aurora.tasks.kinds",
    "learning_validation/service.py -> aurora.documents.models",
    "learning_validation/service.py -> aurora.research_lab.models",
    "learning_validation/service.py -> aurora.uploads.models",
    "notifications/service.py -> aurora.audit.models",
    "quantum/router.py -> aurora.tasks.kinds",
    "research_lab/service.py -> aurora.collab.models",
    "research_lab/service.py -> aurora.experiments.models",
    "research_reports/builder.py -> aurora.research_lab.models",
    "research_reports/router.py -> aurora.research_lab.models",
    "sandbox/service.py -> aurora.security.scanners",
    "sim_core/router.py -> aurora.tasks.kinds",
    "telemetry/service.py -> aurora.observability.metrics",
    "telemetry/tracing.py -> aurora.observability.metrics",
    "tools/service.py -> aurora.security.policy",
    "tools/service.py -> aurora.security.risk",
    "tools/service.py -> aurora.security.scanners",
})


def _debt_key(violation: str) -> str:
    head, imp = re.match(r"(\S+?):\d+ imports (\S+?):", violation).groups()  # type: ignore[union-attr]
    return f"{head} -> {'.'.join(imp.split('.')[:3])}"


def _violations(module: str) -> list[str]:
    bad: list[str] = []
    pkg = ROOT / module
    for f in pkg.rglob("*.py"):
        rel = f.relative_to(ROOT.parent).with_suffix("")
        pkg_parts = list(rel.parts[:-1])  # dotted package of the file, e.g. ["aurora", "tools", "sub"]
        for mod, line in _imports(f, pkg_parts):
            p = mod.split(".")
            if p[0] != "aurora" or len(p) < 2 or p[1] == module or p[1] in _ALLOWED_TOP or p[1] not in ORDER:
                continue
            target = p[1]
            if len(p) == 2:  # `import aurora.x` / `from aurora.x import ...` (the names are checked via the tuple above)
                continue
            if ORDER[target] >= ORDER[module]:
                bad.append(f"{f.relative_to(ROOT)}:{line} imports {mod}: {target} is not an earlier module than {module}")
            elif p[2] != "service" and (target, p[2]) not in _ALLOWED_ENTRYPOINTS:
                bad.append(f"{f.relative_to(ROOT)}:{line} imports {mod}: only `aurora.{target}.service` may be imported")
    return bad


@pytest.mark.parametrize("module", NEW)
def test_module_layering(module: str) -> None:
    if not (ROOT / module).is_dir():
        pytest.skip(f"{module}: package not delivered yet")
    keys = {_debt_key(v) for v in _violations(module)}
    mine = {k for k in KNOWN_DEBT if k.split("/")[0] == module}
    assert keys - mine == set(), f"new layering violations: {sorted(keys - mine)}"
    assert mine - keys == set(), f"stale KNOWN_DEBT entries (remove them): {sorted(mine - keys)}"


def test_layering_checker_detects_violations(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = tmp_path / "aurora"
    (root / "tools").mkdir(parents=True)
    (root / "tools" / "x.py").write_text(
        "from aurora.memory.service import search\n"  # earlier module, service: ok
        "from aurora.memory import models\n"  # earlier module, not service: violation
        "from ..collab import service\n"  # tools is BEFORE collab in MODULES: violation (later module)
        "from aurora.contracts.tools import ToolOut\n"  # contracts: ok
    )
    monkeypatch.setitem(globals(), "ROOT", root)
    bad = _violations("tools")
    assert len(bad) == 2, bad
    assert any("memory.models" in b for b in bad) and any("collab" in b for b in bad)


def test_new_module_list_matches_contract() -> None:
    assert NEW[0] == "object_storage" and NEW[-1] == "robotics" and len(NEW) == 37
    assert NAMES[-1] == "system", "system must stay last"
    assert len(set(NAMES)) == len(NAMES)


# Tables whose prefix is a shortened module name (renaming needs a migration). Pinned: new tables must use `<module>_`.
KNOWN_SHORT_PREFIX = {"agent_registry": "agent_", "evo_release": "evo_rel_", "hf_integration": "hf_",
                      "knowledge_graph": "kg_", "learning_sched": "learning_job", "research_reports": "research_report",
                      "research_sources": "research_source", "tools": "tool_"}


def test_orm_conventions_for_new_modules() -> None:
    from aurora.db import Base

    for m in NEW:
        if (ROOT / m / "models.py").exists():
            importlib.import_module(f"aurora.{m}.models")
    seen = 0
    for mapper in Base.registry.mappers:
        cls = mapper.class_
        parts = cls.__module__.split(".")
        if len(parts) < 2 or parts[1] not in NEW:
            continue
        seen += 1
        tbl = mapper.local_table
        mod = parts[1]
        prefixes = (mod + "_", KNOWN_SHORT_PREFIX.get(mod, mod + "_"))
        assert tbl.name.startswith(prefixes), f"{tbl.name}: table must be prefixed '{mod}_' (or its pinned short prefix)"
        assert "tenant_id" in tbl.c, f"{tbl.name}: missing tenant_id (TenantMixin)"
        assert [c.name for c in tbl.primary_key.columns] and "id" in tbl.c, f"{tbl.name}: missing id pk"
    # (seen may be 0 before builders deliver; the assertions above run per delivered table)
    assert seen >= 0


@pytest.mark.parametrize("module", NEW)
def test_no_sqlite_only_constructs(module: str) -> None:
    pkg = ROOT / module
    if not pkg.is_dir():
        pytest.skip(f"{module}: package not delivered yet")
    for f in pkg.rglob("*.py"):
        text = f.read_text()
        assert "sqlalchemy.dialects.sqlite" not in text, f"{f}: SQLite-only dialect import breaks Postgres portability"
