"""Analytic-check tests for every sim_domain plugin (pure computation, no DB)."""

from __future__ import annotations

import math

import pytest
from aurora.contracts.common import Availability
from aurora.sim_domains.logistics import erlang_c
from aurora.sim_domains.registry_defs import all_domains

D = {d.name: d for d in all_domains()}


def run(name: str, params: dict | None = None, seed: int = 0):
    return D[name].run(D[name].validate_params(params or {}), seed)


# ---- physics -----------------------------------------------------------------------------------------------
def test_projectile_vacuum_matches_closed_form():
    s = run("physics.projectile", {"speed": 30, "angle_deg": 40}).summary
    th = math.radians(40)
    assert s["range"] == pytest.approx(900 * math.sin(2 * th) / 9.81, rel=1e-7)
    assert s["time_of_flight"] == pytest.approx(2 * 30 * math.sin(th) / 9.81, rel=1e-7)
    assert s["max_height"] == pytest.approx((30 * math.sin(th)) ** 2 / (2 * 9.81), rel=1e-5)


def test_projectile_with_initial_height():
    s = run("physics.projectile", {"speed": 10, "angle_deg": 30, "height0": 5}).summary
    vy = 10 * math.sin(math.radians(30))
    assert s["time_of_flight"] == pytest.approx((vy + math.sqrt(vy * vy + 2 * 9.81 * 5)) / 9.81, rel=1e-7)
    assert s["time_of_flight"] == pytest.approx(s["analytic_vacuum"]["time_of_flight"], rel=1e-7)


def test_projectile_drag_shortens_range():
    vac = run("physics.projectile", {"speed": 40, "angle_deg": 45}).summary["range"]
    drag = run("physics.projectile", {"speed": 40, "angle_deg": 45, "drag_coeff": 0.01}).summary
    assert drag["range"] < vac and drag["range_vs_vacuum_ratio"] < 1


def test_projectile_on_ground_without_lift_is_degenerate():
    r = run("physics.projectile", {"speed": 10, "angle_deg": 0})
    assert r.summary["range"] == 0.0 and r.summary["time_of_flight"] == 0.0


def test_pendulum_period_matches_elliptic_integral():
    r = run("physics.pendulum", {"theta0_deg": 60, "t_end": 20, "n_points": 100})
    s = r.summary
    assert s["period_measured"] == pytest.approx(s["period_exact_undamped"], rel=1e-6)
    assert s["period_exact_undamped"] > s["period_small_angle"]  # nonlinear period is longer
    assert s["max_relative_energy_drift"] < 1e-6


def test_pendulum_small_angle_limit():
    s = run("physics.pendulum", {"theta0_deg": 1, "t_end": 20}).summary
    assert s["period_measured"] == pytest.approx(2 * math.pi * math.sqrt(1 / 9.81), rel=1e-4)


def test_pendulum_damping_decays_energy():
    r = run("physics.pendulum", {"theta0_deg": 30, "damping": 0.5, "t_end": 20})
    assert r.series["energy"][-1] < 0.05 * r.series["energy"][0]
    assert r.summary["energy_drift_meaningful"] is False


# ---- mathematics -------------------------------------------------------------------------------------------
def test_integration_sin_is_two():
    s = run("math.integration", {"function": "sin", "a": 0, "b": math.pi, "n": 64}).summary
    assert s["exact"] == pytest.approx(2.0) and s["abs_error"] < 1e-6


@pytest.mark.parametrize("method,ratio", [("trapezoid", 4), ("simpson", 16)])
def test_integration_convergence_order(method, ratio):
    rows = run("math.integration", {"function": "exp", "a": 0, "b": 1, "method": method, "n": 64}).tables["convergence"]
    r = [x["error_ratio_vs_previous"] for x in rows if x["n"] in (16, 32)]
    assert all(v == pytest.approx(ratio, rel=0.1) for v in r)


def test_integration_arctan_and_validation():
    s = run("math.integration", {"function": "inverse_1_plus_x2", "a": 0, "b": 1, "n": 200}).summary
    assert s["value"] == pytest.approx(math.pi / 4, abs=1e-9)
    with pytest.raises(ValueError):
        D["math.integration"].validate_params({"n": 3})  # odd n with simpson
    with pytest.raises(ValueError):
        D["math.integration"].validate_params({"function": "__import__('os')"})


def test_monte_carlo_pi_within_error_and_reproducible():
    a = run("math.monte_carlo_pi", {"n_samples": 400_000}, seed=7)
    assert a.summary["errors_in_se"] < 4
    assert run("math.monte_carlo_pi", {"n_samples": 400_000}, seed=7).summary == a.summary
    assert run("math.monte_carlo_pi", {"n_samples": 400_000}, seed=8).summary["estimate"] != a.summary["estimate"]


def test_monte_carlo_se_scales_inverse_sqrt_n():
    s1 = run("math.monte_carlo_pi", {"n_samples": 10_000}, 1).summary["std_error"]
    s2 = run("math.monte_carlo_pi", {"n_samples": 1_000_000}, 1).summary["std_error"]
    assert s1 / s2 == pytest.approx(10, rel=0.05)


