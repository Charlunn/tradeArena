"""Three-zone training network with explicit transfer constraints.

This is a radial transport approximation, not AC power flow or Qinghai's
actual topology. It exposes congestion and a price stress signal.
"""

from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class GridState:
    west_to_central_mw: float
    east_to_central_mw: float
    west_central_capacity_mw: float
    east_central_capacity_mw: float
    imports_mw: float
    congestion: bool
    unmet_balance_mw: float
    unserved_by_zone_mw: dict[str, float]
    surplus_by_zone_mw: dict[str, float]
    served_fraction_by_zone: dict[str, float]
    price_adder_yuan_per_kwh: float

    def to_dict(self) -> dict:
        return asdict(self)


def _clamp(value: float, cap: float) -> float:
    return max(-cap, min(cap, value))


def clear_grid(generation_mw: dict[str, float], demand_mw: dict[str, float],
               west_central_capacity_mw: float, east_central_capacity_mw: float,
               import_capacity_mw: float) -> GridState:
    for value in (*generation_mw.values(), *demand_mw.values(),
                  west_central_capacity_mw, east_central_capacity_mw, import_capacity_mw):
        if value < 0:
            raise ValueError("grid quantities must be nonnegative")
    missing = max(sum(demand_mw.values()) - sum(generation_mw.values()), 0)
    imports = min(missing, import_capacity_mw)
    west_net = generation_mw["west"] - demand_mw["west"]
    east_net = generation_mw["east"] - demand_mw["east"]
    central_net = generation_mw["central"] + imports - demand_mw["central"]
    west_flow = _clamp(west_net, west_central_capacity_mw)
    east_flow = _clamp(east_net, east_central_capacity_mw)
    central_after = central_net + west_flow + east_flow
    unserved = {"west": max(-west_net - west_central_capacity_mw, 0),
                "east": max(-east_net - east_central_capacity_mw, 0),
                "central": max(-central_after, 0)}
    surplus = {"west": max(west_net - west_central_capacity_mw, 0),
               "east": max(east_net - east_central_capacity_mw, 0),
               "central": max(central_after, 0)}
    unmet = sum(unserved.values())
    served = {zone: round(1 - min(shortage / demand_mw[zone], 1), 6)
              if demand_mw[zone] > 0 else 1.0
              for zone, shortage in unserved.items()}
    congested = abs(west_net) > west_central_capacity_mw or abs(east_net) > east_central_capacity_mw
    adder = min(0.25, unmet * 0.022 + (0.025 if congested else 0))
    return GridState(round(west_flow, 3), round(east_flow, 3),
                     west_central_capacity_mw, east_central_capacity_mw,
                     round(imports, 3), congested, round(unmet, 3),
                     {zone: round(value, 3) for zone, value in unserved.items()},
                     {zone: round(value, 3) for zone, value in surplus.items()},
                     served, round(adder, 4))
