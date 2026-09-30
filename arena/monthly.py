"""Provincial monthly what-if model. All dispatch and cost curves are assumptions.

Annual energy anchors come from the published 2026 trading-plan forecast. This
module deliberately keeps scenario assumptions separate from market rules.
"""

from dataclasses import asdict, dataclass
from calendar import monthrange
from datetime import date
from math import isfinite
from pathlib import Path
import json

from .config import load_rules_for_date


# GWh. The plan forecasts hydro 485, coal 166, renewables 675, provincial load
# 1074, imports 128 and exports 380 hundred-million kWh for 2026.
ANNUAL_GWH = {"hydro": 48500, "thermal": 16600, "renewable": 67500,
              "load": 107400, "imports": 12800, "exports": 38000}
HYDRO_SHAPE = (0.65, 0.65, 0.75, 0.90, 1.10, 1.30, 1.45, 1.45, 1.25, 1.05, 0.80, 0.65)
SOLAR_SHAPE = (0.65, 0.75, 0.95, 1.15, 1.25, 1.35, 1.35, 1.25, 1.05, 0.90, 0.70, 0.65)
WIND_SHAPE = (1.20, 1.15, 1.10, 0.95, 0.85, 0.80, 0.75, 0.80, 0.95, 1.10, 1.15, 1.20)
LOAD_SHAPE = (1.05, 0.92, 0.94, 0.96, 0.98, 1.02, 1.13, 1.10, 1.02, 0.98, 0.93, 0.97)
THERMAL_SHAPE = (1.13, 1.04, 0.99, 0.91, 0.87, 0.88, 1.03, 1.04, 0.94, 0.96, 1.03, 1.18)


def _monthly(annual: float, shape: tuple[float, ...], month: int) -> float:
    return annual * shape[month - 1] / sum(shape)


@dataclass(frozen=True)
class MonthlyLevers:
    hydro_inflow: float = 1.0
    wind_resource: float = 1.0
    solar_resource: float = 1.0
    load_factor: float = 1.0
    coal_cost_yuan_per_mwh: float = 190.0
    import_capacity_factor: float = 1.5
    export_capacity_factor: float = 1.15
    user_contract_ratio: float = 0.80
    fusion_contract_ratio: float = 0.20
    user_load_error: float = 0.0
    generator_contract_ratio: float = 0.70
    thermal_capacity_payment_yuan_per_mwh: float = 0.0
    renewable_mechanism_ratio: float = 0.0
    renewable_mechanism_price_yuan_per_mwh: float = 230.0
    meter_delta_gwh: float = 0.0
    user_recovery_band: float = 0.05
    generator_risk_band: float = 0.05

    @classmethod
    def from_dict(cls, values: dict | None) -> "MonthlyLevers":
        if values is None:
            values = {}
        if not isinstance(values, dict) or not set(values) <= set(cls.__dataclass_fields__):
            raise ValueError("unknown monthly scenario control")
        levers = cls(**values)
        for name, value in asdict(levers).items():
            if type(value) not in (int, float) or not isfinite(value):
                raise ValueError(f"{name} must be a finite number")
        for name in ("hydro_inflow", "wind_resource", "solar_resource", "load_factor",
                     "import_capacity_factor", "export_capacity_factor"):
            if not 0 <= getattr(levers, name) <= 3:
                raise ValueError(f"{name} must be between 0 and 3")
        for name in ("user_contract_ratio", "fusion_contract_ratio", "generator_contract_ratio",
                     "renewable_mechanism_ratio", "user_recovery_band",
                     "generator_risk_band"):
            if not 0 <= getattr(levers, name) <= 1:
                raise ValueError(f"{name} must be between 0 and 1")
        if not -1 <= levers.user_load_error <= 1:
            raise ValueError("user_load_error must be between -1 and 1")
        if levers.coal_cost_yuan_per_mwh < 0 or levers.thermal_capacity_payment_yuan_per_mwh < 0:
            raise ValueError("cost and capacity payment must be nonnegative")
        if levers.renewable_mechanism_price_yuan_per_mwh < 0:
            raise ValueError("mechanism price must be nonnegative")
        return levers


