"""Contract hygiene for the Phase 2-9 additions (no app needed)."""

from __future__ import annotations

import re
import sys
import types
from pathlib import Path

import aurora.contracts.protocols as protocols
import pytest
from aurora import registry
from aurora.contracts import nav
from aurora.contracts.agent_registry import AGENT_SCOPES, AgentCreate
from aurora.contracts.agent_roster import ROSTER, ROSTER_KEYS
from aurora.contracts.evo_pipeline import DEPLOYABLE_KINDS, STAGE_TRANSITIONS, CandidateKind, Stage
from aurora.contracts.evo_release import FORBIDDEN_TARGET_PREFIXES
from aurora.contracts.permissions import APPROVER_ONLY, EXT_PERMISSIONS, SEPARATED_PAIRS
from aurora.contracts.quantum import Circuit
from aurora.contracts.rbac import DEFAULT_ROLE_PERMISSIONS, PERMISSIONS
from aurora.contracts.routes import ROUTES
from aurora.contracts.taskkinds import TaskKindSpec, discover_task_kinds
from aurora.modules import CAPABILITY_MODULES, MODULES, PLANNED
from pydantic import ValidationError

REPO = Path(__file__).resolve().parents[2]


def test_every_module_has_routes_and_every_route_module_exists():
    by_module = {m.name for m in MODULES}
    routed = {r.module for r in ROUTES}
    assert routed <= by_module
    # a module without any route would be reported `skipped` forever (discovery needs a router)
    assert by_module - routed == set(), f"modules with no routes: {sorted(by_module - routed)}"


def test_route_keys_unique_and_perms_catalogued():
    keys = [(r.method, r.path) for r in ROUTES]
    assert len(keys) == len(set(keys))
    missing = sorted({r.perm for r in ROUTES if r.perm and r.perm not in PERMISSIONS})
    assert not missing
    assert set(EXT_PERMISSIONS) <= set(PERMISSIONS)


def test_every_mutating_route_requires_auth_and_a_specific_permission_or_is_documented_public():
    public_ok = {"/auth/register", "/auth/login", "/auth/refresh", "/auth/logout", "/auth/password/forgot",
                 "/auth/password/reset"}
    for r in ROUTES:
        if r.method in {"POST", "PUT", "PATCH", "DELETE"} and r.perm is None:
            assert r.public or r.path in public_ok or r.path.split("/")[1] in {"auth", "notifications"}, r
        if r.public:
            assert r.path in public_ok or r.path.startswith("/health"), f"unexpected public route {r}"


def test_static_paths_do_not_collide_with_param_routes_in_a_confusing_way():
    """Static segment after a param-capturing prefix is allowed, but flag same-method same-shape ambiguities."""
    seen: dict[tuple[str, str], str] = {}
    for r in ROUTES:
        shape = re.sub(r"\{[^}/]+\}", "{}", r.path)
        k = (r.method, shape)
        assert k not in seen, f"ambiguous shape {k} ({seen.get(k)} vs {r.path})"
        seen[k] = r.path


def test_separation_of_duties_in_default_roles():
    for role, perms in DEFAULT_ROLE_PERMISSIONS.items():
        if "*" in perms or role == "admin":  # wildcard / catalogue-wide roles; services enforce requester != approver
            continue
        for a, b in SEPARATED_PAIRS:
            assert not (a in perms and b in perms), f"{role} holds both {a} and {b}"
        assert not (perms & APPROVER_ONLY), f"{role} must not hold approver-only permissions"
    assert set(PERMISSIONS) >= APPROVER_ONLY


def test_roster_is_the_twelve_agents_with_known_scopes():
    assert len(ROSTER) == 12 and len(set(ROSTER_KEYS)) == 12
    assert set(ROSTER_KEYS) == {"researcher", "scientific", "programmer", "data_analyst", "reasoning", "planning",
                                "memory", "evaluation", "security", "innovation", "simulation", "supervisor"}
    for a in ROSTER:
        assert set(a.scopes) <= set(AGENT_SCOPES), a.key
        AgentCreate(key=a.key, name=a.name, role=a.role, scopes=a.scopes, tool_allowlist=a.tools)
    sup = next(a for a in ROSTER if a.key == "supervisor")
    assert "delegate" in sup.scopes
    assert all("delegate" not in a.scopes for a in ROSTER if a.key != "supervisor"), "delegate is non-inheritable"


def test_agent_scope_validation_rejects_unknown_and_bad_keys():
    with pytest.raises(ValidationError):
        AgentCreate(key="x", name="n")  # key too short
    with pytest.raises(ValidationError):
        AgentCreate(key="good_key", name="n", scopes=["root.everything"])


