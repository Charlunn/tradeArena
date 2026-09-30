"""Three-zone training network with explicit transfer constraints.

This is a radial transport approximation, not AC power flow or Qinghai's
actual topology. It exposes congestion and a price stress signal.
"""

from dataclasses import asdict, dataclass
from collections import deque
from math import isfinite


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
    zones = ("west", "central", "east")
    if set(generation_mw) != set(zones) or set(demand_mw) != set(zones):
        raise ValueError("grid requires west, central and east")
    for value in (*generation_mw.values(), *demand_mw.values(),
                  west_central_capacity_mw, east_central_capacity_mw, import_capacity_mw):
        if type(value) not in (int, float) or not isfinite(value) or value < 0:
            raise ValueError("grid quantities must be finite and nonnegative")
    # Feasible transport, not AC power flow or economic dispatch. Every supplied
    # MWh must originate at a generator/import and traverse a capacity-limited path.
    residual = {node: {} for node in ("source", *zones, "external", "sink")}

    def edge(left, right, capacity):
        residual[left][right] = capacity
        residual[right].setdefault(left, 0.0)

    for zone in zones:
        edge("source", zone, generation_mw[zone])
        edge(zone, "sink", demand_mw[zone])
    for zone, capacity in (("west", west_central_capacity_mw),
                           ("east", east_central_capacity_mw)):
        edge(zone, "central", capacity)
        edge("central", zone, capacity)

    def augment():
        while True:
            parents = {"source": None}
            queue = deque(["source"])
            while queue and "sink" not in parents:
                node = queue.popleft()
                for other, capacity in residual[node].items():
                    if capacity > 1e-10 and other not in parents:
                        parents[other] = node
                        queue.append(other)
            if "sink" not in parents:
                return
            amount = float("inf")
            node = "sink"
            while parents[node] is not None:
                previous = parents[node]
                amount = min(amount, residual[previous][node])
                node = previous
            node = "sink"
            while parents[node] is not None:
                previous = parents[node]
                residual[previous][node] -= amount
                residual[node][previous] += amount
                node = previous

    augment()  # Use deliverable domestic generation before importing.
    edge("source", "external", import_capacity_mw)
    edge("external", "central", import_capacity_mw)
    augment()
    imports = import_capacity_mw - residual["source"]["external"]
    west_flow = west_central_capacity_mw - residual["west"]["central"]
    east_flow = east_central_capacity_mw - residual["east"]["central"]
    unserved = {zone: max(0.0, residual[zone]["sink"]) for zone in zones}
    surplus = {zone: max(0.0, residual["source"][zone]) for zone in zones}
    unmet = sum(unserved.values())
    served = {zone: 1 - min(unserved[zone] / demand_mw[zone], 1)
              if demand_mw[zone] > 0 else 1.0 for zone in zones}
    congested = any(abs(flow) >= cap - 1e-9 and (unmet > 1e-9 or sum(surplus.values()) > 1e-9)
                    for flow, cap in ((west_flow, west_central_capacity_mw),
                                      (east_flow, east_central_capacity_mw)))
    adder = min(0.25, unmet * 0.022 + (0.025 if congested else 0))
    return GridState(west_flow, east_flow, west_central_capacity_mw,
                     east_central_capacity_mw, imports, congested, unmet,
                     unserved, surplus, served, round(adder, 4))