def simulate_month(month: str, controls: dict | None = None) -> dict:
    """Return an auditable scenario, not an official market clearing result."""
    first = date.fromisoformat(month + "-01")
    if first.year != 2026 or len(month) != 7:
        raise ValueError("monthly anchors currently cover 2026 only")
    rules = load_rules_for_date(first)
    selected = dict(controls or {})
    startup_events = selected.pop("thermal_startup_events", [])
    if not isinstance(startup_events, list):
        raise ValueError("thermal_startup_events must be a list")
    selected.setdefault("user_recovery_band", rules.recovery_threshold)
    selected.setdefault("generator_risk_band", rules.recovery_threshold)
    p = MonthlyLevers.from_dict(selected)
    startup_reference = (json.loads((Path(__file__).resolve().parent.parent / "config" /
                                    "qinghai-thermal-startup-2026-10-01.json").read_text(encoding="utf-8"))
                         if first >= date(2026, 10, 1) else None)
    startup_total_wan = 0.0
    for event in startup_events:
        if not isinstance(event, dict) or set(event) != {"capacity_mw", "state", "count"}:
            raise ValueError("invalid thermal startup event")
        if startup_reference is None:
            raise ValueError("thermal startup schedule applies from 2026-10-01")
        if event["state"] not in {"cold", "warm", "hot"} or type(event["count"]) is not int or event["count"] < 0:
            raise ValueError("invalid thermal startup state or count")
        rows = [row for row in startup_reference["rows"] if row["capacity_mw"] == event["capacity_mw"]]
        if not rows:
            raise ValueError("unsupported thermal capacity; use an exact schedule category")
        startup_total_wan += rows[0][event["state"]] * event["count"]
    m = first.month
    wind_base = _monthly(ANNUAL_GWH["renewable"] * .45, WIND_SHAPE, m)
    solar_base = _monthly(ANNUAL_GWH["renewable"] * .55, SOLAR_SHAPE, m)
    potential = {
        "hydro": _monthly(ANNUAL_GWH["hydro"], HYDRO_SHAPE, m) * p.hydro_inflow,
        "thermal": _monthly(ANNUAL_GWH["thermal"], THERMAL_SHAPE, m),
        "wind": wind_base * p.wind_resource,
        "solar": solar_base * p.solar_resource,
    }
    load = _monthly(ANNUAL_GWH["load"], LOAD_SHAPE, m) * p.load_factor
    export_commitment = _monthly(ANNUAL_GWH["exports"], LOAD_SHAPE, m)
    import_plan = _monthly(ANNUAL_GWH["imports"], LOAD_SHAPE, m)
    import_capacity = import_plan * p.import_capacity_factor
    export_capacity = export_commitment * p.export_capacity_factor

    supply = sum(potential.values())
    requirement = load + export_commitment
    imports = min(max(requirement - supply, 0), import_capacity)
    shortage = max(requirement - supply - imports, 0)
    exports = export_commitment - min(shortage, export_commitment)
    unserved = max(shortage - export_commitment, 0)
    extra_export = min(max(supply - requirement, 0), max(export_capacity - exports, 0))
    exports += extra_export
    curtailment = max(supply + imports - load - exports, 0)
    dispatched = potential.copy()
    curtailed = {kind: 0.0 for kind in potential}
    for kind in ("solar", "wind", "hydro", "thermal"):
        amount = min(dispatched[kind], curtailment)
        dispatched[kind] -= amount
        curtailed[kind] = amount
        curtailment -= amount

    renewable_share = (dispatched["wind"] + dispatched["solar"]) / max(load + exports, 1)
    import_pressure = imports / max(import_capacity, 1)
    coal_pressure = (p.coal_cost_yuan_per_mwh - 190) * .20
    spot_yuan_per_mwh = min(650, max(80, 255 - renewable_share * 125
                                     + import_pressure * 55 + coal_pressure
                                     + (80 if unserved else 0)))
    generation = []
    capture = {"hydro": 1.03, "thermal": 1.12, "wind": .92, "solar": .65}
    costs = {"hydro": 70, "thermal": p.coal_cost_yuan_per_mwh,
             "wind": 85, "solar": 75}
    for kind in ("hydro", "thermal", "wind", "solar"):
        energy = dispatched[kind]
        market_price = spot_yuan_per_mwh * capture[kind]
        mechanism = 0.0
        if kind in ("wind", "solar"):
            mechanism = energy * p.renewable_mechanism_ratio * (
                p.renewable_mechanism_price_yuan_per_mwh - market_price
            ) / 1000
        capacity = (energy * p.thermal_capacity_payment_yuan_per_mwh / 1000
                    if kind == "thermal" else 0.0)
        revenue = energy * market_price / 1000 + mechanism + capacity
        operating_cost = energy * costs[kind] / 1000
        contracted = potential[kind] * p.generator_contract_ratio
        # A symmetric training exposure, not the official K1/K2 recovery formula.
        short_delivery = max(contracted - energy * (1 + p.generator_risk_band), 0)
        uncontracted_output = max(energy * (1 - p.generator_risk_band) - contracted, 0)
        generation.append({
            "type": kind,
            "potential_gwh": round(potential[kind], 2),
            "delivered_gwh": round(energy, 2),
            "curtailed_gwh": round(curtailed[kind], 2),
            "capture_price_yuan_per_mwh": round(market_price, 2),
            "market_revenue_million_yuan": round(energy * market_price / 1000, 2),
            "mechanism_difference_million_yuan": round(mechanism, 2),
            "capacity_payment_million_yuan": round(capacity, 2),
            "operating_cost_million_yuan": round(operating_cost, 2),
            "illustrative_margin_million_yuan": round(revenue - operating_cost, 2),
            "under_delivery_exposure_gwh": round(short_delivery, 2),
            "uncontracted_output_exposure_gwh": round(uncontracted_output, 2),
        })

    forecast_load = _monthly(ANNUAL_GWH["load"], LOAD_SHAPE, m) * p.load_factor
    actual_user_load = forecast_load * (1 + p.user_load_error)
    monthly_plus_contract = forecast_load * p.user_contract_ratio
    contract = monthly_plus_contract + forecast_load * p.fusion_contract_ratio
    over = max(contract - actual_user_load * (1 + p.user_recovery_band), 0)
    under = max(actual_user_load * (1 - p.user_recovery_band) - contract, 0)
    meter_adjustment = p.meter_delta_gwh * spot_yuan_per_mwh / 1000
    return {
        "month": month, "days": monthrange(2026, m)[1], "controls": asdict(p),
        "rule_version": rules.version,
        "recovery_price_coefficient": rules.recovery_price_coefficient,
        "thermal_startup_reference": startup_reference,
        "thermal_startup_events": startup_events,
        "thermal_startup_reference_cost_million_yuan": round(startup_total_wan / 100, 4),
        "scale": "GWh; money in million yuan; 2026 annual forecast anchors, assumed monthly shapes and prices",
        "generation": generation,
        "balance": {"load_gwh": round(load, 2), "imports_gwh": round(imports, 2),
                    "exports_gwh": round(exports, 2), "unserved_gwh": round(unserved, 2),
                    "spot_price_yuan_per_mwh": round(spot_yuan_per_mwh, 2),
                    "import_capacity_gwh": round(import_capacity, 2)},
        "user": {"forecast_load_gwh": round(forecast_load, 2),
                 "actual_load_gwh": round(actual_user_load, 2),
                 "monthly_plus_contract_gwh": round(monthly_plus_contract, 2),
                 "fusion_contract_gwh": round(forecast_load * p.fusion_contract_ratio, 2),
                 "final_net_contract_gwh": round(contract, 2),
                 "coverage_of_forecast": round(p.user_contract_ratio, 4),
                 "below_80_percent_planning_target": p.user_contract_ratio < .8,
                 "over_contract_exposure_gwh": round(over, 2),
                 "under_contract_exposure_gwh": round(under, 2)},
        "meter_reconciliation": {
            "meter_delta_gwh": p.meter_delta_gwh,
            "reference_price_yuan_per_mwh": round(spot_yuan_per_mwh, 2),
            "illustrative_adjustment_million_yuan": round(meter_adjustment, 2),
        },
        "disclaimer": "Synthetic dispatch, prices, costs, contract quantities and recovery exposure; no official recovery fee calculated.",
    }
