"""Energy: daily solar + battery + constant load dispatch with exact energy accounting."""

from __future__ import annotations

import math
from typing import Any

from ..contracts.sim_core import SimDomainResult
from .base import Domain, P


class SolarBattery(Domain):
    name = "energy.solar_battery"
    label = "Solar + battery dispatch"
    category = "energy"
    parameters = [
        P("pv_peak_kw", "float", 5.0, "Peak PV output at solar noon", min=0, max=1e6, unit="kW"),
        P("sunrise_h", "float", 6.0, "Sunrise hour", min=0, max=12, unit="h"),
        P("sunset_h", "float", 18.0, "Sunset hour", min=12, max=24, unit="h"),
        P("cloud_factor", "float", 1.0, "Constant multiplier on PV output (1 = clear sky)", min=0, max=1),
        P("load_kw", "float", 1.0, "Constant household/site load", min=0, max=1e6, unit="kW"),
        P("battery_kwh", "float", 10.0, "Usable battery capacity", min=0, max=1e7, unit="kWh"),
        P("battery_power_kw", "float", 3.0, "Max charge/discharge power", min=0, max=1e6, unit="kW"),
        P("round_trip_efficiency", "float", 0.9, "Round-trip efficiency (split equally between charge/discharge)",
          min=0.1, max=1.0),
        P("initial_soc", "float", 0.5, "Initial state of charge (fraction of capacity)", min=0, max=1),
        P("step_minutes", "int", 15, "Time step", min=1, max=60),
        P("days", "int", 1, "Identical days simulated", min=1, max=30),
    ]
    assumptions = (
        "Deterministic model: PV follows a half-sine between sunrise and sunset scaled by a constant cloud factor (no "
        "weather, temperature or degradation); constant load; greedy dispatch (surplus charges the battery, deficit "
        "discharges it, remainder is imported from / curtailed to the grid); constant efficiencies, no battery ageing or "
        "tariffs. Power is sampled at step midpoints. Seed is unused. Not a sizing recommendation."
    )
    analytic_checks = [
        "PV energy/day = peak * cloud * (2/pi) * daylight_hours (discretisation error < 0.1% at 5-min steps)",
        "energy balance: solar + discharge + grid_import = load + charge + curtailed (to 1e-9)",
        "battery balance: delta stored = charge*eta_c - discharge/eta_d; SOC always within [0, capacity]",
    ]

    def _check(self, p: dict[str, Any]) -> None:
        if not p["sunrise_h"] < p["sunset_h"]:
            raise ValueError("sunrise_h must be < sunset_h")

    def _run(self, p: dict[str, Any], seed: int) -> SimDomainResult:
        dt = p["step_minutes"] / 60.0
        steps = round(24 * p["days"] / dt)
        eta = math.sqrt(p["round_trip_efficiency"])
        cap, pmax, soc = p["battery_kwh"], p["battery_power_kw"], p["initial_soc"] * p["battery_kwh"]
        soc0 = soc
        sr, ss = p["sunrise_h"], p["sunset_h"]
        tot = dict.fromkeys(("solar", "load", "charge", "discharge", "grid", "curtail"), 0.0)
        ts, solar_s, soc_s, grid_s = [], [], [], []
        for k in range(steps):
            h = ((k + 0.5) * dt) % 24
            pv = p["pv_peak_kw"] * p["cloud_factor"] * math.sin(math.pi * (h - sr) / (ss - sr)) if sr <= h <= ss else 0.0
            surplus = pv - p["load_kw"]
            ch = dis = grid = cur = 0.0
            if surplus >= 0:
                ch = min(surplus, pmax, (cap - soc) / (eta * dt))
                soc += ch * eta * dt
                cur = surplus - ch
            else:
                need = -surplus
                dis = min(need, pmax, soc * eta / dt)
                soc -= dis * dt / eta
                grid = need - dis
            soc = min(max(soc, 0.0), cap)
            for key, val in (("solar", pv), ("load", p["load_kw"]), ("charge", ch), ("discharge", dis), ("grid", grid), ("curtail", cur)):
                tot[key] += val * dt
            ts.append((k + 0.5) * dt)
            solar_s.append(pv)
            soc_s.append(soc)
            grid_s.append(grid)
        analytic_pv = p["pv_peak_kw"] * p["cloud_factor"] * (2 / math.pi) * (ss - sr) * p["days"]
        balance = tot["solar"] + tot["discharge"] + tot["grid"] - (tot["load"] + tot["charge"] + tot["curtail"])
        stored_delta = soc - soc0
        stored_expected = tot["charge"] * eta - tot["discharge"] / eta
        return SimDomainResult(
            summary={"solar_kwh": tot["solar"], "analytic_solar_kwh": analytic_pv, "load_kwh": tot["load"],
                     "grid_import_kwh": tot["grid"], "curtailed_kwh": tot["curtail"], "battery_charge_kwh": tot["charge"],
                     "battery_discharge_kwh": tot["discharge"], "final_soc_kwh": soc,
                     "self_sufficiency": 1 - tot["grid"] / tot["load"] if tot["load"] > 0 else None,
                     "energy_balance_residual_kwh": balance, "battery_balance_residual_kwh": stored_delta - stored_expected,
                     "steps": steps},
            series={"t_hours": ts, "pv_kw": solar_s, "soc_kwh": soc_s, "grid_import_kw": grid_s})