# ---- economics ---------------------------------------------------------------------------------------------
def test_compound_growth_closed_forms():
    s = run("economics.compound_growth", {"principal": 1000, "annual_rate": 0.06, "years": 10, "periods_per_year": 12}).summary
    assert s["final_balance"] == pytest.approx(1000 * (1.005**120), rel=1e-12)
    c = run("economics.compound_growth", {"principal": 500, "contribution": 100, "annual_rate": 0.06, "years": 5}).summary
    assert c["abs_diff_vs_closed_form"] < 1e-6
    z = run("economics.compound_growth", {"principal": 500, "contribution": 100, "annual_rate": 0.0, "years": 2}).summary
    assert z["final_balance"] == pytest.approx(500 + 100 * 24)


def test_market_equilibrium_matches_analytic_path():
    r = run("economics.market_equilibrium", {})
    s = r.summary
    assert s["equilibrium_price"] == pytest.approx(90 / 5)
    assert s["equilibrium_quantity"] == pytest.approx(100 - 2 * 18)
    assert s["max_abs_error_vs_analytic_path"] < 1e-8 and s["converged"] and s["positive_equilibrium"]


# ---- logistics ---------------------------------------------------------------------------------------------
def test_erlang_c_known_values():
    assert erlang_c(1, 1, 2)["prob_wait"] == pytest.approx(1 / 3)
    m = erlang_c(0.5, 1, 1)
    assert m["mean_wait"] == pytest.approx(0.5 / 0.5) and m["mean_system_time"] == pytest.approx(2.0)
    assert erlang_c(1, 1, 1) is None


def test_queue_mm1_matches_theory():
    s = run("logistics.queue", {"arrival_rate": 0.5, "service_rate": 1.0, "n_customers": 300_000}, seed=3).summary
    assert s["mean_wait"] == pytest.approx(s["analytic"]["mean_wait"], rel=0.08)
    assert s["prob_wait"] == pytest.approx(0.5, abs=0.01)
    assert s["observed_utilization"] == pytest.approx(0.5, abs=0.01)


def test_queue_mmc_and_reproducibility_and_overload():
    p = {"arrival_rate": 1.0, "service_rate": 1.0, "servers": 2, "n_customers": 300_000}
    a = run("logistics.queue", p, seed=5)
    assert a.summary["prob_wait"] == pytest.approx(1 / 3, abs=0.01)
    assert run("logistics.queue", p, seed=5).summary == a.summary
    o = run("logistics.queue", {"arrival_rate": 2.0, "service_rate": 1.0, "n_customers": 5000}).summary
    assert o["steady_state_exists"] is False and o["analytic"] is None and "note" in o


# ---- energy ------------------------------------------------------------------------------------------------
def test_solar_battery_energy_conservation_and_analytic_pv():
    s = run("energy.solar_battery", {"step_minutes": 5, "days": 2}).summary
    assert abs(s["energy_balance_residual_kwh"]) < 1e-9
    assert abs(s["battery_balance_residual_kwh"]) < 1e-9
    assert s["solar_kwh"] == pytest.approx(s["analytic_solar_kwh"], rel=1e-3)
    assert 0 <= s["final_soc_kwh"] <= 10


def test_solar_battery_soc_bounds_and_no_battery():
    r = run("energy.solar_battery", {"battery_kwh": 0, "battery_power_kw": 0, "load_kw": 2})
    assert max(r.series["soc_kwh"]) == 0
    assert r.summary["battery_charge_kwh"] == 0 and abs(r.summary["energy_balance_residual_kwh"]) < 1e-9
    with pytest.raises(ValueError):
        D["energy.solar_battery"].validate_params({"sunrise_h": 12, "sunset_h": 12})


# ---- environment -------------------------------------------------------------------------------------------
def test_population_matches_logistic_closed_form():
    s = run("environment.population", {"r": 0.4, "carrying_capacity": 500, "n0": 5, "t_end": 40}).summary
    assert s["max_relative_error_vs_analytic"] < 1e-7
    assert s["final_population"] == pytest.approx(500, rel=1e-3)


def test_population_harvest_equilibrium_and_extinction():
    s = run("environment.population", {"r": 0.5, "harvest_rate": 0.2, "carrying_capacity": 1000, "t_end": 80}).summary
    assert s["equilibrium"] == pytest.approx(600) and s["final_population"] == pytest.approx(600, rel=1e-3)
    e = run("environment.population", {"r": 0.2, "harvest_rate": 0.3, "t_end": 200}).summary
    assert e["extinction_expected"] and e["final_population"] < 1e-3


# ---- external + validation ----------------------------------------------------------------------------------
def test_external_engines_unavailable():
    for n in ("physics.mujoco", "physics.isaac"):
        d = D[n].describe()
        assert d.availability == Availability.unavailable and "unavailable" in d.detail
        with pytest.raises(RuntimeError):
            D[n].run({}, 0)


def test_every_domain_documents_assumptions_and_checks():
    for d in D.values():
        o = d.describe()
        assert len(o.assumptions) > 30
        if o.availability != Availability.unavailable:
            assert o.analytic_checks and o.parameters
            r = d.run({}, 0)  # defaults run
            assert r.summary["mode"] == "simulation"


def test_validation_rejects_bad_input():
    pr = D["physics.projectile"]
    for bad in ({"speed": -1}, {"angle_deg": 91}, {"speed": "fast"}, {"speed": True}, {"nope": 1},
                {"n_points": 10.5}, {"speed": float("nan")}):
        with pytest.raises(ValueError):
            pr.validate_params(bad)
