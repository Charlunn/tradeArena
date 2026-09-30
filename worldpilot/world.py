"""Small synthetic DC world. M1 cost dispatch + B0 end-of-interval balancing.

Units: MW, MWh, m3, hours and yuan/MWh. No real Qinghai topology or rule claim.
Only this optional module imports SciPy, lazily at the solver boundary.
"""

from dataclasses import asdict, dataclass, replace
from datetime import date, timedelta
from hashlib import sha256
import json
from math import exp, isfinite, pi, sin
from random import Random

NODES = ("west", "central", "east")
ASSET_NODES = {"solar": "west", "wind": "west", "hydro": "central",
               "thermal": "east", "external": "east", "factory": "east",
               "residents": "central", "battery": "central"}
WORLD_VERSION = "synthetic-dc-loop-v1"


def number(value, name, low=0.0, high=float("inf")):
    if type(value) not in (int, float) or not isfinite(value) or not low <= value <= high:
        raise ValueError(f"{name} must be finite in [{low}, {high}]")
    return float(value)


@dataclass(frozen=True)
class Line:
    id: str
    source: str
    target: str
    capacity_mw: float
    reactance_pu: float


DEFAULT_LINES = (Line("west-central", "west", "central", 40., .1),
                 Line("central-east", "central", "east", 40., .12),
                 Line("west-east", "west", "east", 15., .2))


def dispatch(capacity: dict, demand: dict, costs: dict,
             lines=DEFAULT_LINES, injections=None) -> dict:
    """Lossless DC LP; unmet demand is explicit, costly, and never fake supply.

    Prices are nodal marginal costs (research values), not official spot tariffs.
    The linear model has no commitment, reactive power or dynamic security.
    """
    try:
        import numpy as np
        from scipy.optimize import linprog
    except ImportError as error:
        raise RuntimeError("Optional world engine needs requirements-world.txt") from error
    generators = ("solar", "wind", "hydro", "thermal", "external")
    if set(capacity) != set(generators) or set(costs) != set(generators) or set(demand) != set(NODES):
        raise ValueError("invalid dispatch asset or node set")
    injections = injections or dict.fromkeys(NODES, 0.)
    if set(injections) != set(NODES):
        raise ValueError("invalid injection nodes")
    for key in generators:
        number(capacity[key], key)
        number(costs[key], key + " cost", 0, 9999)
    for node in NODES:
        number(demand[node], node)
        number(injections[node], node + " injection")
    ids = set()
    for line in lines:
        if line.id in ids or line.source not in NODES or line.target not in NODES or line.source == line.target:
            raise ValueError("invalid or duplicate line")
        ids.add(line.id)
        number(line.capacity_mw, "line capacity")
        number(line.reactance_pu, "reactance", 1e-6)
    # [5 generators, 3 shed, 3 angles, N flows, 3 curtailed fixed injections]
    flow_start = 11
    spill_start = flow_start + len(lines)
    count = spill_start + 3
    objective = [costs[g] for g in generators] + [10000.] * 3 + [0.] * (count - 8)
    bounds = [(0., capacity[g]) for g in generators]
    bounds += [(0., demand[n]) for n in NODES]
    bounds += [(0., 0.), (None, None), (None, None)]
    bounds += [(-line.capacity_mw, line.capacity_mw) for line in lines]
    bounds += [(0., injections[n]) for n in NODES]
    a, b = [], []
    for i, node in enumerate(NODES):
        row = [0.] * count
        for j, g in enumerate(generators):
            if ASSET_NODES[g] == node:
                row[j] = 1.
        row[5 + i], row[spill_start + i] = 1., -1.
        for j, line in enumerate(lines):
            row[flow_start + j] = float(line.target == node) - float(line.source == node)
        a.append(row)
        b.append(demand[node] - injections[node])
    for j, line in enumerate(lines):
        row = [0.] * count
        row[flow_start + j] = 1.
        # 100 MVA base, theta in radians, x in per unit.
        row[8 + NODES.index(line.source)] = -100 / line.reactance_pu
        row[8 + NODES.index(line.target)] = 100 / line.reactance_pu
        a.append(row)
        b.append(0.)
    result = linprog(objective, A_eq=a, b_eq=b, bounds=bounds, method="highs")
    if not result.success or result.status != 0:
        raise RuntimeError(f"dispatch failed: status={result.status}; {result.message}")
    x = result.x
    if not np.all(np.isfinite(x)) or not np.all(np.isfinite(result.eqlin.marginals)):
        raise RuntimeError("nonfinite dispatch or price")
    residual = float(np.max(np.abs(np.array(a) @ x - np.array(b))))
    if residual > 1e-6 or any((lo is not None and v < lo - 1e-6) or
                             (hi is not None and v > hi + 1e-6)
                             for v, (lo, hi) in zip(x, bounds)):
        raise RuntimeError("dispatch violates physical constraints")
    return {"generation_mw": dict(zip(generators, map(float, x[:5]))),
            "unserved_mw": dict(zip(NODES, map(float, x[5:8]))),
            "angles_rad": dict(zip(NODES, map(float, x[8:11]))),
            "flows_mw": {line.id: float(x[flow_start + j]) for j, line in enumerate(lines)},
            "injection_spill_mw": dict(zip(NODES, map(float, x[spill_start:]))),
            "prices_yuan_per_mwh": dict(zip(NODES, map(float, result.eqlin.marginals[:3]))),
            "objective_yuan_per_hour": float(result.fun), "max_residual_mw": residual}


