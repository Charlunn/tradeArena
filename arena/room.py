"""Shared, replayable training room for human and AI market participants."""

from dataclasses import asdict, dataclass
from collections import defaultdict, OrderedDict
from copy import copy, deepcopy
from datetime import date, timedelta
from hashlib import sha256
from hmac import compare_digest
from itertools import count
from math import floor, isfinite, sin, pi
from random import Random
import json
import zlib
from typing import Mapping

from .agents import AdaptiveAgent, Observation, visible_book
from .config import MarketRules
from .core import Market, MarketError
from .game import SyntheticScenario
from .generation import fleet_config
from .presets import month_preset, scenario_controls as preset_controls
from .production import ProductionModel, profiles
from .roster import Participant, make_roster, roster_config, roster_snapshot, roster_summary
from .settlement import IllustrativeTwoSettlement, V6VolumeDifferenceSettlement, SettlementResult
from .spot_rules import load_spot_rules_for_date
from .decision_data import new_record
from .training_clock import TrainingClock


def token_hash(token: str) -> str:
    return sha256(token.encode("utf-8")).hexdigest()


def _rng(*parts: object) -> Random:
    return Random(int.from_bytes(sha256(":".join(map(str, parts)).encode()).digest()[:8], "big"))


@dataclass
class RoomSeat:
    id: str
    name: str
    side: str
    archetype: str
    kind: str
    zone: str
    size: str
    retailer_id: str | None = None
    client_count: int = 0
    claimable: bool = True
    human_name: str | None = None
    token_digest: str | None = None
    telemetry_mode: str = "delayed"

    @property
    def is_human(self) -> bool:
        return self.token_digest is not None


