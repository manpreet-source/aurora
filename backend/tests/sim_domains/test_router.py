from __future__ import annotations

from aurora.contracts.protocols import PLUGIN_SIM_DOMAIN
from aurora.registry import list_plugins


def test_list_and_get_domains(authed_client):
    r = authed_client.get("/api/v1/simulation/domains")
    assert r.status_code == 200
    names = {d["name"] for d in r.json()}
    assert {"physics.projectile", "physics.pendulum", "logistics.queue", "environment.population",
            "economics.compound_growth", "energy.solar_battery", "math.integration"} <= names
    assert names == set(list_plugins(PLUGIN_SIM_DOMAIN))
    one = authed_client.get("/api/v1/simulation/domains/physics.pendulum").json()
    assert one["assumptions"] and one["analytic_checks"] and one["availability"] == "simulation"
    ext = {d["name"]: d["availability"] for d in r.json()}
    assert ext["physics.mujoco"] == "unavailable" and ext["physics.isaac"] == "unavailable"


def test_unknown_domain_404(authed_client):
    assert authed_client.get("/api/v1/simulation/domains/nope").status_code == 404


def test_requires_auth_and_permission(client, as_user, make_ctx):
    as_user(None)
    assert client.get("/api/v1/simulation/domains").status_code in (401, 403)
    as_user(make_ctx(permissions={"agents:read"}))
    assert client.get("/api/v1/simulation/domains").status_code == 403
    as_user(make_ctx(permissions={"sim:read"}))
    assert client.get("/api/v1/simulation/domains").status_code == 200


def test_engine_runs_domains_end_to_end(authed_client):
    from aurora.sim_core import engine
    res = engine.simulate("environment.population", {"n0": 10}, seed=1)
    assert res.summary["mode"] == "simulation" and res.series["population"]
