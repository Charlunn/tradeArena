"""Deterministic factory schedules, realized load, and delayed metering.

Processes and capacities are training abstractions. A plan moves complete
flexible work blocks; an in-flight continuous process cannot be stopped here.
"""

from dataclasses import dataclass
from datetime import date
from hashlib import sha256
import json
from math import pi, sin, isfinite
from pathlib import Path
from random import Random
from .solar_geometry import solar_shape


def profiles() -> dict[str, dict]:
    path = Path(__file__).resolve().parent.parent / "config" / "production_profiles.json"
    return json.loads(path.read_text(encoding="utf-8"))["profiles"]


def _rng(*parts: object) -> Random:
    digest = sha256(":".join(map(str, parts)).encode()).digest()
    return Random(int.from_bytes(digest[:8], "big"))


@dataclass(frozen=True)
class Curtailment:
    day: date
    start_point: int
    end_point: int
    fraction: float


class ProductionModel:
    def __init__(self, profile_id: str, telemetry_mode: str, seed: int,
                 load_factor: float = 1.0, points_per_hour: int = 4,
                 profile_snapshot: dict | None = None):
        catalog = profiles()
        if profile_id not in catalog:
            raise ValueError("unknown production profile")
        if telemetry_mode not in {"iot", "delayed"}:
            raise ValueError("unknown telemetry mode")
        if not 0 <= load_factor <= 3 or points_per_hour < 1:
            raise ValueError("invalid production scale")
        self.profile_id = profile_id
        self.profile = dict(profile_snapshot or catalog[profile_id])
        self.profile.setdefault("onsite_pv_mw", 0.0)
        self.profile.setdefault("waste_heat_mw", 0.0)
        self.profile.setdefault("output_value_yuan_per_mwh", 250.0)
        self.telemetry_mode = telemetry_mode
        self.seed = seed
        self.load_factor = load_factor
        self.points_per_hour = points_per_hour
        self.plans: dict[date, str] = {}
        self.recovery_targets: dict[date, float] = {}
        self.curtailments: list[Curtailment] = []

    def set_plan(self, day: date, mode: str, recovery_mwh: float = 0.0) -> None:
        if mode not in {"normal", "avoid_peak", "catch_up"}:
            raise ValueError("unknown production plan")
        if mode == "catch_up" and not 0 < recovery_mwh <= self.recovery_capacity_mwh():
            raise ValueError("recovery exceeds available production capacity")
        self.plans[day] = mode
        self.recovery_targets[day] = recovery_mwh if mode == "catch_up" else 0.0

    def recovery_capacity_mwh(self) -> float:
        p = self.profile
        return p["rated_mw"] * self.load_factor * (1 - p["fixed_share"]) * min(4, 24 - p["flex_hours"])

    def curtail(self, day: date, start_point: int, duration_points: int,
                fraction: float) -> Curtailment:
        limit = self.profile["max_realtime_curtail_fraction"]
        if self.telemetry_mode != "iot":
            raise ValueError("real-time factory control requires IoT mode")
        if not 0 < fraction <= limit or not 0 <= start_point < 24 * self.points_per_hour:
            raise ValueError("curtailment exceeds process capability")
        if type(duration_points) is not int or not 1 <= duration_points <= 24 * self.points_per_hour - start_point:
            raise ValueError("invalid curtailment duration")
        _, flexible = self.hourly_parts(day)
        if not any(flexible[point // self.points_per_hour] > 0
                   for point in range(start_point, start_point + duration_points)):
            raise ValueError("no adjustable machine is running in that interval")
        if any(event.day == day and event.start_point < start_point + duration_points
               and start_point < event.end_point for event in self.curtailments):
            raise ValueError("curtailment already covers that interval")
        event = Curtailment(day, start_point, start_point + duration_points, fraction)
        self.curtailments.append(event)
        return event

    def _start_hour(self, day: date, mode: str | None = None) -> int:
        hours = self.profile["flex_hours"]
        if hours == 24:
            return 0
        if not hours or (mode or self.plans.get(day, "normal")) in {"normal", "catch_up"}:
            return self.profile["normal_start_hour"]
        # Known training price signal: solar depresses midday; evening rises.
        signal = [0.21 - (0.09 if 10 <= h < 17 else 0.0)
                  + (0.07 if 18 <= h < 22 else 0.0) for h in range(24)]
        return min(range(25 - hours), key=lambda start:
                   (sum(signal[start:start + hours]), abs(start - 8), start))

    def hourly_parts(self, day: date, mode: str | None = None) -> tuple[list[float], list[float]]:
        p = self.profile
        rated = p["rated_mw"] * self.load_factor
        fixed = [rated * p["fixed_share"]] * 24
        flex = [0.0] * 24
        hours = p["flex_hours"]
        if hours:
            start = self._start_hour(day, mode)
            for hour in range(start, start + hours):
                flex[hour] = rated * (1 - p["fixed_share"])
        if (mode or self.plans.get(day, "normal")) == "catch_up":
            remaining = self.recovery_targets.get(day, 0.0)
            spare = [hour for hour in range(24) if flex[hour] == 0]
            spare.sort(key=lambda hour: (abs(hour - 12), hour))
            for hour in spare:
                if remaining <= 0:
                    break
                extra = min(remaining, rated * (1 - p["fixed_share"]))
                flex[hour] = extra
                remaining -= extra
        return fixed, flex

    def gross_forecast_hourly(self, day: date, hour: int) -> float:
        fixed, flex = self.hourly_parts(day)
        return round(fixed[hour] + flex[hour], 4)

    def onsite_supply(self, gross_mwh, fixed_mw, solar_factor, duration_hours):
        """Own self-consumed energy from an explicitly supplied weather point.

        Caller owns the information boundary: issued factors for a forecast,
        current realized factors for delivery. No export or extra task output
        is created; unavailable self-consumption is explicitly curtailed.
        """
        if (any(not isfinite(v) for v in (gross_mwh, fixed_mw, solar_factor, duration_hours))
                or min(gross_mwh, fixed_mw, solar_factor) < 0 or duration_hours <= 0):
            raise ValueError('invalid onsite energy inputs')
        pv_raw = self.profile['onsite_pv_mw'] * self.load_factor * min(1., solar_factor) * duration_hours
        heat_raw = min(self.profile['waste_heat_mw'] * self.load_factor, fixed_mw * .8) * duration_hours
        pv = min(gross_mwh, pv_raw)
        heat = min(gross_mwh - pv, heat_raw)
        return {'pv_mwh': pv, 'waste_heat_mwh': heat,
                'curtailed_generation_mwh': pv_raw + heat_raw - pv - heat}

    def _onsite_hourly(self, day: date, hour: float, realized: bool) -> tuple[float, float]:
        daylight = solar_shape(day,hour)
        cloud = _rng(self.seed, day, "rooftop_pv").uniform(0.55, 1.0) if realized else 0.8
        pv = self.profile["onsite_pv_mw"] * self.load_factor * daylight * cloud
        # Waste heat follows the continuously operating kiln, not the movable grinder.
        fixed, _ = self.hourly_parts(day)
        waste_heat = min(self.profile["waste_heat_mw"] * self.load_factor,
                         fixed[min(int(hour), 23)] * 0.8) if fixed[min(int(hour), 23)] > 0 else 0.0
        return pv, waste_heat

    def onsite_forecast_hourly(self, day: date, hour: int,
                               mode: str | None = None) -> tuple[float, float]:
        fixed, flex = self.hourly_parts(day, mode)
        gross = fixed[hour] + flex[hour]
        pv, heat = self._onsite_hourly(day, hour + 0.5, False)
        used_pv = min(gross, pv)
        return round(used_pv, 4), round(min(gross - used_pv, heat), 4)

    def forecast_hourly(self, day: date, hour: int) -> float:
        pv, heat = self.onsite_forecast_hourly(day, hour)
        return round(max(0.0, self.gross_forecast_hourly(day, hour) - pv - heat), 4)

    def baseline_curve(self, day: date) -> tuple[float, ...]:
        """Normal-plan opening forecast, preserving hourly rounding exactly.

        Compute the fixed/flexible schedule once for the complete day; no cached
        profile or mutable production plan survives the opening-book build.
        """
        fixed,flex=self.hourly_parts(day,'normal'); result=[]
        p=self.profile
        for hour in range(24):
            gross=fixed[hour]+flex[hour]
            pv=p['onsite_pv_mw']*self.load_factor*solar_shape(day,hour+.5)*.8
            heat=min(p['waste_heat_mw']*self.load_factor,fixed[hour]*.8) if fixed[hour]>0 else 0.
            used_pv=min(gross,pv)
            pv_rounded=round(used_pv,4)
            heat_rounded=round(min(gross-used_pv,heat),4)
            result.append(round(max(0.,gross-pv_rounded-heat_rounded),4))
        return tuple(result)

    def baseline_hourly(self, day: date, hour: int) -> float:
        fixed, flex = self.hourly_parts(day, "normal")
        pv, heat = self.onsite_forecast_hourly(day, hour, "normal")
        return round(max(0.0, fixed[hour] + flex[hour] - pv - heat), 4)

    def actual_breakdown(self, day: date, apply_curtail: bool = True) -> dict[str, list[float]]:
        fixed, flex = self.hourly_parts(day)
        rng = _rng(self.seed, self.profile_id, day, "production")
        values = {"gross_mwh": [], "pv_mwh": [], "waste_heat_mwh": [],
                  "grid_mwh": [], "curtailed_generation_mwh": []}
        for point in range(24 * self.points_per_hour):
            hour = point // self.points_per_hour
            variation = rng.uniform(-0.025, 0.025)
            flexible = flex[hour]
            for event in self.curtailments if apply_curtail else ():
                if event.day == day and event.start_point <= point < event.end_point:
                    flexible *= 1 - event.fraction
            gross = (fixed[hour] + flexible) * (1 + variation) / self.points_per_hour
            pv_raw, heat_raw = self._onsite_hourly(
                day, (point + 0.5) / self.points_per_hour, True)
            pv_raw /= self.points_per_hour
            heat_raw /= self.points_per_hour
            pv = min(gross, pv_raw)
            heat = min(gross - pv, heat_raw)
            for key, value in (("gross_mwh", gross), ("pv_mwh", pv),
                               ("waste_heat_mwh", heat),
                               ("grid_mwh", gross - pv - heat),
                               ("curtailed_generation_mwh", pv_raw + heat_raw - pv - heat)):
                values[key].append(round(value, 6))
        return values

    def actual_points(self, day: date) -> list[float]:
        return self.actual_breakdown(day)["grid_mwh"]

    def telemetry(self, day: date, current_point: int) -> dict:
        delay = 0 if self.telemetry_mode == "iot" else 4 * self.points_per_hour
        visible = max(0, current_point - delay)
        actual = self.actual_breakdown(day)
        values = actual["grid_mwh"][:visible]
        return {
            "mode": self.telemetry_mode, "delay_minutes": delay * 60 // self.points_per_hour,
            "visible_points": visible,
            "last_observed_mwh": values[-1] if values else None,
            "observed_energy_mwh": round(sum(values), 3),
            "observed_gross_mwh": round(sum(actual["gross_mwh"][:visible]), 3),
            "observed_pv_mwh": round(sum(actual["pv_mwh"][:visible]), 3),
            "observed_waste_heat_mwh": round(sum(actual["waste_heat_mwh"][:visible]), 3),
            "as_of_point": visible - 1 if values else None,
        }

    def summary(self, day: date) -> dict:
        fixed, flex = self.hourly_parts(day)
        gross = [round(a + b, 4) for a, b in zip(fixed, flex)]
        pv_heat = [self.onsite_forecast_hourly(day, hour) for hour in range(24)]
        grid = [round(max(0.0, gross[hour] - sum(pv_heat[hour])), 4)
                for hour in range(24)]
        return {"profile_id": self.profile_id, "profile_name": self.profile["name"],
                "zone": self.profile["zone"], "process": self.profile["process"],
                "mode": self.plans.get(day, "normal"),
                "hourly_forecast_mwh": grid,
                "hourly_gross_mwh": gross,
                "forecast_energy_mwh": round(sum(grid), 3),
                "gross_energy_mwh": round(sum(gross), 3),
                "onsite_pv_mwh": round(sum(pair[0] for pair in pv_heat), 3),
                "waste_heat_mwh": round(sum(pair[1] for pair in pv_heat), 3),
                "onsite_pv_capacity_mw": self.profile["onsite_pv_mw"],
                "waste_heat_capacity_mw": self.profile["waste_heat_mw"],
                "output_value_yuan_per_mwh": self.profile["output_value_yuan_per_mwh"],
                "fixed_energy_mwh": round(sum(fixed), 3),
                "shiftable_energy_mwh": round(sum(flex), 3),
                "recovery_target_mwh": round(self.recovery_targets.get(day, 0.0), 3),
                "max_realtime_curtail_fraction": self.profile["max_realtime_curtail_fraction"]}
