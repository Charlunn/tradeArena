"""Runnable first world/market loop using the existing Market matching engine.

Run python -m worldpilot --output world-run.json
The CLI and opt-in world web mode share this engine; standard rooms are unchanged.
"""

import argparse
from dataclasses import asdict, replace
from datetime import date, timedelta
from hashlib import sha256
import json
from pathlib import Path
import platform

from arena.config import load_rules
from arena.core import Market
from .world import ASSET_NODES, WORLD_VERSION, World, number, settle_interval


def runtime_manifest():
    import scipy
    import numpy
    root = Path(__file__).resolve().parent
    return {"python": platform.python_version(), "scipy": scipy.__version__,
            "numpy": numpy.__version__, "solver": "scipy.optimize.linprog/highs",
            "sources": {name: sha256((root / name).read_bytes()).hexdigest()
                        for name in ("world.py", "world_training.py", "../arena/core.py", "../arena/config.py")}}


class WorldTrainingSession:
    def __init__(self, seed=42, delivery_day=date(2026, 10, 3), factory_task_units=1680.):
        self.factory_task_units = number(factory_task_units, "factory task", 1, 2016)
        self.world = World(seed, delivery_day)
        self.world.state = replace(self.world.state, production_remaining=self.factory_task_units)
        self.delivery_day = delivery_day
        original = load_rules(Path(__file__).resolve().parent.parent / "config/qinghai-draft-v0.3.json")
        # Explicit synthetic rules, not a silent amendment of current rooms.
        self.rules = replace(original, version="synthetic-world-contract-v1",
                             trading_weekdays_only=False, delivery_until_month_end=False,
                             max_order_quantity_mwh=100., max_hourly_gross_mwh=200.)
        self.market = Market(self.rules, delivery_day - timedelta(days=2))
        self.initial_forecast = self.world.forecast()
        self.closed = False
        self.commands = []
        self.ledger = []

    def observe(self, actor="factory"):
        if actor not in ASSET_NODES:
            raise ValueError("unknown participant")
        public = self.world.observe()
        if actor != "factory":
            public.pop("private_factory")
        return {"actor": actor, "public_world": public,
                "forecast": json.loads(json.dumps(self.initial_forecast)),
                "own_trades": [asdict(t) | {"delivery_day": t.delivery_day.isoformat()}
                               for t in self.market.trades if actor in (t.buyer_id, t.seller_id)]}

    def order(self, actor, side, hour, price, quantity):
        if self.closed:
            raise ValueError("D-2 contract window has closed")
        if actor not in ASSET_NODES:
            raise ValueError("unknown participant")
        order = self.market.submit(actor, side, self.delivery_day, hour, price, quantity)
        self.commands.append({"type": "order", "actor": actor, "side": side,
                              "hour": hour, "price": price, "quantity": quantity})
        return order

    def cancel(self, actor, order_id):
        if self.closed:
            raise ValueError("D-2 contract window has closed")
        self.market.cancel(actor, order_id)
        self.commands.append({"type": "cancel", "actor": actor, "order_id": order_id})

    def advance(self, **controls):
        if self.world.state.step >= 96:
            raise ValueError("one-day pilot is complete")
        # Physical transition can fail; do not close trading or append a command
        # until it succeeds. The day cannot be rewound by asking for a forecast.
        candidate = World(self.world.seed, self.world.start_day, self.world.state)
        row = candidate.advance(**controls)
        ledger = settle_interval(row, self.market.trades, self.delivery_day)
        if not self.closed:
            # Delivery closes the contract window. Expiry is part of this
            # recorded advance, so replay reproduces it without charging an
            # extra opportunity or pretending an unfilled quote is a contract.
            self.market.expire_open_orders()
        self.world.state = candidate.state
        self.world.rows.append(row)
        self.world.events.extend(candidate.events)
        self.closed = True
        self.commands.append({"type": "advance", "controls": controls})
        self.ledger.append(ledger)
        return json.loads(json.dumps(row))

    def report(self):
        payments = dict.fromkeys(ASSET_NODES, 0.)
        for ledger in self.ledger:
            for actor, values in ledger["accounts"].items():
                payments[actor] += values["cash_yuan"]
        pool = sum(v["clearing_pool_cash_yuan"] for v in self.ledger)
        s = self.world.state
        # A scenario-specific contribution margin before electricity, and an
        # explicit undelivered-task penalty. Not revenue or a fair multi-role rank.
        factory_value = s.produced * 650 - payments["factory"]
        penalty = s.production_remaining * 800 if s.step == 96 else None
        return {"mode": "M1+B0; synthetic DC; one delivery day", "completed": s.step == 96,
                "version": WORLD_VERSION, "seed": self.world.seed,
                "delivery_day": self.delivery_day.isoformat(),
                "steps": s.step, "state": asdict(s), "account_payments_yuan": payments,
                "clearing_pool_cash_yuan": pool, "cash_balance_yuan": sum(payments.values()) + pool,
                "unserved_mwh": sum(sum(r["unserved_mw"].values()) * .25 for r in self.world.rows),
                "factory_contribution_before_penalty_yuan": factory_value,
                "factory_undelivered_penalty_yuan": penalty,
                "factory_result_yuan": factory_value - penalty if penalty is not None else None,
                "limits": ["Synthetic parameters; not real Qinghai topology or V6 settlement",
                           "No strategic spot bids, startup/ramp costs, voltage, losses or N-1 security",
                           "Forecast is uncalibrated; faults occur only on interval boundaries",
                           "Single delivery day; no multi-role tournament ranking"]}

    def export(self):
        commands = json.loads(json.dumps(self.commands))
        result = {"version": WORLD_VERSION, "seed": self.world.seed,
                  "factory_task_units": self.factory_task_units,
                  "runtime": runtime_manifest(), "rules": asdict(self.rules),
                  "delivery_day": self.delivery_day.isoformat(), "commands": commands,
                  "forecast": self.initial_forecast, "rows": self.world.rows,
                  "ledger": self.ledger, "report": self.report()}
        result["digest"] = sha256(json.dumps(result, sort_keys=True, allow_nan=False).encode()).hexdigest()
        return json.loads(json.dumps(result, allow_nan=False))

    @classmethod
    def replay(cls, record):
        if record.get("version") != WORLD_VERSION:
            raise ValueError("unsupported world replay version")
        if record.get("runtime") != runtime_manifest():
            raise ValueError("replay source/runtime differs; use the recorded environment")
        session = cls(record["seed"], date.fromisoformat(record["delivery_day"]), record["factory_task_units"])
        for command in record["commands"]:
            kind = command["type"]
            if kind == "order":
                session.order(command["actor"], command["side"], command["hour"], command["price"], command["quantity"])
            elif kind == "cancel":
                session.cancel(command["actor"], command["order_id"])
            elif kind == "advance":
                session.advance(**command["controls"])
            else:
                raise ValueError("unknown world command")
        if session.export() != record:
            raise ValueError("world replay does not match; source, solver or record changed")
        return session


