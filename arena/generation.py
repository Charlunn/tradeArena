"""Training generator dispatch with water, thermal commitment and ramp limits."""

import json
from math import pi, sin
from pathlib import Path


def fleet_config() -> dict:
    path = Path(__file__).resolve().parent.parent / "config" / "generation_fleet.json"
    return json.loads(path.read_text(encoding="utf-8"))


def dispatch_day(demand_mw: list[float], solar_factor: float,
                 wind_factor: float, hydro_factor: float,
                 points_per_hour: int = 4,
                 config: dict | None = None,
                 initial_state: dict | None = None) -> list[dict]:
    """Dispatch each point in order; output is reproducible for a fixed day."""
    config = config or fleet_config()
    thermal = config["thermal"]
    hydro = config["hydro"]
    state = initial_state or {}
    # Daily inflow is an explicit training assumption, not a midnight reset.
    inflow = hydro["daily_water_mwh"] * hydro_factor
    water_left = state.get("hydro_water_left_mwh", 0.0) + inflow
    thermal_mw = min(state.get("thermal_mw", 0.0), thermal["max_mw"])
    hydro_mw = min(state.get("hydro_mw", 0.0), hydro["max_mw"])
    thermal_on = bool(state.get("thermal_on", False)) and thermal["max_mw"] > 0
    shutting_down = bool(state.get("thermal_shutting_down", False)) and thermal_on
    run_points = state.get("thermal_run_points", 0)
    down_points = state.get("thermal_down_points", thermal["min_down_points"])
    starts = state.get("thermal_starts_so_far", 0)
    rows = []
    for point, demand in enumerate(demand_mw):
        hour = point / points_per_hour
        daylight = max(0.0, sin(pi * (hour - 6) / 12))
        solar_mw = config["solar"]["max_mw"] * solar_factor * daylight
        wind_mw = config["wind"]["max_mw"] * wind_factor
        peak = max(0.0, sin(pi * (hour - 16) / 8))
        hydro_target = min(hydro["max_mw"], hydro["max_mw"] * (0.55 / 3.5 + peak * 0.6),
                           max(demand - solar_mw - wind_mw, 0))
        hydro_mw = max(0.0, min(max(hydro_mw - hydro["ramp_mw_per_point"],
                                  min(hydro_mw + hydro["ramp_mw_per_point"], hydro_target)),
                                water_left * points_per_hour))
        water_left -= hydro_mw / points_per_hour
        residual = max(demand - solar_mw - wind_mw - hydro_mw, 0)
        if (not thermal_on and thermal["max_mw"] > 0 and
                residual > thermal["min_mw"] and down_points >= thermal["min_down_points"]):
            thermal_on = True
            run_points = 0
            starts += 1
        if thermal_on and residual < thermal["min_mw"] * 0.5 and run_points >= thermal["min_up_points"]:
            shutting_down = True
        target = (max(thermal["min_mw"], min(thermal["max_mw"], residual))
                  if thermal_on and not shutting_down else 0.0)
        ramp = thermal["ramp_mw_per_point"]
        thermal_mw = max(0.0, min(thermal_mw + ramp, max(thermal_mw - ramp, target)))
        if shutting_down and thermal_mw <= 1e-9:
            thermal_on = False
            shutting_down = False
            down_points = 0
            run_points = 0
        if thermal_on:
            run_points += 1
            down_points = 0
        else:
            down_points += 1
        rows.append({"solar_mw": solar_mw, "wind_mw": wind_mw,
                     "hydro_mw": hydro_mw, "thermal_mw": thermal_mw,
                     "thermal_on": thermal_on, "thermal_shutting_down": shutting_down,
                     "thermal_starts_so_far": starts,
                     "thermal_run_points": run_points, "thermal_down_points": down_points,
                     "hydro_water_left_mwh": max(water_left, 0)})
    return rows