class TrainingRoom:
    def __init__(self, rules: MarketRules, start_day: date, seed: int,
                 host_digest: str, invite_digest: str,
                 scenario_controls: Mapping[str, float] | None = None,
                 profile_snapshots: Mapping[str, dict] | None = None,
                 generation_snapshot: dict | None = None,
                 roster_saved: list[dict] | None = None,
                 roster_settings: dict | None = None,
                 month_preset_snapshot: dict | None = None,
                 spot_rules_snapshot: dict | None = None,
                 clock_options: Mapping | None = None):
        if not 0 <= seed <= 2**32 - 1:
            raise ValueError("seed must fit in 32 bits")
        self.rules = rules
        self.managed = False
        self.observed_snapshots = OrderedDict()
        self.last_ai_point = None
        self.spot_rules = load_spot_rules_for_date(start_day) if spot_rules_snapshot is None else dict(spot_rules_snapshot)
        self.start_day = start_day
        self.seed = seed
        self.host_digest = host_digest
        self.additional_host_digests: set[str] = set()
        self.invite_digest = invite_digest
        self.scenario_controls = preset_controls(start_day, dict(scenario_controls or {}))
        self.roster_settings = {**roster_config(), **(roster_settings or {})}
        scale = self.roster_settings["generation_scale"]
        self.scenario_controls.setdefault("west_central_capacity_mw", 4.0 * scale)
        self.scenario_controls.setdefault("east_central_capacity_mw", 8.0 * scale)
        self.month_preset = month_preset_snapshot or month_preset(start_day)
        self.month_end = date(start_day.year + (start_day.month == 12),
                              start_day.month % 12 + 1, 1) - timedelta(days=1)
        self.market = Market(rules, start_day)
        self.roster = make_roster(roster_saved)
        self.participants = {row.id: row for row in self.roster}
        self.seats = {row.id: RoomSeat(row.id, row.name, row.side, row.archetype,
                                      row.kind, row.zone, row.size, row.retailer_id,
                                      len(row.client_ids), row.claimable)
                      for row in self.roster}
        self.roster_summary = roster_summary(self.roster)
        self.generation_weights = {kind: sum(row.size_weight for row in self.roster
                                             if row.kind == "generator" and row.archetype == kind)
                                   for kind in ("thermal", "hydro", "solar", "wind")}
        self.generation_plans: dict[tuple[str, date], float] = {}
        self._generation_factors_cache: dict[date, dict[str, float]] = {}
        catalog = profiles()
        self.production = {
            row.id: ProductionModel(
                row.profile_id, "iot" if row.retailer_id and
                self.participants[row.retailer_id].kind == "vpp" else "delayed",
                seed ^ (_rng(row.id).getrandbits(32)),
                load_factor=self.roster_settings["industry_base_load_factor"] *
                            row.size_weight * self.scenario_controls["load_factor"],
                profile_snapshot=(profile_snapshots or {}).get(row.id, catalog[row.profile_id]))
            for row in self.roster if row.profile_id
        }
        if generation_snapshot is None:
            generation_snapshot = fleet_config()
            for kind in ("thermal", "hydro", "solar", "wind"):
                for key, value in generation_snapshot[kind].items():
                    if key.endswith("_mw") or key.endswith("_mwh") or key == "ramp_mw_per_point":
                        generation_snapshot[kind][key] = value * scale
        self.scenario = SyntheticScenario(
            seed, rules, self.scenario_controls, network_enabled=True,
            generation_config=generation_snapshot,
            additional_production=self.production,
            additional_retailer_count=0, include_default_industrial_load=False,
            network_scale=scale, generation_factors=self._generation_factors, start_day=start_day)
        self.generation_snapshot = self.scenario.generation_config
        self.settlement_policy = IllustrativeTwoSettlement()
        self.settlements: dict[str, list[SettlementResult]] = {key: [] for key in self.seats}
        self.public_spot: dict[str, list[float]] = {}
        self.commands: list[dict] = []
        self.ai_ordered: set[tuple[str, date, int, int]] = set()
        self.current_point = 0
        self.ai_rounds_today = 0
        self.started = False
        self.finished = False
        self.room_id: str | None = None
        self.record_decisions = False
        self.pending_decisions: list[dict] = []
        self.clock = TrainingClock.from_options(clock_options)

    def sync_clock(self) -> None:
        """Align the operational clock with the replayable economic cursor."""
        if self.finished:
            self.clock.sync("review", 20)
        elif not self.started:
            self.clock.sync("waiting", 0)
        elif self.current_point >= 10 * self.rules.points_per_period + 20:
            self.clock.sync("delivery", 20)
        else:
            step = max(0, min(20, self.current_point - 10 * self.rules.points_per_period))
            self.clock.sync("trading", step)

    def clock_cursor(self) -> dict:
        return {"trading_day": self.trading_day.isoformat(),
                "current_point": self.current_point, "started": self.started,
                "finished": self.finished}

    def clock_can_trade(self) -> bool:
        return (self.clock.phase == "trading" and self.clock.trade_step < 20 and
                self.started and not self.finished and not self.clock.error)

    def decision_observation(self, seat_id: str, day: date | None = None,
                             period: int | None = None) -> dict:
        """Server-side information available before an action, without future outcomes."""
        book = [self._order(order) for order in (self.market.orders_for(day, period)
                if day is not None and period is not None else self.market.orders.values())
                if order.status == "open" and order.market_type == "continuous"
                and (day is None or order.delivery_day == day)
                and (period is None or order.period == period)]
        seat = self.seats[seat_id]
        today_spot = self.public_spot.get(self.trading_day.isoformat(), [])
        book_top = (sorted((row for row in book if row["side"] == "buy"),
                           key=lambda row: (-row["price"], row["id"]))[:10] +
                    sorted((row for row in book if row["side"] == "sell"),
                           key=lambda row: (row["price"], row["id"]))[:10])
        return {"trading_day": self.trading_day.isoformat(), "point": self.current_point,
                "delivery_day": day.isoformat() if day else None, "period": period,
                "rules_version": self.rules.version,
                "market_event_index": len(self.market.events),
                "actions_remaining": self.rules.max_monthly_actions - self.market.actions_used(seat_id),
                "seat": {"id": seat_id, "kind": seat.kind, "archetype": seat.archetype,
                         "size": seat.size, "zone": seat.zone, "side": seat.side},
                "forecast_mwh": self._forecast(seat_id, day, period) if day is not None and period is not None else None,
                "position_mwh": self._position(seat_id, day, period) if day is not None and period is not None else None,
                "book_depth_mwh": {side: round(sum(row["remaining_mwh"] for row in book
                                                  if row["side"] == side), 6)
                                   for side in ("buy", "sell")},
                "book_order_count": len(book), "public_book_top": book_top,
                "public_spot_today": list(today_spot),
                "visibility": "server_reconstructed_at_action"}

    def trace(self, seat_id: str | None, controller: str, kind: str,
              observation: dict, intent: dict, outcome: dict, policy: dict | None = None) -> None:
        if self.record_decisions and self.room_id:
            self.pending_decisions.append(new_record(self.room_id, seat_id, controller,
                                                     kind, observation, intent, outcome, policy))

    @property
    def trading_day(self) -> date:
        return self.market.trading_day

    @property
    def earliest_delivery(self) -> date | None:
        day = self.trading_day + timedelta(days=self.rules.earliest_delivery_offset_days)
        return day if day <= self.month_end else None

    def authenticate(self, token: str) -> tuple[bool, str | None]:
        digest = token_hash(token)
        if compare_digest(digest, self.host_digest) or digest in self.additional_host_digests:
            return True, None
        for seat in self.seats.values():
            if seat.token_digest and compare_digest(digest, seat.token_digest):
                return False, seat.id
        raise PermissionError("invalid room access token")

    def check_invite(self, code: str) -> None:
        if not isinstance(code, str) or not code.strip():
            raise ValueError("room invite code is required")
        if not compare_digest(token_hash(code.strip().upper()), self.invite_digest):
            raise ValueError("invalid room invite code")

    def lobby(self, code: str) -> dict:
        self.check_invite(code)
        return self._public()

    def join(self, code: str | None, seat_id: str, name: str, token_digest: str,
             telemetry_mode: str = "delayed") -> None:
        self.check_invite(code)
        self.assign_seat(seat_id, name, token_digest, telemetry_mode)

    def assign_seat(self, seat_id: str, name: str, token_digest: str,
                    telemetry_mode: str = "delayed") -> None:
        """Internal assignment after management authorization or trusted replay."""
        if self.started:
            raise ValueError("room has already started")
        if seat_id not in self.seats:
            raise ValueError("unknown room seat")
        seat = self.seats[seat_id]
        if not seat.claimable:
            raise ValueError("retail customer trades through its retailer")
        if seat.is_human:
            raise ValueError("seat is already taken")
        if not isinstance(name, str) or not 1 <= len(name.strip()) <= 30:
            raise ValueError("participant name must be 1-30 characters")
        if telemetry_mode not in {"iot", "delayed"}:
            raise ValueError("unknown telemetry mode")
        seat.human_name = name.strip()
        seat.token_digest = token_digest
        seat.telemetry_mode = telemetry_mode
        if seat_id in self.production:
            self.production[seat_id].telemetry_mode = telemetry_mode
        self.commands.append({"type": "join", "seat_id": seat_id, "name": seat.human_name,
                              "token_digest": token_digest, "telemetry_mode": telemetry_mode})

    def start(self) -> None:
        if self.started:
            raise ValueError("room has already started")
        self.started = True
        self.commands.append({"type": "start"})
        self._open_day()
        self.clock.begin()
        self.sync_clock()

    def _open_day(self) -> None:
        # Room training begins at 10:00; no AI orders are inserted before access.
        self.current_point = 10 * self.rules.points_per_period
        self.public_spot[self.trading_day.isoformat()] = self.scenario.prices(self.trading_day)[:self.current_point]
        self.last_ai_point = None

    def _require_open(self) -> None:
        if not self.started or self.finished or self.current_point < 10 * self.rules.points_per_period:
            raise ValueError("room is not open for trading")

    def _forecast(self, seat_id: str, day: date, period: int) -> float:
        row = self.participants[seat_id]
        if seat_id in self.production:
            return self.production[seat_id].forecast_hourly(day, period)
        if row.kind in {"retailer", "vpp"}:
            return round(sum(self.production[client].forecast_hourly(day, period)
                             for client in row.client_ids), 4)
        if row.kind == "generator":
            # Forecast is a planning signal, never a lookup of realized dispatch.
            # Separate seed stream and issued day prevent perfect future telemetry.
            rng = _rng(self.seed, self.trading_day, day, row.id, "generation_forecast_v2")
            capacity = self.generation_snapshot[row.archetype]["max_mw"]
            total = self.generation_weights[row.archetype]
            share = row.size_weight / total if total else 0.0
            fraction = self.generation_plans.get((row.id, day), 1.0)
            controls = self.scenario.controls
            if row.archetype == "solar":
                from math import sin, pi
                daylight = max(0.0, sin(pi * (period + 0.5 - 6) / 12))
                availability = min(1., max(0., .775 * controls.solar_resource + rng.uniform(-.12, .12))) * daylight
            elif row.archetype == "wind":
                availability = min(1., max(0., .60 * controls.wind_resource + rng.uniform(-.15, .15)))
            elif row.archetype == "hydro":
                availability = min(1., max(0., .55 * controls.hydro_inflow + rng.uniform(-.08, .08)))
            else:
                availability = .75
            return round(capacity * share * fraction * availability, 4)
        return 0.0

    def _generation_factors(self, day: date) -> dict[str, float]:
        if day in self._generation_factors_cache:
            return self._generation_factors_cache[day]
        effective = defaultdict(float)
        for row in self.roster:
            if row.kind == "generator":
                effective[row.archetype] += row.size_weight * self.generation_plans.get((row.id, day), 1.0)
        factors = {kind: min(1.0, max(0.0, effective[kind] / total))
                   for kind, total in self.generation_weights.items()}
        self._generation_factors_cache[day] = factors
        return factors

    def _generation_share(self, row: Participant, day: date) -> float:
        effective_total = self.generation_weights[row.archetype] * self._generation_factors(day)[row.archetype]
        return (row.size_weight * self.generation_plans.get((row.id, day), 1.0) /
                effective_total if effective_total > 0 else 0.0)

    def _baseline(self, seat_id: str, day: date, period: int) -> float:
        if self.seats[seat_id].side == "sell":
            return 0.0
        if self.participants[seat_id].kind == "retail_customer":
            return 0.0
        if seat_id in self.production:
            return self.production[seat_id].baseline_hourly(day, period) * self.rules.initial_user_contract_ratio
        return self._forecast(seat_id, day, period) * self.rules.initial_user_contract_ratio

    def _position(self, seat_id: str, day: date, period: int) -> float:
        return self._baseline(seat_id, day, period) + self.market.position_mwh(seat_id, day, period)

    def _validate_position(self, seat_id: str, side: str, day: date,
                           period: int, quantity_mwh: float) -> None:
        seat = self.seats[seat_id]
        if type(period) is not int or not 0 <= period < self.rules.periods_per_day:
            raise MarketError("invalid delivery period")
        if seat.kind == "retail_customer":
            raise MarketError("retail customer trades through its retailer")
        if side not in {"buy", "sell"} or (seat.side != "both" and side != seat.side):
            raise MarketError("trade direction is not permitted for this seat")
        position = self._position(seat_id, day, period)
        open_quantity = sum(order.remaining_mwh for order in self.market.orders_for(day, period)
                            if order.agent_id == seat_id and order.status == "open"
                            and order.delivery_day == day and order.period == period
                            and order.side == side)
        if side == "buy":
            ceiling = (self._forecast(seat_id, day, period) *
                       self.rules.max_user_contract_to_forecast_ratio
                       if seat.side in {"buy", "both"} else 0.0)
            if position + open_quantity + quantity_mwh > ceiling + 1e-9:
                raise MarketError("buy quantity exceeds seat forecast ceiling")
        else:
            floor = (-self._forecast(seat_id, day, period) *
                     self.rules.max_user_contract_to_forecast_ratio
                     if seat.side == "sell" else
                     self._baseline(seat_id, day, period) -
                     self._forecast(seat_id, day, period) * .25
                     if seat.side == "both" else 0.0)
            if position - open_quantity - quantity_mwh < floor - 1e-9:
                raise MarketError("sell quantity exceeds seat position or generation")

    def submit(self, seat_id: str, side: str, day: date, period: int,
               price: float, quantity_mwh: float) -> dict:
        self._require_open()
        if not self.started or self.finished:
            raise ValueError("room is not trading")
        if seat_id not in self.seats:
            raise ValueError("unknown room seat")
        if not all(isfinite(value) for value in (price, quantity_mwh)):
            raise ValueError("price and quantity must be finite")
        self._validate_position(seat_id, side, day, period, quantity_mwh)
        order = self.market.submit(seat_id, side, day, period, price, quantity_mwh)
        self.commands.append({"type": "submit", "seat_id": seat_id, "side": side,
                              "delivery_day": day.isoformat(), "period": period,
                              "price": price, "quantity_mwh": quantity_mwh})
        return self._order(order)

    def cancel(self, seat_id: str, order_id: int) -> None:
        self._require_open()
        if not self.started or self.finished:
            raise ValueError("room is not trading")
        self.market.cancel(seat_id, order_id)
        self.commands.append({"type": "cancel", "seat_id": seat_id, "order_id": order_id})

    def submit_batch(self, seat_id: str, orders: list[dict]) -> list[dict]:
        """Commit one delivery day's hourly declarations atomically for one action."""
        self._require_open()
        if not self.started or self.finished or seat_id not in self.seats:
            raise ValueError("room seat is not trading")
        if not isinstance(orders, list) or not 1 <= len(orders) <= 24:
            raise ValueError("batch must contain 1 through 24 periods")
        if len({item["delivery_day"] for item in orders}) != 1 or len({item["period"] for item in orders}) != len(orders):
            raise ValueError("batch requires one delivery day and unique periods")
        staged = copy(self)
        staged.market = copy(self.market)
        staged.market.orders = deepcopy(self.market.orders)
        staged.market.trades = list(self.market.trades)
        staged.market.events = list(self.market.events)
        staged.market._actions = dict(self.market._actions)
        staged.market._directions = dict(self.market._directions)
        staged.market._ids = count(max(self.market.orders, default=0) + 1)
        staged.market._sequence = count(max((o.sequence for o in self.market.orders.values()), default=0) + 1)
        staged.market._trade_ids = count(max((t.id for t in self.market.trades), default=0) + 1)
        results = []
        for index, item in enumerate(orders):
            day = date.fromisoformat(item["delivery_day"])
            period = item["period"]
            if not isinstance(period, int) or isinstance(period, bool):
                raise ValueError("invalid delivery period")
            if any(type(item[key]) not in (int, float) or not isfinite(item[key])
                   for key in ("price", "quantity_mwh")):
                raise ValueError("price and quantity must be finite numbers")
            price, quantity = float(item["price"]), float(item["quantity_mwh"])
            staged._validate_position(seat_id, item["side"], day, period, quantity)
            order = staged.market.submit(seat_id, item["side"], day, period, price, quantity, _charge=index == 0)
            results.append(self._order(order))
        self.market = staged.market
        self.commands.append({"type": "submit_batch", "seat_id": seat_id, "orders": deepcopy(orders)})
        return results

    def cancel_period(self, seat_id: str, order_ids: list[int]) -> None:
        """Cancel selected orders within exactly one period for one action."""
        if not self.started or self.finished:
            raise ValueError("room is not trading")
        if not isinstance(order_ids, list) or not order_ids or any(type(i) is not int for i in order_ids) or len(set(order_ids)) != len(order_ids):
            raise ValueError("select orders from one period")
        selected = [self.market.orders.get(order_id) for order_id in order_ids]
        if any(order is None or order.agent_id != seat_id or order.status != "open" for order in selected):
            raise MarketError("order is not cancellable by this agent")
        if len({(order.delivery_day, order.period) for order in selected}) != 1:
            raise ValueError("cannot cancel multiple periods together")
        for index, order_id in enumerate(order_ids):
            self.market.cancel(seat_id, order_id, _charge=index == 0)
        self.commands.append({"type": "cancel_period", "seat_id": seat_id, "order_ids": list(order_ids)})

    def auction_submit(self, seat_id: str, orders: list[dict]) -> list[dict]:
        self._require_open()
        if not self.started or self.finished or seat_id not in self.seats:
            raise ValueError("room seat is not trading")
        if not isinstance(orders, list) or not 1 <= len(orders) <= 24:
            raise ValueError("batch must contain 1 through 24 periods")
        if len({o["delivery_day"] for o in orders}) != 1 or len({o["period"] for o in orders}) != len(orders):
            raise ValueError("batch requires one delivery day and unique periods")
        staged = copy(self)
        staged.market = copy(self.market)
        staged.market.orders = deepcopy(self.market.orders)
        staged.market.trades = list(self.market.trades)
        staged.market.events = list(self.market.events)
        staged.market._actions = dict(self.market._actions)
        staged.market._directions = dict(self.market._directions)
        staged.market._ids = count(max(self.market.orders, default=0) + 1)
        staged.market._sequence = count(max((o.sequence for o in self.market.orders.values()), default=0) + 1)
        staged.market._trade_ids = count(max((t.id for t in self.market.trades), default=0) + 1)
        results = []
        for index, item in enumerate(orders):
            day = date.fromisoformat(item["delivery_day"])
            period = item["period"]
            if not isinstance(period, int) or isinstance(period, bool):
                raise ValueError("invalid delivery period")
            if any(type(item[key]) not in (int, float) or not isfinite(item[key])
                   for key in ("price", "quantity_mwh")):
                raise ValueError("price and quantity must be finite numbers")
            price, quantity = float(item["price"]), float(item["quantity_mwh"])
            staged._validate_position(seat_id, item["side"], day, period, quantity)
            order = staged.market.submit(seat_id, item["side"], day, period, price, quantity,
                                         _charge=index == 0, market_type="auction")
            results.append({**self._order(order), "market_type": "auction"})
        self.market = staged.market
        self.commands.append({"type": "auction_submit", "seat_id": seat_id, "orders": deepcopy(orders)})
        return results

    def auction_cancel(self, seat_id: str, order_ids: list[int]) -> None:
        if not isinstance(order_ids, list) or not order_ids or any(
                self.market.orders.get(i) is None or self.market.orders[i].market_type != "auction"
                for i in order_ids):
            raise ValueError("select active auction declarations")
        self.cancel_period(seat_id, order_ids)
        self.commands[-1]["type"] = "auction_cancel"

    def auction_clear(self, day: date) -> list[dict]:
        from .auction import clear_market
        if not self.started or self.finished:
            raise ValueError("room is not trading")
        results = clear_market(self.market, day)
        self.commands.append({"type": "auction_clear", "delivery_day": day.isoformat()})
        return results

    def set_production_plan(self, seat_id: str, day: date, mode: str) -> None:
        if seat_id not in self.production or not self.started or self.finished:
            raise ValueError("factory plan is unavailable")
        if day < self.trading_day + timedelta(days=self.rules.earliest_delivery_offset_days) or day > self.month_end:
            raise ValueError("production plan must target D+2 through month end")
        if mode not in {"normal", "avoid_peak"}:
            raise ValueError("room supports normal or avoid-peak plans")
        self.production[seat_id].set_plan(day, mode)
        self.scenario.invalidate(day)
        self.commands.append({"type": "production_plan", "seat_id": seat_id,
                              "delivery_day": day.isoformat(), "mode": mode})

    def set_generation_plan(self, seat_id: str, day: date, available_fraction: float) -> None:
        if not self.started or self.finished or seat_id not in self.participants or self.participants[seat_id].kind != "generator":
            raise ValueError("generator plan is unavailable")
        if day < self.trading_day + timedelta(days=self.rules.earliest_delivery_offset_days) or day > self.month_end:
            raise ValueError("generator plan must target D+2 through month end")
        if not isfinite(available_fraction) or not 0 <= available_fraction <= 1:
            raise ValueError("available fraction must be 0-1")
        self.generation_plans[(seat_id, day)] = available_fraction
        self._generation_factors_cache.pop(day, None)
        self.scenario.invalidate(day)
        self.commands.append({"type": "generation_plan", "seat_id": seat_id,
                              "delivery_day": day.isoformat(),
                              "available_fraction": available_fraction})

    def curtail(self, seat_id: str, duration_points: int, fraction: float) -> None:
        if not self.started or self.finished:
            raise ValueError("factory control is unavailable")
        if seat_id in self.production:
            self.production[seat_id].curtail(self.trading_day, self.current_point,
                                             duration_points, fraction)
        elif self.participants[seat_id].kind == "vpp":
            affected = 0
            applied = []
            try:
                for client_id in self.participants[seat_id].client_ids:
                    model = self.production[client_id]
                    cap = model.profile["max_realtime_curtail_fraction"]
                    if cap <= 0:
                        continue
                    try:
                        model.curtail(self.trading_day, self.current_point,
                                      duration_points, min(fraction, cap))
                    except ValueError as error:
                        if "no adjustable machine" not in str(error):
                            raise
                    else:
                        applied.append(model)
                        affected += 1
            except ValueError:
                for model in applied:
                    model.curtailments.pop()
                raise
            if not affected:
                raise ValueError("no VPP customer can respond in this interval")
        else:
            raise ValueError("factory control is unavailable")
        self.scenario.invalidate(self.trading_day)
        self.commands.append({"type": "curtail", "seat_id": seat_id,
                              "duration_points": duration_points, "fraction": fraction})

    def _active_ai(self) -> set[str]:
        quotas = self.roster_settings["ai_daily_quota"]
        pools: dict[str, list[Participant]] = defaultdict(list)
        for row in self.roster:
            if row.claimable and not self.seats[row.id].is_human:
                key = row.archetype if row.kind in {"generator", "industrial"} else row.kind
                pools[key].append(row)
        active = set()
        for key, rows in pools.items():
            quota = quotas.get(key, quotas["industrial_per_sector"])
            ranked = sorted(rows, key=lambda row:
                            _rng(self.seed, self.trading_day, row.id, "activity").random() /
                            max(row.size_weight, .1)**.5)
            active.update(row.id for row in ranked[:quota])
        return active

    def _ai_quotes(self, row: Participant, side: str, day: date, period: int,
                   round_number: int, forecast: float, rng: Random) -> list[tuple[float, float]]:
        opposite = [order for order in self.market.orders.values()
                    if order.status == "open" and order.market_type == "continuous" and order.delivery_day == day
                    and order.period == period and order.side != side]
        depth = sum(order.remaining_mwh for order in opposite)
        best = (min(order.price for order in opposite) if side == "buy" else
                max(order.price for order in opposite)) if opposite else None
        climate = (.012 * (self.scenario.controls.load_factor - 1) -
                   .010 * (self.scenario.controls.solar_resource - 1))
        base = row.base_price + climate + rng.uniform(-.012, .012)
        if row.size == "大型":
            # A large participant conditions its bid on remaining exposure and
            # book depth, then splits volume across two price levels.
            if side == "buy":
                uncovered = max(0.0, forecast - self._position(row.id, day, period)) / forecast
                base += .010 + .022 * uncovered + (.008 if depth < forecast * .35 else 0)
            else:
                sold = max(0.0, -self.market.position_mwh(row.id, day, period)) / forecast
                base -= .010 + .014 * max(0.0, .65 - sold)
                if depth > forecast * .35:
                    base += .006
            target = min(forecast * (.18 if row.kind == "vpp" else .55),
                         row.size_weight * 1.1,
                         self.rules.max_hourly_gross_mwh * .6)
            return [(base + (.004 if side == "buy" else -.004), target * .6),
                    (base - (.006 if side == "buy" else -.006), target * .4)]
        if row.size == "中大型":
            target = min(forecast * .4, row.size_weight * .65)
            base += .004 if side == "buy" else -.004
        elif row.size == "中型":
            target = min(forecast * .3, row.size_weight * .4)
        else:
            # Small actors generally seek a fill at the visible best quote.
            target = min(forecast * .22, row.size_weight * .25)
            if best is not None and abs(best - base) < .035:
                base = best + (.001 if side == "buy" else -.001)
        if row.kind == "vpp":
            target = min(target, forecast * .18)
        base += round_number * (.006 if side == "buy" else -.006)
        return [(base, target)]

    def _ai_orders(self, round_number: int) -> int:
        day = self.earliest_delivery
        if day is None or not self.market.is_trading_day:
            return 0
        placed = 0
        active = self._active_ai()
        history = tuple(self.public_spot.get(self.trading_day.isoformat(), []))
        for period in range(self.rules.periods_per_day):
            arrivals = sorted(active, key=lambda key: _rng(self.seed, self.trading_day, period,
                              round_number, key, "arrival").random())
            for seat_id in arrivals:
                if ((period + _rng(seat_id, day, "hours").randrange(3)) % 3 != 0 or
                        (seat_id, day, period, round_number) in self.ai_ordered):
                    continue
                row = self.participants[seat_id]
                forecast = self._forecast(seat_id, day, period)
                side = ("sell" if 18 <= period <= 22 else "buy") if row.kind == "vpp" else row.side
                position = self._position(seat_id, day, period)
                desired = (forecast - position if side == "buy" else
                           forecast + position if row.kind == "generator" else
                           position - self._baseline(seat_id, day, period) + forecast * .25)
                rng = _rng(self.seed, seat_id, self.trading_day, "private_signal")
                signal = row.base_price + rng.uniform(-.012, .012)
                if history:
                    signal = .6 * signal + .4 * history[-1]
                obs = Observation(self.trading_day, day, period, position,
                    self.rules.max_monthly_actions - self.market.actions_used(seat_id),
                    history, signal, max(0., desired), self.rules.fusion_price_min,
                    self.rules.fusion_price_max, load_forecast_mwh=forecast,
                    book=visible_book(self.market, seat_id, day, period),
                    max_order_quantity_mwh=self.rules.max_order_quantity_mwh)
                policy = AdaptiveAgent(side, margin=.004 if row.size == "大型" else .012,
                                       fraction=.55 if row.size == "大型" else .25)
                evidence = self.decision_observation(seat_id, day, period) if self.record_decisions else {}
                evidence["ai_private_signal"] = {"expected_price": signal, "expected_uncovered_mwh": max(0., desired)}
                for intent in policy.decide(obs):
                    outcome = {"accepted": True}
                    try:
                        if intent.action == "cancel":
                            self.market.cancel(seat_id, intent.order_id)
                        elif intent.action == "submit":
                            self._validate_position(seat_id, intent.side, day, period, intent.quantity_mwh)
                            order = self.market.submit(seat_id, intent.side, day, period,
                                                       intent.price, intent.quantity_mwh)
                            outcome["order_id"] = order.id
                            placed += 1
                        elif intent.action != "wait":
                            raise ValueError("unknown policy action")
                    except MarketError as error:
                        outcome = {"accepted": False, "reason_code": str(error)}
                    outcome["market_event_index_after"] = len(self.market.events)
                    self.trace(seat_id, "ai", "quote_decision", evidence, asdict(intent), outcome,
                               {"policy_id": "adaptive-observation-v2", "policy_type": "deterministic_heuristic"})
                self.ai_ordered.add((seat_id, day, period, round_number))
        return placed

    def ai_round(self) -> int:
        if not self.started or self.finished:
            raise ValueError("room is not trading")
        self._require_open()
        if self.last_ai_point == self.current_point:
            raise ValueError("advance the clock before another AI round")
        self.last_ai_point = self.current_point
        self.ai_rounds_today += 1
        self.commands.append({"type": "ai_round"})
        return self._ai_orders(self.ai_rounds_today)

    def _actual(self, seat_id: str, day: date) -> list[float]:
        points = self.rules.periods_per_day * self.rules.points_per_period
        row = self.participants[seat_id]
        if seat_id in self.production:
            model = self.production[seat_id]
            zone = model.profile["zone"]
            return [round(value * self.scenario.grid_at(day, point)["served_fraction_by_zone"][zone], 6)
                    for point, value in enumerate(model.actual_points(day))]
        if row.kind in {"retailer", "vpp"}:
            client_loads = [(self.production[client].profile["zone"],
                             self.production[client].actual_points(day))
                            for client in row.client_ids]
            return [round(sum(values[point] * self.scenario.grid_at(day, point)
                              ["served_fraction_by_zone"][zone]
                              for zone, values in client_loads), 6)
                    for point in range(points)]
        unit = row.archetype + "_mw"
        share = self._generation_share(row, day)
        return [round(-self.scenario.grid_at(day, point)["metered_generation"][unit] *
                      share / self.rules.points_per_period, 6) for point in range(points)]

    def evaluation(self, seat_id: str) -> dict:
        rows = self.settlements[seat_id]
        subject = self.participants[seat_id]
        clients = ([seat_id] if seat_id in self.production else
                   list(subject.client_ids) if subject.kind in {"retailer", "vpp"} else [])
        lost_output_value = 0.
        unserved_mwh = 0.
        for row in rows:
            for client in clients:
                model = self.production[client]
                gross = sum(model.actual_breakdown(row.delivery_day)["gross_mwh"])
                full = sum(model.actual_breakdown(row.delivery_day, apply_curtail=False)["gross_mwh"])
                unserved = max(0., sum(model.actual_points(row.delivery_day)) - sum(self._actual(client, row.delivery_day)))
                unserved_mwh += unserved
                lost_output_value += (max(0., full - gross) + unserved) * model.profile["output_value_yuan_per_mwh"]
        cost = sum(row.total_yuan for row in rows)
        return {"settled_energy_yuan": round(cost, 2),
                "absolute_imbalance_mwh": round(sum(row.over_contract_exposure_mwh + row.under_contract_exposure_mwh for row in rows), 6),
                "unserved_mwh": round(unserved_mwh, 6),
                "lost_output_proxy_yuan": round(lost_output_value, 2),
                "energy_plus_output_loss_yuan": round(cost + lost_output_value, 2) if clients else None,
                "note": "Synthetic production-loss proxy; compare like subjects, not a cross-role profit ranking."}

    def _settle(self, day: date, prices: list[float]) -> None:
        for seat_id in self.seats:
            if self.participants[seat_id].kind == "retail_customer":
                continue
            base = [self._baseline(seat_id, day, period)
                    for period in range(self.rules.periods_per_day)]
            subject = self.participants[seat_id]
            if self.spot_rules:
                kind = ("exempt_generator" if subject.archetype == "hydro" else "generator"
                        if subject.kind == "generator" else "user")
                policy = V6VolumeDifferenceSettlement(self.spot_rules, kind)
            else:
                policy = self.settlement_policy
            self.settlements[seat_id].append(policy.settle(
                self.market, seat_id, day, prices, self._actual(seat_id, day),
                base_contract_mwh=base,
                base_contract_price=self.rules.initial_user_contract_price,
                with_point_rows=self.seats[seat_id].is_human))

    def _tick(self) -> None:
        day = self.trading_day
        prices = self.scenario.prices(day)
        self.public_spot.setdefault(day.isoformat(), []).append(prices[self.current_point])
        self.current_point += 1
        if self.current_point < len(prices):
            interval = self.rules.points_per_period * 2
            if (self.current_point == 10 * self.rules.points_per_period + 1 or
                    self.current_point % interval == 0) and self.last_ai_point != self.current_point:
                self.last_ai_point = self.current_point
                self.ai_rounds_today += 1
                self._ai_orders(self.ai_rounds_today)
            return
        self._settle(day, prices)
        if day >= self.month_end:
            self.market.expire_open_orders()
            self.finished = True
            return
        self.market.advance_to(day + timedelta(days=1))
        self.ai_rounds_today = 0
        self._open_day()

    def advance_tick(self) -> None:
        if not self.started or self.finished:
            raise ValueError("room is not trading")
        self._tick()
        self.commands.append({"type": "tick"})
        self.sync_clock()

    def advance_day(self) -> None:
        if not self.started or self.finished:
            raise ValueError("room is not trading")
        today = self.trading_day
        while not self.finished and self.trading_day == today:
            self._tick()
        self.commands.append({"type": "advance"})
        self.sync_clock()

    @staticmethod
    def _order(order) -> dict:
        return {"id": order.id, "seat_id": order.agent_id, "side": order.side,
                "delivery_day": order.delivery_day.isoformat(), "period": order.period,
                "submitted_day": order.submitted_day.isoformat(),
                "price": order.price, "quantity_mwh": order.quantity_mwh,
                "remaining_mwh": order.remaining_mwh, "status": order.status,
                "market_type": order.market_type}

    def _public(self) -> dict:
        return {"rules_version": self.rules.version,
                "spot_rules_version": self.spot_rules.get("version") if self.spot_rules else None,
                "spot_settlement_mode": self.spot_rules.get("settlement", {}).get("initial_mode") if self.spot_rules else None,
                "month_preset": self.month_preset,
                "roster_summary": self.roster_summary,
                "start_day": self.start_day.isoformat(),
                "trading_day": self.trading_day.isoformat(),
                "month_end": self.month_end.isoformat(),
                "earliest_delivery": self.earliest_delivery.isoformat() if self.earliest_delivery else None,
                "started": self.started, "finished": self.finished,
                "clock": self.clock.snapshot(),
                "current_point": self.current_point,
                "points_per_day": self.rules.periods_per_day * self.rules.points_per_period,
                "points_per_period": self.rules.points_per_period,
                "market_open_time": "10:00",
                "market_event_index": len(self.market.events),
                "ai_rounds_remaining": max(0, self.rules.periods_per_day * self.rules.points_per_period - self.current_point - (self.last_ai_point == self.current_point)),
                "seats": [{"id": seat.id, "name": seat.name, "side": seat.side,
                           "archetype": seat.archetype, "kind": seat.kind,
                           "zone": seat.zone, "size": seat.size,
                           "retailer_id": seat.retailer_id,
                           "client_count": seat.client_count,
                           "claimable": seat.claimable,
                           "controller": seat.human_name or "AI",
                           "available": seat.claimable and not seat.is_human}
                          for seat in self.seats.values()],
                "book": [self._order(order) for order in self.market.orders.values()
                         if order.status == "open" and order.market_type == "continuous"],
                "recent_trades": [{**asdict(trade), "delivery_day": trade.delivery_day.isoformat()}
                                  for trade in self.market.trades[-50:]],
                "latest_spot": ({"day": max(self.public_spot),
                                  "prices": self.public_spot[max(self.public_spot)]}
                                 if self.public_spot else None),
                "latest_grid": (self.scenario.grid_at(self.trading_day, self.current_point - 1)
                                if self.started and self.current_point > 0 else None)}

    def snapshot(self, token: str, target_day: date | None = None) -> dict:
        is_host, seat_id = self.authenticate(token)
        if target_day and (not self.earliest_delivery or
                           not self.earliest_delivery <= target_day <= self.month_end):
            raise ValueError("delivery day is outside the open trading window")
        payload = self._public()
        payload["viewer"] = {"host": is_host, "seat_id": seat_id}
        payload["query_data"] = self._query_data(None if is_host else seat_id)
        if is_host:
            volumes: dict[str, float] = defaultdict(float)
            for trade in self.market.trades:
                volumes[trade.buyer_id] += trade.quantity_mwh
                volumes[trade.seller_id] += trade.quantity_mwh
            visible = {key for key, seat in self.seats.items() if seat.is_human}
            visible.update(sorted(volumes, key=lambda key: (-volumes[key], key))[:20])
            payload["host_summary"] = [
                {"seat_id": key, "controller": seat.human_name or "AI",
                 "actions_used": self.market.actions_used(key),
                 "traded_mwh": round(volumes[key], 3),
                 "settled_energy_yuan": round(sum(row.total_yuan for row in self.settlements[key]), 2)}
                for key, seat in self.seats.items() if key in visible]
        else:
            seat = self.seats[seat_id]
            model = self.production.get(seat_id)
            target = target_day or self.earliest_delivery
            telemetry = model.telemetry(self.trading_day, self.current_point) if model and self.started else None
            if telemetry and telemetry["visible_points"]:
                visible = telemetry["visible_points"]
                delivered = self._actual(seat_id, self.trading_day)[:visible]
                requested = model.actual_points(self.trading_day)[:visible]
                unserved = max(0.0, sum(requested) - sum(delivered))
                telemetry["observed_energy_mwh"] = round(sum(delivered), 3)
                telemetry["observed_gross_mwh"] = round(telemetry["observed_gross_mwh"] - unserved, 3)
                telemetry["observed_unserved_grid_mwh"] = round(unserved, 3)
                telemetry["last_observed_mwh"] = delivered[-1]
            payload["own"] = {
                "seat_id": seat_id, "name": seat.human_name, "side": seat.side,
                "kind": seat.kind, "size": seat.size, "zone": seat.zone,
                "size_weight": self.participants[seat_id].size_weight,
                "generation_available_fraction": (self.generation_plans.get((seat_id, target), 1.0)
                                                  if seat.kind == "generator" and target else None),
                "generation_share": (self._generation_share(self.participants[seat_id], target)
                                     if seat.kind == "generator" and target else None),
                "portfolio_clients": ([{"id": key, "name": self.seats[key].name}
                                       for key in self.participants[seat_id].client_ids]
                                      if seat.kind in {"retailer", "vpp"} else []),
                "vpp_control_fraction": (max((self.production[key].profile
                                               ["max_realtime_curtail_fraction"]
                                               for key in self.participants[seat_id].client_ids), default=0)
                                         if seat.kind == "vpp" else 0),
                "telemetry_mode": seat.telemetry_mode,
                "actions_used": self.market.actions_used(seat_id),
                "actions_remaining": self.rules.max_monthly_actions - self.market.actions_used(seat_id),
                "orders": [self._order(order) for order in self.market.orders.values()
                           if order.agent_id == seat_id],
                "positions_mwh": ([round(self._position(seat_id, target, period), 3)
                                   for period in range(self.rules.periods_per_day)] if target else []),
                "forecast_mwh": ([self._forecast(seat_id, target, period)
                                  for period in range(self.rules.periods_per_day)] if target else []),
                "available_buy_mwh": ([floor(max(0.0,
                    self._forecast(seat_id, target, period) *
                    self.rules.max_user_contract_to_forecast_ratio -
                    self._position(seat_id, target, period) -
                    sum(order.remaining_mwh for order in self.market.orders_for(target, period)
                        if order.agent_id == seat_id and order.status == "open"
                        and order.delivery_day == target and order.period == period
                        and order.side == "buy")) * 1000 + 1e-9) / 1000
                    if seat.side in {"buy", "both"} else 0.0
                    for period in range(self.rules.periods_per_day)] if target else []),
                "available_sell_mwh": ([floor(max(0.0,
                    self._position(seat_id, target, period) -
                    (-self._forecast(seat_id, target, period) *
                     self.rules.max_user_contract_to_forecast_ratio
                     if seat.side == "sell" else
                     self._baseline(seat_id, target, period) -
                     self._forecast(seat_id, target, period) * .25) -
                    sum(order.remaining_mwh for order in self.market.orders_for(target, period)
                        if order.agent_id == seat_id and order.status == "open"
                        and order.delivery_day == target and order.period == period
                        and order.side == "sell")) * 1000 + 1e-9) / 1000
                    if seat.side in {"sell", "both"} else 0.0
                    for period in range(self.rules.periods_per_day)] if target else []),
                "production": model.summary(target) if model and target else None,
                "telemetry": telemetry,
                "settlements": [{key: value for key, value in
                                 {**asdict(row), "delivery_day": row.delivery_day.isoformat()}.items()
                                 if key != "point_rows"}
                                for row in self.settlements[seat_id]],
                "total_yuan": round(sum(row.total_yuan for row in self.settlements[seat_id]), 2),
                "training_evaluation": self.evaluation(seat_id),
                "latest_point_rows": (list(self.settlements[seat_id][-1].point_rows)
                                      if self.settlements[seat_id] else []),
            }
        if seat_id:
            observed = {key: payload[key] for key in ("trading_day", "current_point", "market_event_index", "viewer", "book", "recent_trades", "latest_spot", "latest_grid", "own", "query_data")}
            raw = json.dumps(observed, sort_keys=True, ensure_ascii=False, allow_nan=False).encode()
            version = sha256(raw).hexdigest()
            self.observed_snapshots[version] = (seat_id, zlib.compress(raw))
            self.observed_snapshots.move_to_end(version)
            while len(self.observed_snapshots) > 128:
                self.observed_snapshots.popitem(last=False)
            payload["observation_version"] = version
        return payload

    def client_observation(self, seat_id: str, version: object, server_observation: dict) -> dict:
        result = dict(server_observation)
        stored = self.observed_snapshots.get(version) if isinstance(version, str) else None
        if stored and stored[0] == seat_id:
            result["client_snapshot"] = json.loads(zlib.decompress(stored[1]))
            result["observation_version"] = version
            result["visibility"] = "client_referenced_server_snapshot"
        else:
            result["visibility"] = "server_reconstructed_client_snapshot_unavailable"
        # Client echoes a version it received; this does not prove a human read it.
        return result

    def _query_data(self, seat_id: str | None) -> dict:
        """Read-only monthly queries, with the same publication boundary as ticks.

        Scenario has no day-ahead clearing model. Its independent, seeded forecast
        is explicitly labelled and never reads future realized prices or loads.
        Prices in spot arrays retain the engine's yuan/kWh convention.
        """
        own_trades = [trade for trade in self.market.trades
                      if seat_id and seat_id in (trade.buyer_id, trade.seller_id)]
        quantities: dict[tuple[date, int], float] = defaultdict(float)
        values: dict[tuple[date, int], float] = defaultdict(float)
        for trade in own_trades:
            key = (trade.delivery_day, trade.period)
            signed = trade.quantity_mwh if trade.buyer_id == seat_id else -trade.quantity_mwh
            quantities[key] += signed
            values[key] += signed * trade.price * 1000
        contracts = []
        if seat_id:
            day = self.start_day
            while day <= self.month_end:
                for period in range(self.rules.periods_per_day):
                    key = (day, period)
                    base = self._baseline(seat_id, day, period)
                    quantity = base + quantities[key]
                    value = base * self.rules.initial_user_contract_price * 1000 + values[key]
                    contracts.append({"delivery_day": day.isoformat(), "period": period,
                                      "quantity_mwh": round(quantity, 6),
                                      "price_yuan_per_mwh": (round(value / quantity, 6)
                                                             if abs(quantity) > 1e-9 else None),
                                      "contract_value_yuan": round(value, 6)})
                day += timedelta(days=1)
        day_ahead = []
        if self.started:
            day = self.start_day + timedelta(days=1)
            last_published = min(self.trading_day + timedelta(days=1), self.month_end)
            points = self.rules.periods_per_day * self.rules.points_per_period
            while day <= last_published:
                rng = _rng(self.seed, day.isoformat(), "day-ahead-forecast-v1")
                centre = self.rules.initial_user_contract_price
                prices = [round(min(self.rules.spot_price_max, max(self.rules.spot_price_min,
                    centre + .035 * sin(2 * pi * (point * 24 / points - 16) / 24)
                    + rng.uniform(-.015, .015))), 4) for point in range(points)]
                day_ahead.append({"day": day.isoformat(), "prices": prices,
                                  "forecast": True, "source": "seeded_forecast_v1",
                                  "published_day": (day - timedelta(days=1)).isoformat(),
                                  "price_unit": "yuan/kWh"})
                day += timedelta(days=1)
        return {"contracts": contracts,
                "trades": [{**asdict(trade), "delivery_day": trade.delivery_day.isoformat(),
                            "market_type": getattr(self.market.orders.get(trade.buy_order_id),
                                                   "market_type", "unknown")}
                           for trade in own_trades],
                "realtime": [{"day": day, "prices": list(prices), "price_unit": "yuan/kWh"}
                             for day, prices in sorted(self.public_spot.items())],
                "day_ahead": day_ahead,
                "settlements": [{**asdict(row), "delivery_day": row.delivery_day.isoformat()}
                                for row in self.settlements.get(seat_id, [])]}

    def export(self, token: str) -> dict:
        is_host, _ = self.authenticate(token)
        if not is_host:
            raise PermissionError("only the organizer can export the full room")
        return {"rules": asdict(self.rules), "spot_rules": self.spot_rules,
                "start_day": self.start_day.isoformat(),
                "month_preset": self.month_preset,
                "roster_summary": self.roster_summary,
                "seed": self.seed, "commands": [{key: value for key, value in command.items()
                                                  if key not in {"token_digest", "name"}}
                                                 for command in self.commands],
                "events": list(self.market.events),
                "public_spot": self.public_spot,
                "settlements": {seat_id: [{**asdict(row), "delivery_day": row.delivery_day.isoformat()}
                                         for row in rows]
                                for seat_id, rows in self.settlements.items()}}