@dataclass(frozen=True)
class WorldState:
    step: int = 0
    cloud: float = .35
    wind_factor: float = .4
    reservoir_m3: float = 1000000.
    battery_mwh: float = 20.
    production_remaining: float = 1680.
    produced: float = 0.
    thermal_repair_step: int = 0


class World:
    """Sequential world; observation and forecasting do not advance the clock.

    Stochastic streams depend on (seed, absolute step, event type). Reads and
    adding agents cannot consume randomness. Faults are exogenous in v1.
    """
    dt = .25
    water_mwh_per_m3 = .00024525  # fixed 100m head, 90% conversion; synthetic
    reservoir_limit_m3 = 2000000.
    battery_limit_mwh = 40.
    battery_efficiency = .9

    def __init__(self, seed=42, start_day=date(2026, 10, 3), state=None):
        if type(seed) is not int or not 0 <= seed < 2**32:
            raise ValueError("invalid seed")
        self.seed, self.start_day = seed, start_day
        self.state = state or WorldState()
        if type(self.state.step) is not int or self.state.step < 0:
            raise ValueError("invalid world step")
        if type(self.state.thermal_repair_step) is not int or self.state.thermal_repair_step < 0:
            raise ValueError("invalid repair step")
        for field, high in (("cloud", 1), ("wind_factor", 1),
                            ("reservoir_m3", self.reservoir_limit_m3),
                            ("battery_mwh", self.battery_limit_mwh),
                            ("production_remaining", float("inf")), ("produced", float("inf"))):
            number(getattr(self.state, field), field, 0, high)
        self.rows = []
        self.events = []
        self._forecast_vintages = {}

    def _rng(self, event):
        key = f"{WORLD_VERSION}:{self.seed}:{self.state.step}:{event}"
        return Random(int.from_bytes(sha256(key.encode()).digest()[:8], "big"))

    def observe(self):
        s = self.state
        return {"version": WORLD_VERSION, "step": s.step,
                "time": f"{self.start_day + timedelta(days=s.step // 96)}T{(s.step % 96)//4:02d}:{(s.step % 4)*15:02d}:00+08:00",
                "weather": {"cloud": s.cloud, "wind_factor": s.wind_factor},
                "private_factory": {"production_remaining": s.production_remaining, "produced": s.produced},
                "public_notices": [dict(e) for e in self.events if e["published_step"] <= s.step],
                "last_prices": dict(self.rows[-1]["prices_yuan_per_mwh"]) if self.rows else None}

    def forecast(self, points=96):
        """Immutable conditional expectation, no future draws or realized rows.

        A deliberately simple forecast, not a calibrated probabilistic model.
        """
        if type(points) is not int or not 1 <= points <= 672:
            raise ValueError("forecast horizon outside 1..672")
        key = (self.state.step, points)
        if key not in self._forecast_vintages:
            s = self.state
            values = []
            for lead in range(1, points + 1):
                cloud = .35 + (s.cloud - .35) * .96**lead
                wind = .4 + (s.wind_factor - .4) * .97**lead
                hour = ((s.step + lead - 1) % 96 + .5) / 4
                solar = 100 * max(0., sin(pi * (hour - 6) / 12)) * (1 - cloud)
                values.append({"step": s.step + lead - 1, "solar_mw": solar, "wind_mw": 35 * wind})
            self._forecast_vintages[key] = {"issued_step": s.step, "points": values,
                                             "kind": "uncalibrated_conditional_mean"}
        return json.loads(json.dumps(self._forecast_vintages[key]))

    def advance(self, factory_mw=70., battery_mw=0., *, solar_multiplier=1.,
                thermal_available=True, line_capacity_multiplier=1.):
        """Commit one B0 interval atomically after successful validated dispatch.

        Positive battery_mw charges; negative discharges. Instructor shocks are
        explicit exogenous inputs, not orders available to a trading policy.
        All changes occur at interval boundaries; no intra-interval fault claim.
        """
        number(factory_mw, "factory target", 0, 84)
        number(battery_mw, "battery setpoint", -10, 10)
        number(solar_multiplier, "solar multiplier", 0, 1.5)
        number(line_capacity_multiplier, "line capacity multiplier", 0, 2)
        if type(thermal_available) is not bool:
            raise ValueError("thermal_available must be bool")
        s = self.state
        # Joint persistence: common cloud/wind disturbance, plus local wind noise.
        innovation = self._rng("weather").gauss(0, .06)
        cloud = max(0., min(.95, .35 + .96 * (s.cloud - .35) + innovation))
        wind = max(.02, min(.95, .4 + .97 * (s.wind_factor - .4) +
                           .3 * innovation + self._rng("wind").gauss(0, .035)))
        repair = s.thermal_repair_step
        new_events = []
        if s.step >= repair and self._rng("fault").random() < 1 - exp(-.002 * self.dt):
            repair = s.step + 8
            new_events.append({"id": f"thermal-{s.step}", "kind": "thermal_outage",
                               "effective_step": s.step, "published_step": s.step + 1,
                               "expected_return_step": repair})
        hour = (s.step % 96 + .5) / 4
        solar = 100 * max(0., sin(pi * (hour - 6) / 12)) * (1 - cloud) * solar_multiplier
        inflow_m3 = 25 * self.dt * 3600
        water = s.reservoir_m3 + inflow_m3
        spill_m3 = max(0., water - self.reservoir_limit_m3)
        water -= spill_m3
        capacity = {"solar": solar, "wind": 35 * wind,
                    "hydro": min(30., water * self.water_mwh_per_m3 / self.dt),
                    "thermal": 100. if thermal_available and s.step >= repair else 0., "external": 50.}
        charge = min(max(battery_mw, 0), (self.battery_limit_mwh - s.battery_mwh) / (self.dt * self.battery_efficiency))
        discharge = min(max(-battery_mw, 0), s.battery_mwh * self.battery_efficiency / self.dt)
        factory = min(factory_mw, s.production_remaining / self.dt)
        residential = 20 * (1 + .12 * sin(pi * (hour - 17) / 12))
        demand = {"west": 0., "central": residential + charge, "east": factory}
        result = dispatch(capacity, demand, {"solar": 0., "wind": 10., "hydro": 90., "thermal": 310., "external": 450.},
                          tuple(replace(line, capacity_mw=line.capacity_mw * line_capacity_multiplier) for line in DEFAULT_LINES),
                          {"west": 0., "central": discharge, "east": 0.})
        fractions = {n: (1 - result["unserved_mw"][n] / demand[n]) if demand[n] else 1. for n in NODES}
        charge *= fractions["central"]
        discharge -= result["injection_spill_mw"]["central"]
        produced = factory * fractions["east"] * self.dt  # fixed intensity: 1 MWh/unit
        release_m3 = result["generation_mw"]["hydro"] * self.dt / self.water_mwh_per_m3
        water_next = water - release_m3
        battery_next = s.battery_mwh + charge * self.dt * self.battery_efficiency - discharge * self.dt / self.battery_efficiency
        if not -1e-6 <= water_next <= self.reservoir_limit_m3 + 1e-6 or not -1e-8 <= battery_next <= self.battery_limit_mwh + 1e-8:
            raise RuntimeError("inventory outside tolerance")
        # Snap only floating-point boundary residue, never repair material loss.
        water_next = max(0., min(self.reservoir_limit_m3, water_next))
        battery_next = max(0., min(self.battery_limit_mwh, battery_next))
        next_state = WorldState(s.step + 1, cloud, wind, water_next, battery_next,
                                max(0., s.production_remaining - produced), s.produced + produced, repair)
        meters = {g: -mw * self.dt for g, mw in result["generation_mw"].items()}
        meters.update(factory=produced, residents=residential * fractions["central"] * self.dt,
                      battery=(charge - discharge) * self.dt)
        if abs(sum(meters.values())) > 1e-6:
            raise RuntimeError("meter ledger does not conserve energy")
        row = {**result, "step": s.step, "cloud": cloud, "wind_factor": wind,
               "available_mw": capacity, "requested_mw": demand, "meters_mwh": meters,
               "battery_charge_mwh": charge * self.dt, "battery_discharge_mwh": discharge * self.dt,
               "inflow_m3": inflow_m3, "spill_m3": spill_m3, "release_m3": release_m3,
               "before": asdict(s), "after": asdict(next_state),
               "controls": {"factory_mw": factory_mw, "battery_mw": battery_mw,
                            "solar_multiplier": solar_multiplier, "thermal_available": thermal_available,
                            "line_capacity_multiplier": line_capacity_multiplier}}
        # No mutation before this commit point, including fault notices.
        self.state = next_state
        self.events.extend(new_events)
        self.rows.append(row)
        return json.loads(json.dumps(row))