def demo(seed=42, hedge_ratio=.8, scenario="normal"):
    number(hedge_ratio, "hedge ratio", 0, 1)
    if scenario not in {"normal", "cloudy", "outage", "congested"}:
        raise ValueError("unknown scenario")
    session = WorldTrainingSession(seed)
    if hedge_ratio:
        for hour in range(24):
            # Named thermal counterparty, no free one-sided initial contracts.
            # Symmetric accepted quotes are a scripted fixture, not rational AI.
            session.order("thermal", "sell", hour, .284, 70 * hedge_ratio)
            session.order("factory", "buy", hour, .284, 70 * hedge_ratio)
    for step in range(96):
        # Controller uses only previously published weather. No future rows.
        weather = session.world.observe()["weather"]
        hour = step // 4
        battery = 8. if 10 <= hour < 15 and weather["cloud"] < .45 else (-8. if 18 <= hour < 22 else 0.)
        session.advance(battery_mw=battery,
                        solar_multiplier=.25 if scenario == "cloudy" and 10 <= hour < 16 else 1.,
                        thermal_available=not (scenario == "outage" and 10 <= hour < 16),
                        line_capacity_multiplier=.3 if scenario == "congested" else 1.)
    return session


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--hedge-ratio", type=float, default=.8)
    parser.add_argument("--scenario", choices=("normal", "cloudy", "outage", "congested"), default="normal")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--replay", type=Path)
    args = parser.parse_args()
    session = (WorldTrainingSession.replay(json.loads(args.replay.read_text(encoding="utf-8")))
               if args.replay else demo(args.seed, args.hedge_ratio, args.scenario))
    if args.output:
        args.output.write_text(json.dumps(session.export(), ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")
    print(json.dumps(session.report(), ensure_ascii=False, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
