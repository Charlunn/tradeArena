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
                 config: dict | None = None) -> list[dict]:
    """Dispatch each point in order; output is reproducible for a fixed day."""
    config = config or fleet_config()
    thermal = config["thermal"]
    hydro = config["hydro"]
    water_left = hydro["daily_water_mwh"] * hydro_factor
    thermal_mw = 0.0
    hydro_mw = 0.0
    thermal_on = False
    run_points = 0
    down_points = thermal["min_down_points"]
    starts = 0
    rows = []
    for point, demand in enumerate(demand_mw):
        hour = point / points_per_hour
        daylight = max(0.0, sin(pi * (hour - 6) / 12))
        solar_mw = config["solar"]["max_mw"] * solar_factor * daylight
        wind_mw = config["wind"]["max_mw"] * wind_factor
        peak = max(0.0, sin(pi * (hour - 16) / 8))
        hydro_target = min(hydro["max_mw"], 0.55 + peak * 2.1,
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
            thermal_on = False
            down_points = 0
        target = max(thermal["min_mw"], min(thermal["max_mw"], residual)) if thermal_on else 0.0
        ramp = thermal["ramp_mw_per_point"]
        thermal_mw = max(0.0, min(thermal_mw + ramp, max(thermal_mw - ramp, target)))
        if thermal_on:
            run_points += 1
        else:
            down_points += 1
        rows.append({"solar_mw": round(solar_mw, 3), "wind_mw": round(wind_mw, 3),
                     "hydro_mw": round(hydro_mw, 3), "thermal_mw": round(thermal_mw, 3),
                     "thermal_on": thermal_on, "thermal_starts_so_far": starts,
                     "hydro_water_left_mwh": round(max(water_left, 0), 3)})
    return rows