def settle_interval(row, trades, delivery_day):
    """Paired contracts with a common east-node settlement reference.

    Account cash is positive when paying. Congestion surplus goes to a named
    clearing pool; this is a synthetic CfD ledger, not Qinghai V6 settlement.
    Every meter appears once, including external trade and battery losses.
    """
    prices = row["prices_yuan_per_mwh"]
    if set(prices) != set(NODES) or set(row["meters_mwh"]) != set(ASSET_NODES):
        raise ValueError("incomplete settlement nodes or meters")
    for price in prices.values():
        number(price, "settlement price", -10000, 10000)
    for meter in row["meters_mwh"].values():
        number(meter, "meter MWh", -1e9, 1e9)
    if abs(sum(row["meters_mwh"].values())) > 1e-6:
        raise ValueError("unbalanced settlement meters")
    reference = prices["east"]
    accounts = {a: {"meter_mwh": row["meters_mwh"][a], "contract_mwh": 0.,
                    "contract_cash_yuan": 0., "spot_cash_yuan": row["meters_mwh"][a] * prices[node]}
                for a, node in ASSET_NODES.items()}
    seen = set()
    for trade in trades:
        if trade.id in seen:
            raise ValueError("duplicate contract trade")
        seen.add(trade.id)
        if trade.delivery_day != delivery_day or trade.period != row["step"] % 96 // 4:
            continue
        if trade.buyer_id not in accounts or trade.seller_id not in accounts or trade.buyer_id == trade.seller_id:
            raise ValueError("contract must name two valid accounts")
        number(trade.quantity_mwh, "contract MWh", 1e-12)
        number(trade.price, "contract price")
        for actor, sign in ((trade.buyer_id, 1), (trade.seller_id, -1)):
            quantity = sign * trade.quantity_mwh / 4
            accounts[actor]["contract_mwh"] += quantity
            accounts[actor]["contract_cash_yuan"] += quantity * trade.price * 1000
            accounts[actor]["spot_cash_yuan"] -= quantity * reference
    for values in accounts.values():
        values["cash_yuan"] = values["contract_cash_yuan"] + values["spot_cash_yuan"]
    pool = -sum(v["cash_yuan"] for v in accounts.values())
    rent = sum(row["flows_mw"][line.id] * (prices[line.target] - prices[line.source]) * .25
               for line in DEFAULT_LINES)
    if abs(pool + rent) > 1e-5:
        raise ValueError("cash does not reconcile with network congestion rent")
    return {"accounts": accounts, "clearing_pool_cash_yuan": pool,
            "network_congestion_rent_yuan": rent, "reference_price_yuan_per_mwh": reference}