def test_evolution_state_machine_closed_and_code_never_deployable():
    assert set(STAGE_TRANSITIONS) == set(Stage)
    assert CandidateKind.code not in DEPLOYABLE_KINDS
    assert all(not STAGE_TRANSITIONS[s] for s in (Stage.rejected, Stage.rolled_back, Stage.completed))
    # the only way to `deployment` is through `approval`
    assert [s for s, nxt in STAGE_TRANSITIONS.items() if Stage.deployment in nxt] == [Stage.approval]
    assert {"security.", "rbac.", "approval", "stop", "audit."} <= set(FORBIDDEN_TARGET_PREFIXES)


def test_quantum_circuit_validation():
    ok = Circuit(num_qubits=2, num_clbits=0, ops=[{"gate": "h", "targets": [0]}, {"gate": "cnot", "targets": [0, 1]}])
    assert ok.ops[0].gate == "H"
    for bad in ({"gate": "H", "targets": [5]}, {"gate": "RX", "targets": [0]}, {"gate": "CNOT", "targets": [0, 0]},
                {"gate": "FOO", "targets": [0]}, {"gate": "MEASURE", "targets": [0]}):
        with pytest.raises(ValidationError):
            Circuit(num_qubits=2, ops=[bad])
    with pytest.raises(ValidationError):
        Circuit(num_qubits=17, ops=[])


def test_protocol_registry_names_and_registry_seams():
    assert len(set(protocols.SERVICE_NAMES)) == len(protocols.SERVICE_NAMES) == 8
    assert len(set(protocols.PLUGIN_KINDS)) == len(protocols.PLUGIN_KINDS)
    for name in ("AgentRuntime", "ToolGateway", "EmbeddingProvider", "Reranker", "ResearchSource", "Sandbox",
                 "SimulationEngine", "QuantumBackend", "RoboticsAdapter", "ObjectStore", "NotificationSink",
                 "TrainerPlugin", "BenchmarkSuite", "ConfigReleaseTarget"):
        assert hasattr(protocols, name), name
    registry.clear_all_registries()
    assert registry.get_service(protocols.SERVICE_SANDBOX) is None  # absent module => None, callers must degrade
    registry.register_service("x", 1)
    registry.register_plugin(protocols.PLUGIN_TRAINER, "t", 2)
    assert registry.get_service("x") == 1 and registry.list_plugins(protocols.PLUGIN_TRAINER) == {"t": 2}
    got: list[tuple[str, dict]] = []

    def h(e, p):
        got.append((e, p))

    def boom(e, p):
        raise RuntimeError("subscriber bug")

    registry.subscribe("task.*", h)
    registry.subscribe("task.*", h)  # idempotent
    registry.subscribe("task.failed", boom)
    registry.emit("task.failed", {"tenant_id": "t"})  # must not raise
    registry.emit("approval.requested", {"tenant_id": "t"})
    assert got == [("task.failed", {"tenant_id": "t"})]
    registry.clear_all_registries()


def test_task_kind_discovery_loader(monkeypatch):
    def handler(ctx, task, inp, emit):
        return {"ok": True}

    mod = types.ModuleType("aurora.embeddings.task_kinds")
    mod.KINDS = [TaskKindSpec(kind="embeddings.reembed", handler=handler, description="d"),
                 TaskKindSpec(kind="embeddings.reembed", handler=handler, description="dup"), "not-a-spec"]
    monkeypatch.setitem(sys.modules, "aurora.embeddings.task_kinds", mod)
    found = discover_task_kinds(("embeddings", "no_such_module"))  # a module without task_kinds.py is skipped
    assert [k.kind for k in found] == ["embeddings.reembed"]


def test_nav_covers_the_eighteen_pages_and_modules_exist():
    assert len(nav.NAV_PAGES) == 18 and len(set(nav.NAV_SLUGS)) == 18
    names = {m.name for m in MODULES}
    for p in nav.NAV_PAGES:
        assert p.status == "implemented"
        assert set(p.modules) <= names, p
    assert {"simulated", "unverified", "unavailable", "not_configured", "aurora_generated", "unexecuted"} <= set(nav.BADGES)
    web_app = REPO / "apps" / "web" / "app" / "(app)"
    if web_app.is_dir():  # the shell owner keeps the folder names equal to the slugs
        present = {d.name for d in web_app.iterdir() if d.is_dir()}
        assert present >= {s for s in nav.NAV_SLUGS if s in {"overview", "chat", "settings"}}


def test_capability_rows_reference_real_modules():
    names = {m.name for m in MODULES}
    for cap, mods in CAPABILITY_MODULES.items():
        assert cap in {p[0] for p in PLANNED}
        assert set(mods) <= names


def test_generated_typescript_is_current():
    import importlib.util

    script = REPO / "scripts" / "gen_contract_ts.py"
    spec = importlib.util.spec_from_file_location("gen_contract_ts", script)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    old = sys.argv
    sys.argv = [str(script), "--check"]
    try:
        assert mod.main() == 0, "docs/contract.generated.d.ts is stale: run `make contract`"
    finally:
        sys.argv = old
