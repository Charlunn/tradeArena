"""Shared, replayable training room for human and AI market participants."""

from dataclasses import asdict, dataclass, replace
from collections import defaultdict, OrderedDict
from copy import copy, deepcopy
from datetime import date, timedelta
from hashlib import sha256
from hmac import compare_digest
from itertools import count
from math import floor, isfinite, sin, pi, fsum
from decimal import Decimal, ROUND_HALF_UP
from random import Random
import json
import zlib
from typing import Mapping

from .agents import AdaptiveAgent, Observation, visible_book
from .config import MarketRules
from .contract_book import SyntheticContractBook
from .core import Market, MarketError
from .physical_world import PhysicalWorld, NODES
from .generation import fleet_config
from .presets import month_preset, scenario_controls as preset_controls
from .monthly import MonthlyLevers
from .production import ProductionModel, profiles
from .roster import Participant, make_roster, roster_config, roster_snapshot, roster_summary
from .settlement import IllustrativeTwoSettlement, V6VolumeDifferenceSettlement, SettlementResult, volume_difference_point
from .spot_rules import load_spot_rules_for_date
from .decision_data import new_record
from .training_clock import TrainingClock
from .compact_records import CompactSequence, PackedValue, plain_records
from .baseline_attention import PROTOCOL as BASELINE_ATTENTION_PROTOCOL, attention_point, round_at_point


def token_hash(token: str) -> str:
    return sha256(token.encode("utf-8")).hexdigest()


def _money(value):
    """Declared report policy: fsum raw floats, decimal half-up to cents."""
    return float(Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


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



class _CommittedScenario:
    """Compatibility reads of one authority; never generates an economic path."""
    def __init__(self, physical):
        from types import SimpleNamespace
        self.physical = physical
        self.controls = SimpleNamespace(**physical.controls)
        self.generation_config = physical.fleet
    def prices(self, day):
        return [r["user_price_yuan_per_mwh"] / 1000 for r in self.physical.day_rows(day)]
    def invalidate(self, day):
        # Future plans affect only subsequent proposals; committed rows are immutable.
        return None
    def grid_at(self, day, point):
        rows = self.physical.day_rows(day)
        if point < 0 or point >= len(rows): return None
        row = rows[point]
        generation = defaultdict(float)
        for key,mw in row["asset_generation_mw"].items():
            asset = self.physical.assets[key]
            if asset["kind"] != "external": generation[asset["kind"] + "_mw"] += mw
        return {"served_fraction_by_zone":dict(row["served_fraction_by_zone"]),
                "metered_generation":dict(generation),"generation":dict(generation),
                "prices_yuan_per_mwh":dict(row["prices_yuan_per_mwh"]),
                "flows_mw":dict(row["flows_mw"]), "angles_rad":dict(row["angles_rad"]),
                "imports_mw":row["asset_generation_mw"]["physical_import"],
                "unmet_balance_mw":sum(row["unserved_mw"].values()),
                "unserved_by_zone_mw":dict(row["unserved_mw"]),
                "demand_by_zone_mw":dict(row["requested_mw"]),
                "west_to_central_mw":row["flows_mw"]["west-central"],
                "east_to_central_mw":-row["flows_mw"]["central-east"],
                "west_central_capacity_mw":row["lines"][0]["capacity_mw"],
                "east_central_capacity_mw":row["lines"][1]["capacity_mw"],
                "congestion":any(abs(row["flows_mw"][l["id"]]) >= l["capacity_mw"]-1e-7 for l in row["lines"]),
                "surplus_by_zone_mw":dict(row["dump_mw"])}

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
                 clock_options: Mapping | None = None,
                 training_end_day: date | None = None,
                 horizon_days: int | None = None,
                 physical_options: Mapping | None = None):
        if not 0 <= seed <= 2**32 - 1:
            raise ValueError("seed must fit in 32 bits")
        if rules.periods_per_day != 24 or rules.points_per_period != 4:
            raise ValueError("shared physical training requires 24 hours and 96 quarter-hour intervals")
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
        if type(scale) not in (int,float) or not isfinite(scale) or not 0 < scale <= 100:
            raise ValueError("invalid network and generation scale")
        quantity_multiplier = self.roster_settings.get("physical_quantity_multiplier", 1.)
        if (type(quantity_multiplier) not in (int, float) or not isfinite(quantity_multiplier)
                or not 1 <= quantity_multiplier <= 100):
            raise ValueError("physical quantity multiplier must be finite and between 1 and 100")
        applied_multiplier = self.roster_settings.get("physical_quantity_multiplier_applied")
        fresh_quantity_scale = applied_multiplier is None
        if applied_multiplier is not None and applied_multiplier != quantity_multiplier:
            raise ValueError("saved physical quantity multiplier cannot be changed")
        if quantity_multiplier != 1:
            if fresh_quantity_scale and (profile_snapshots is not None or generation_snapshot is not None
                                         or self.roster_settings.get("quantity_limits_scaled")):
                raise ValueError("scaled physical quantities require fresh inputs or matching saved metadata")
            if not fresh_quantity_scale and (profile_snapshots is None or generation_snapshot is None):
                raise ValueError("scaled restore requires complete absolute physical snapshots")
            self.roster_settings["physical_quantity_multiplier_applied"] = quantity_multiplier
        resolved_physical_options = dict(physical_options or {})
        if {'data_center_cooling','npc_forecast_evidence'} & resolved_physical_options.keys():
            resolved_physical_options = deepcopy(resolved_physical_options)
        if resolved_physical_options.get("weather_forecast_protocol") not in (None,"immutable-weather-v1"):
            raise ValueError("unsupported weather forecast protocol")
        attention_protocol = resolved_physical_options.get("npc_attention_protocol")
        execution_protocol = resolved_physical_options.get("npc_execution_protocol")
        if attention_protocol not in (None, BASELINE_ATTENTION_PROTOCOL):
            raise ValueError("unsupported NPC attention protocol")
        if execution_protocol not in (None, "visible-book-v1"):
            raise ValueError("unsupported NPC execution protocol")
        enterprise_policy = resolved_physical_options.get("npc_policy") == "enterprise-reconstruction-v1"
        if attention_protocol is not None and enterprise_policy:
            raise ValueError("baseline attention protocol is incompatible with enterprise NPC policy")
        if execution_protocol is not None and not enterprise_policy:
            raise ValueError("visible-book execution protocol requires enterprise NPC policy")
        quantity_scale = max(1., scale / 20.) * quantity_multiplier
        # Saved rules already contain absolute limits. Mark the frozen settings
        # so archive reload/practice cloning cannot apply the scale twice.
        if not self.roster_settings.get("quantity_limits_scaled", False):
            rules = replace(rules, max_order_quantity_mwh=rules.max_order_quantity_mwh*quantity_scale,
                            max_hourly_gross_mwh=rules.max_hourly_gross_mwh*quantity_scale)
            self.rules = rules
            self.roster_settings["quantity_limits_scaled"] = True

        if type(scale) not in (int,float) or not isfinite(scale) or not 0 < scale <= 100:
            raise ValueError("invalid network and generation scale")
        self.scenario_controls.setdefault("west_central_capacity_mw", 4.0 * scale)
        self.scenario_controls.setdefault("east_central_capacity_mw", 8.0 * scale)
        if quantity_multiplier != 1 and fresh_quantity_scale:
            line_inputs = {key: self.scenario_controls[key] for key in
                           ("west_central_capacity_mw", "east_central_capacity_mw")}
            if "west_east_capacity_mw" in resolved_physical_options:
                line_inputs["west_east_capacity_mw"] = resolved_physical_options["west_east_capacity_mw"]
            if any(type(value) not in (int, float) or not isfinite(value) or not 0 <= value <= 1000
                   for value in line_inputs.values()):
                raise ValueError("invalid unscaled line capacity")
            for key in ("west_central_capacity_mw", "east_central_capacity_mw"):
                self.scenario_controls[key] *= quantity_multiplier
            if "west_east_capacity_mw" in resolved_physical_options:
                resolved_physical_options["west_east_capacity_mw"] *= quantity_multiplier
        levers = {key:value for key,value in self.scenario_controls.items()
                  if key not in {"west_central_capacity_mw","east_central_capacity_mw","onsite_pv_capacity_mw","waste_heat_capacity_mw"}}
        MonthlyLevers.from_dict(levers)
        for key in ("west_central_capacity_mw","east_central_capacity_mw"):
            value = self.scenario_controls[key]
            if type(value) not in (int,float) or not isfinite(value) or not 0 <= value <= 1000 * quantity_multiplier:
                raise ValueError("line capacities exceed the declared synthetic quantity scale")
        self.month_preset = month_preset_snapshot or month_preset(start_day)
        initial_month_end = date(start_day.year + (start_day.month == 12),
                              start_day.month % 12 + 1, 1) - timedelta(days=1)
        if horizon_days is not None and (type(horizon_days) is not int or not 1 <= horizon_days <= 31):
            raise ValueError("horizon_days must be 1 through 31 delivery days")
        if training_end_day is not None and not isinstance(training_end_day, date):
            raise ValueError("invalid training end day")
        self.horizon_days = horizon_days
        self.training_end_day = training_end_day or (start_day + timedelta(days=rules.earliest_delivery_offset_days + horizon_days - 1) if horizon_days else initial_month_end)
        if not start_day <= self.training_end_day <= start_day + timedelta(days=366):
            raise ValueError("training end must be within 366 days of the start")
        self.physical_options = resolved_physical_options
        self.npc_enabled = self.physical_options.get("npc_enabled", True)
        if type(self.npc_enabled) is not bool:
            raise ValueError("npc_enabled must be boolean")
        self.market = Market(rules, start_day)
        self.roster = make_roster(roster_saved)
        self.participants = {row.id: row for row in self.roster}
        if quantity_multiplier != 1 and not fresh_quantity_scale:
            if set(profile_snapshots) != {row.id for row in self.roster if row.profile_id}:
                raise ValueError("scaled restore requires every owned factory snapshot")
            required_profiles = profiles()
            for row in self.roster:
                if not row.profile_id:
                    continue
                snapshot = profile_snapshots[row.id]
                if not isinstance(snapshot, dict) or not set(required_profiles[row.profile_id]) <= set(snapshot):
                    raise ValueError("scaled restore requires complete nonempty factory profiles")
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
        for profile in catalog.values():
            for key in ("rated_mw", "onsite_pv_mw", "waste_heat_mw"):
                if key in profile: profile[key] *= quantity_scale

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
                        generation_snapshot[kind][key] = value * scale * quantity_multiplier
        if self.physical_options.get("scenario") == "light_load":
            for model in self.production.values(): model.load_factor *= 480 / 1680
        self.generation_snapshot = generation_snapshot
        self.physical = PhysicalWorld(seed, start_day, self.roster, self.production,
                                      generation_snapshot, self.scenario_controls, scale, self.physical_options,
                                      (rules.spot_price_min*1000, rules.spot_price_max*1000),
                                      quantity_multiplier=quantity_multiplier,
                                      training_points=((self.training_end_day-self.start_day).days+1)*96)
        if self.physical.cooling:
            from .compact_records import immutable_record
            frozen=immutable_record(self.physical_options['data_center_cooling'])
            self.physical_options['data_center_cooling']=frozen
            self.physical.options['data_center_cooling']=frozen
        from .forecast_evidence import validate as validate_forecast_evidence
        validate_forecast_evidence(self)
        if self.physical_options.get("npc_forecast_evidence") is not None:
            from .compact_records import immutable_record
            self.physical_options["npc_forecast_evidence"] = immutable_record(self.physical_options["npc_forecast_evidence"])
        # Ownership metadata does not create assets or consolidate settlement.
        from .generation_portfolio import validate_portfolios, build_training_portfolios
        if (self.physical_options.get("synthetic_mixed_generation") is True
                and "generation_portfolios" not in self.physical_options):
            self.physical_options["generation_portfolios"] = build_training_portfolios(
                self.participants, self.physical.assets, seed)
        self.generation_portfolios = validate_portfolios(
            self.physical_options.get("generation_portfolios", []),
            self.participants, self.physical.assets)
        if "retail_contract" in self.physical_options:
            from .retail_contracts import terms
            terms(self.physical_options["retail_contract"])
        self.scenario = _CommittedScenario(self.physical)
        self.interval_ledger = []
        self._contract_slots = {}
        self._contract_index_revision = -1
        self.opening_contract_counterparty = "opening_contract_external"
        self._opening_contract_cache = {}
        self._contract_book = None
        self.finalized_months = {}
        self._final_settlements = {}
        self.settlement_adjustments = {}
        self.monthly_adjustment_ledger = []
        self.settlement_policy = IllustrativeTwoSettlement()
        self.settlements: dict[str, CompactSequence] = {key: CompactSequence() for key in self.seats}
        self.public_spot: dict[str, list[float]] = {}
        self.day_ahead_results: dict[str, dict] = {}
        self.commands: list[dict] = []
        self.ai_ordered: set[tuple[str, date, int, int]] = set()
        self.current_point = 0
        self.ai_rounds_today = 0
        self.npc_arrival_cursor = 0
        self.request_receipts = {}
        self.started = False
        self.finished = False
        self.room_id: str | None = None
        self.record_decisions = False
        self.pending_decisions: list[dict] = []
        self.clock = TrainingClock.from_options(clock_options)
        from .preseason import initialize as initialize_preseason
        initialize_preseason(self)

    def sync_clock(self) -> None:
        """Align the operational clock with the replayable economic cursor."""
        if self.finished:
            self.clock.sync("review", 20)
        elif not self.started:
            self.clock.sync("waiting", 0)
        elif self.current_point < 10 * self.rules.points_per_period:
            self.clock.sync("preparation", 0)
        elif self.current_point >= 10 * self.rules.points_per_period + 20:
            self.clock.sync("delivery", 20)
        else:
            step = max(0, min(20, self.current_point - 10 * self.rules.points_per_period))
            self.clock.sync("trading", step)

    def clock_cursor(self) -> dict:
        cursor = {"trading_day": self.trading_day.isoformat(),
                "is_trading_day": not self.rules.trading_weekdays_only or self.trading_day.weekday() < 5,
                "current_point": self.current_point, "started": self.started,
                "finished": self.finished}
        if self.uses_enterprise_arrivals:
            cursor["arrival_microseconds"] = self.npc_arrival_cursor
        return cursor

    @property
    def uses_enterprise_arrivals(self) -> bool:
        return (self.physical_options.get("npc_policy") == "enterprise-reconstruction-v1" and
                self.physical_options.get("npc_arrivals") is True)

    @property
    def uses_staggered_baseline(self) -> bool:
        return self.physical_options.get("npc_attention_protocol") == BASELINE_ATTENTION_PROTOCOL

    def advance_arrivals(self, target: int, before_tie: str | None = None) -> int:
        """Journal one externally admitted frontier, not its internal NPC events."""
        if not self.uses_enterprise_arrivals or not self.started or self.finished:
            raise ValueError("enterprise arrival scheduling is not active")
        if type(target) is not int or target < self.npc_arrival_cursor:
            raise ValueError("arrival frontier cannot move backwards")
        if target == self.npc_arrival_cursor and self.npc_arrival_queue._sealed_through >= target:
            return 0
        from .npc_arrival_adapter import drain
        placed = drain(self, target, before_tie)
        command = {"type": "arrivals", "target": target}
        if before_tie is not None:
            command["before_tie"] = before_tie
        self.commands.append(command)
        return placed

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
        return {"trading_day": self.trading_day.isoformat(),
                "is_trading_day": not self.rules.trading_weekdays_only or self.trading_day.weekday() < 5, "point": self.current_point,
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
    def month_end(self) -> date:
        """Current trading-month delivery ceiling, capped by the training end."""
        day = self.trading_day
        last = date(day.year + (day.month == 12), day.month % 12 + 1, 1) - timedelta(days=1)
        return min(last, self.training_end_day)

    @property
    def financial_finalized(self) -> bool:
        return self.finished and self.training_end_day.strftime("%Y-%m") in self.finalized_months

    def _month_finalized(self, day) -> bool:
        return day.strftime("%Y-%m") in self.finalized_months

    @property
    def earliest_delivery(self) -> date | None:
        day = self.trading_day + timedelta(days=self.rules.earliest_delivery_offset_days)
        return day if day <= self.month_end else None

    def authenticate(self, token: str, unit_id: str | None = None, *, require_unit: bool = False) -> tuple[bool, str | None]:
        digest = token_hash(token)
        if compare_digest(digest, self.host_digest) or digest in self.additional_host_digests:
            return True, None
        owned = tuple(seat.id for seat in self.seats.values()
                      if seat.token_digest and compare_digest(digest, seat.token_digest))
        if not owned:
            raise PermissionError("invalid room access token")
        if len(owned) > 1:
            if require_unit and unit_id is None:
                raise PermissionError("请明确选择本次操作的交易单元")
            portfolio = next((row for row in self.generation_portfolios.values()
                              if set(row.unit_ids) == set(owned)), None)
            if portfolio is None:
                raise PermissionError("ambiguous room subject ownership")
            owned = portfolio.unit_ids
        if unit_id is not None and unit_id not in owned:
            raise PermissionError("本账号无权操作此交易单元")
        return False, unit_id if unit_id is not None else owned[0]

    def assign_generation_portfolio(self, portfolio_id: str, name: str,
                                    token_digest: str, telemetry_mode: str = "delayed") -> None:
        """Claim every independent unit together on an unpublished candidate.

        Callers must persist the candidate and account assignment before exposing
        it. These checks prevent partial in-memory claims on ordinary rejection;
        this method alone is not a cross-file persistence transaction.
        """
        portfolio = self.generation_portfolios.get(portfolio_id)
        if portfolio is None:
            raise ValueError("未知发电企业组合")
        if self.started or (self.preseason["enabled"] and self.preseason["phase"] != "preparation"):
            raise ValueError("集中竞价开始或正式开赛后不能更换主体")
        if not isinstance(name, str) or not 1 <= len(name.strip()) <= 30:
            raise ValueError("participant name must be 1-30 characters")
        if telemetry_mode not in {"iot", "delayed"}:
            raise ValueError("unknown telemetry mode")
        if not isinstance(token_digest, str) or len(token_digest) != 64 or any(
                char not in "0123456789abcdef" for char in token_digest):
            raise ValueError("invalid portfolio token digest")
        if any(seat.token_digest == token_digest for seat in self.seats.values()):
            raise ValueError("此账号已有主体")
        if any(not self.seats[unit].claimable or self.seats[unit].is_human
               for unit in portfolio.unit_ids):
            raise ValueError("发电企业组合中已有被占用的交易单元")
        for unit in portfolio.unit_ids:
            self.assign_seat(unit, name, token_digest, telemetry_mode)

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
        if self.started or (self.preseason["enabled"] and self.preseason["phase"] != "preparation"):
            raise ValueError("集中竞价开始或正式开赛后不能更换主体")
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
        if self.preseason["enabled"] and self.preseason["phase"] != "cleared":
            raise ValueError("请先完成集中竞价，允许零申报出清后进入融合")
        if self.started:
            raise ValueError("room has already started")
        self.started = True
        self.commands.append({"type": "start"})
        self._open_day()
        self.clock.begin("preparation" if self.current_point < 40 else "trading")
        self.sync_clock()

    def _open_day(self) -> None:
        # Publish only realized intervals before the daily preparation barrier.
        from .day_ahead import clear_day
        self.day_ahead_results[self.trading_day.isoformat()] = clear_day(self, self.trading_day)
        self.current_point = (9 if self.clock.preparation_seconds > 0 else 10) * self.rules.points_per_period
        self.public_spot.setdefault(self.trading_day.isoformat(), [])
        for point in range(self.current_point):
            self._commit_interval(self.trading_day, point)
        self.last_ai_point = None
        self.ai_ordered.clear()
        if self.uses_enterprise_arrivals:
            from .npc_arrival_adapter import initialize_day
            initialize_day(self)
        elif self.current_point >= 40 and self.physical_options.get("npc_policy") == "enterprise-reconstruction-v1":
            # Opening attention is part of the deterministic day transition;
            # NPC activity must not depend on a human clicking "run AI".
            self.last_ai_point = self.current_point
            self.ai_rounds_today += 1
            self._ai_orders(self.ai_rounds_today)

    def _require_open(self) -> None:
        if self.clock.error:
            raise ValueError("clock stopped after a processing error; inspect the saved room")
        if not self.started or self.finished or not 40 <= self.current_point < 60:
            raise ValueError("room is not open for trading")

    def _forecast(self, seat_id: str, day: date, period: int) -> float:
        row = self.participants[seat_id]
        if row.kind == 'generator' and row.archetype == 'hydro':
            points = self.physical.planned_hydro_points(seat_id,day,period,self.generation_plans)
            return floor(fsum(points)*10000)/10000
        value = self.physical.forecast_hourly(row, day, period)
        if row.kind == "generator": value *= self.generation_plans.get((row.id, day), 1.)
        return round(value, 4)

    def planned_meter_hourly(self, seat_id: str, day: date, period: int) -> float:
        """One-hour plan assumption, distinct from a realized meter or limit.

        VPP customer forecasts keep their existing market-limit basis. Their
        storage contribution projects the held setpoint through own inventory
        and efficiency; future grid constraints can still limit execution.
        """
        forecast = self._forecast(seat_id, day, period)
        row = self.participants[seat_id]
        planned = -forecast if row.kind == "generator" else forecast
        if row.kind == "vpp":
            planned += self.physical.planned_battery_hourly(seat_id, day, period)
        return planned

    def planned_meter_points(self, seat_id: str, day: date, period: int) -> tuple:
        """Own issued 15-minute shape with the existing rounded hourly total.

        Scale the single-sign supply/client curve to its existing rounded total
        before adding storage. This preserves zero intervals and cannot turn a
        subprecision positive load into imaginary generation. Mixed-sign VPP
        meters are never divided by their potentially near-zero net hourly sum.
        Contract quantities/cash continue to split equally in settlement.
        """
        row = self.participants[seat_id]
        points = ([-p for p in self.physical.planned_hydro_points(seat_id,day,period,self.generation_plans)]
                  if row.kind == 'generator' and row.archetype == 'hydro' else
                  list(self.physical.forecast_meter_points(row,day,period)))
        total = self._forecast(seat_id,day,period)
        if row.kind == 'generator':
            total = -total
        raw = fsum(points)
        points = [p*(total/raw) for p in points] if raw else [total/4]*4
        if row.kind == 'vpp':
            points = [p+b for p,b in zip(points,self.physical.planned_battery_points(seat_id,day,period))]
        # Reconcile floating-point summation only; energy rounding above occurs
        # before storage, so finite battery power/energy is never redistributed.
        index = max(range(4),key=lambda i:abs(points[i]))
        planned = total  # Same issued rounded forecast already read above.
        if row.kind == 'vpp':
            planned += self.physical.planned_battery_hourly(seat_id,day,period)
        points[index] += planned-fsum(points)
        return tuple(points)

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
        return self.contract_book.terms(seat_id, day, period)[0]

    def _initial_contract_forecast(self, seat_id, day, hour):
        subject = self.participants[seat_id]
        cache=getattr(self,'_opening_baseline_cache',None)
        if cache is not None and cache.get('day') != day:
            cache.clear();cache.update(day=day,curves={},generators={})
        if subject.kind == "generator":
            asset = self.physical.assets.get(seat_id)
            if cache is None or subject.profile_id or asset is None:
                return self._forecast(seat_id, day, hour)
            # During this synchronous construction the world issuance/controls
            # are fixed. Generic generator forecasts depend only on archetype,
            # capacity and hour; apply each actor's private plan afterwards.
            signature = (subject.archetype,asset['capacity_mw'],hour)
            forecasts = cache['generators']
            if signature not in forecasts:
                forecasts[signature] = self.physical.forecast_hourly(subject,day,hour)
            return round(forecasts[signature] * self.generation_plans.get((seat_id,day),1.),4)
        def baseline(client):
            if cache is None:
                return self.production[client].baseline_hourly(day,hour)
            if cache.get('day')!=day:
                cache.clear();cache['day']=day;cache['curves']={}
            curves=cache['curves']
            if client not in curves:
                curves[client]=self.production[client].baseline_curve(day)
            return curves[client][hour]
        if seat_id in self.production:
            return baseline(seat_id)
        return sum(baseline(client) for client in subject.client_ids)

    @property
    def contract_book(self):
        if self._contract_book is None and self.preseason["enabled"]:
            from .preseason import opening_book
            self._contract_book = opening_book(self)
        if self._contract_book is None:
            first = self.start_day.replace(day=1)
            end = self.training_end_day
            last = date(end.year + (end.month == 12), end.month % 12 + 1, 1) - timedelta(days=1)
            self._opening_baseline_cache={}
            try:
                self._contract_book = SyntheticContractBook(
                    self.roster, self.seed, first, last, self._initial_contract_forecast,
                    self.rules.initial_user_contract_ratio, self.rules.initial_user_contract_price,
                    self.rules.fusion_price_min, self.rules.fusion_price_max,
                    counterparty=self.opening_contract_counterparty)
            finally:
                del self._opening_baseline_cache
        return self._contract_book

    def _position(self, seat_id: str, day: date, period: int) -> float:
        return self._baseline(seat_id, day, period) + self.market.position_mwh(seat_id, day, period)

    def _validate_position(self, seat_id: str, side: str, day: date,
                           period: int, quantity_mwh: float) -> None:
        if not self.earliest_delivery or not self.earliest_delivery <= day <= self.month_end:
            raise MarketError("delivery day must be D+2 through the current trading month and training end")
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
        declarations = []
        for index, item in enumerate(orders):
            day = date.fromisoformat(item["delivery_day"])
            period = item["period"]
            if not isinstance(period, int) or isinstance(period, bool):
                raise ValueError("invalid delivery period")
            if any(type(item[key]) not in (int, float) or not isfinite(item[key])
                   for key in ("price", "quantity_mwh")):
                raise ValueError("price and quantity must be finite numbers")
            price, quantity = float(item["price"]), float(item["quantity_mwh"])
            self._validate_position(seat_id, item["side"], day, period, quantity)
            declarations.append({**item, "delivery_day": day, "price": price, "quantity_mwh": quantity})
        results = [self._order(order) for order in self.market.submit_batch(seat_id, declarations)]
        self.commands.append({"type": "submit_batch", "seat_id": seat_id, "orders": deepcopy(orders)})
        return results

    def cancel_period(self, seat_id: str, order_ids: list[int]) -> None:
        """Cancel selected orders within exactly one period for one action."""
        self._require_open()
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
        staged.market = deepcopy(self.market)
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
        if mode not in {"normal", "avoid_peak", "catch_up"}:
            raise ValueError("unknown production plan")
        if mode == "catch_up":
            remaining = self.physical.production_state[seat_id]["remaining_units"]
            self.production[seat_id].set_plan(day, mode, min(remaining, self.production[seat_id].recovery_capacity_mwh()))
        else:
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

    def _public_hour_price_reference(self, period: int) -> float:
        """Only already-published DA and realized same-hour observations.

        This is a transparent persistence forecast, not access to future clearing.
        All humans can inspect the same published curves on the public display.
        """
        vintage = self.day_ahead_results.get(self.trading_day.isoformat(), {})
        prices = vintage.get("prices", [])
        hourly = prices[period*4:period*4+4]
        prior = []
        for day in sorted(self.public_spot)[-7:]:
            values = self.public_spot[day][period*4:period*4+4]
            if len(values) == 4:
                prior.append(sum(values)/4)
        if hourly:
            reference = sum(hourly)/len(hourly)
            return .8*reference + .2*sum(prior)/len(prior) if prior else reference
        return sum(prior)/len(prior) if prior else self.rules.fusion_price_min

    def _ai_orders(self, round_number: int) -> int:
        if self.physical_options.get("npc_policy") == "enterprise-reconstruction-v1":
            from .npc_controller import run_enterprise_round
            return run_enterprise_round(self, round_number)
        return self._legacy_ai_orders(round_number)

    def _dispatch_baseline_attention(self) -> int:
        """Attend once per point without adding rounds, hours, or maturities."""
        if (not self.uses_staggered_baseline or not self.started or self.finished or
                self.last_ai_point == self.current_point):
            return 0
        logical_round = round_at_point(self.current_point)
        if logical_round is None:
            return 0
        self.last_ai_point = self.current_point
        self.ai_rounds_today = max(self.ai_rounds_today, logical_round)
        active = self._active_ai() if self.npc_enabled else set()
        due = {actor for actor in active
               if attention_point(self.seed, self.trading_day, actor, logical_round) == self.current_point}
        return self._legacy_ai_orders(logical_round, actor_ids=due)

    def _legacy_ai_orders(self, round_number: int, actor_ids: set[str] | None = None) -> int:
        day = self.earliest_delivery
        if (day is None or not self.market.is_trading_day or not self.started or
                self.finished or not 40 <= self.current_point < 60):
            return 0
        eligible_days = [day + timedelta(days=i) for i in range((self.month_end-day).days+1)]
        placed = 0
        active = self._active_ai() if self.npc_enabled else set()
        if actor_ids is not None:
            active = active.intersection(actor_ids)
        history = tuple(self.public_spot.get(self.trading_day.isoformat(), []))
        for period in range(self.rules.periods_per_day):
            arrivals = sorted(active, key=lambda key: _rng(self.seed, self.trading_day, period,
                              round_number, key, "arrival").random())
            for seat_id in arrivals:
                # Fixed action budget: rotate one eligible maturity per hour,
                # never multiply every actor's submissions by all month dates.
                offset = _rng(self.seed, seat_id, period, "maturity").randrange(len(eligible_days))
                day = eligible_days[(offset + round_number - 1) % len(eligible_days)]
                if ((period + _rng(seat_id, self.trading_day, "hours").randrange(3)) % 3 != 0 or
                        (seat_id, day, period, round_number) in self.ai_ordered):
                    continue
                row = self.participants[seat_id]
                forecast = self._forecast(seat_id, day, period)
                side = ("sell" if 18 <= period <= 22 else "buy") if row.kind == "vpp" else row.side
                position = self._position(seat_id, day, period)
                personality = _rng(self.seed, seat_id, "risk-profile")
                risk = personality.uniform(.05, .95)
                lead = (day-self.trading_day).days
                uncertainty = min(.045, .003 + lead*.0012)
                reference = self._public_hour_price_reference(period)
                belief = _rng(self.seed, seat_id, day, period, "belief").uniform(-1, 1)
                signal = max(self.rules.spot_price_min, min(self.rules.spot_price_max,
                             reference + belief*uncertainty))
                # Insurance premium is an explicit heterogeneous preference.
                # Low-risk-averse actors retain exposure instead of always filling.
                premium = risk*min(.04, uncertainty + reference*.035)
                reservation = signal + (premium if side == "buy" else -premium)
                coverage = .4 + .55*risk
                if side == "buy" and signal > self.rules.fusion_price_max:
                    coverage = max(coverage, .95)
                desired = (forecast*coverage - position if side == "buy" else
                           forecast*coverage + position if row.kind == "generator" else
                           position - self._baseline(seat_id, day, period) + forecast*.25)
                obs = Observation(self.trading_day, day, period, position,
                    self.rules.max_monthly_actions - self.market.actions_used(seat_id),
                    history, reservation, max(0., desired), self.rules.fusion_price_min,
                    self.rules.fusion_price_max, load_forecast_mwh=forecast,
                    book=visible_book(self.market, seat_id, day, period),
                    max_order_quantity_mwh=self.rules.max_order_quantity_mwh)
                block = {"大型": .95, "中大型": .8, "中型": .55, "小型": .3}[row.size]
                policy = AdaptiveAgent(side, margin=0., fraction=block)
                evidence = self.decision_observation(seat_id, day, period) if self.record_decisions else {}
                evidence["ai_private_signal"] = {"expected_price": signal, "reservation_price": reservation,
                    "public_hour_reference": reference, "forecast_method": "published-hour-persistence-v1",
                    "risk_aversion": risk, "target_coverage": coverage, "expected_uncovered_mwh": max(0., desired)}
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
                               {"policy_id": "maturity-risk-observation-v3", "policy_type": "deterministic_heuristic"})
                self.ai_ordered.add((seat_id, day, period, round_number))
        return placed

    def ai_round(self) -> int:
        if (self.physical_options.get("npc_policy") == "enterprise-reconstruction-v1" or
                self.uses_staggered_baseline):
            raise ValueError("NPC attendance follows the shared training clock; advance that clock instead")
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
        row = self.participants[seat_id]
        return [self.physical.account_meter(interval, row) for interval in self.physical.settlement_rows(day)]

    def evaluation(self, seat_id: str) -> dict:
        rows = list(self.settlements[seat_id].iter_summaries())
        subject = self.participants[seat_id]
        clients = ([seat_id] if seat_id in self.production else
                   list(subject.client_ids) if subject.kind in {"retailer", "vpp"} else [])
        lost_output_value = 0.
        unserved_mwh = 0.
        for row in rows:
            for client in clients:
                model = self.production[client]
                if self.physical.cooling and client==self.physical.cooling.client_id and self.physical.cooling.energy_enabled:
                    physical=self.physical.day_rows(row.delivery_day)
                    unserved_mwh += fsum(p['data_center_cooling'][client]['unserved_total_mwh'] for p in physical)
                    lost_output_value += fsum(p['lost_output_mwh'][client] for p in physical)*model.profile['output_value_yuan_per_mwh']
                    continue
                gross = sum(model.actual_breakdown(row.delivery_day)["gross_mwh"])
                full = sum(model.actual_breakdown(row.delivery_day, apply_curtail=False)["gross_mwh"])
                unserved = max(0., sum(model.actual_points(row.delivery_day)) - self.physical.realized_meter_sum(client, row.delivery_day))
                unserved_mwh += unserved
                lost_output_value += (max(0., full - gross) + unserved) * model.profile["output_value_yuan_per_mwh"]
        cost = self.statement_totals(seat_id)["closed_day_statement_yuan"]
        return {"settled_energy_yuan": cost,
                "absolute_imbalance_mwh": round(sum(row.over_contract_exposure_mwh + row.under_contract_exposure_mwh for row in rows), 6),
                "unserved_mwh": round(unserved_mwh, 6),
                "lost_output_proxy_yuan": round(lost_output_value, 2),
                "energy_plus_output_loss_yuan": round(cost + lost_output_value, 2) if clients else None,
                "note": "Synthetic production-loss proxy; compare like subjects, not a cross-role profit ranking."}

    def _settle(self, day: date, prices: list[float]) -> None:
        rows = self.physical.day_rows(day)
        if len(rows) != 96:
            raise ValueError("daily settlement requires 96 committed physical intervals")
        self.physical.cache_meter_totals(day)
        for seat_id in self.seats:
            subject = self.participants[seat_id]
            if subject.kind == "retail_customer": continue
            self.settlements[seat_id].append(self._settlement_for(seat_id, day))

    def _tick(self) -> None:
        day = self.trading_day
        if self.uses_enterprise_arrivals and 40 <= self.current_point < 60:
            from .npc_arrival_adapter import drain
            from .npc_arrivals import POINT
            # Internal child events derive from this tick/advance command.
            # They must see only information already published in this interval.
            drain(self, (self.current_point - 39) * POINT - 1)
        self._commit_interval(day, self.current_point)
        prices = self.scenario.prices(day)
        self.current_point += 1
        if self.current_point < 96:
            interval = self.rules.points_per_period * 2
            if self.uses_staggered_baseline:
                self._dispatch_baseline_attention()
            elif (not self.uses_enterprise_arrivals and 40 <= self.current_point < 60 and
                    not (self.clock.preparation_seconds > 0 and self.current_point == 40) and
                    (self.physical_options.get("npc_policy") == "enterprise-reconstruction-v1" or
                     self.current_point == 10 * self.rules.points_per_period + 1 or
                     self.current_point % interval == 0) and self.last_ai_point != self.current_point):
                self.last_ai_point = self.current_point
                self.ai_rounds_today += 1
                self._ai_orders(self.ai_rounds_today)
            return
        self._settle(day, prices)
        calendar_last = date(day.year + (day.month == 12), day.month % 12 + 1, 1) - timedelta(days=1)
        if day == calendar_last:
            self._finalize_month(day)
        if day >= self.training_end_day:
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
                "is_trading_day": not self.rules.trading_weekdays_only or self.trading_day.weekday() < 5,
                "month_end": self.month_end.isoformat(),
                "training_end_day": self.training_end_day.isoformat(),
                "physical_step": self.physical.step,
                "authority": "shared-sequential-dc-v1",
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

    def snapshot(self, token: str, target_day: date | None = None, *, issue_observation: bool = True, unit_id: str | None = None) -> dict:
        is_host, seat_id = self.authenticate(token, unit_id)
        if target_day and not self.start_day <= target_day <= self.training_end_day:
            raise ValueError("delivery day is outside the configured room range")
        payload = self._public()
        payload["viewer"] = {"host": is_host, "seat_id": seat_id}
        target = target_day or self.earliest_delivery or self.month_end
        # Query identity is part of the snapshot for observers as well as members.
        # Otherwise an unchanged public payload suppresses delivery-tab repaint.
        payload["selected_delivery_day"] = target.isoformat()
        latest = {}
        for trade in reversed(self.market.trades):
            if trade.delivery_day == target and trade.period not in latest:
                latest[trade.period] = {**asdict(trade), "delivery_day": target.isoformat()}
                if len(latest) == self.rules.periods_per_day:
                    break
        payload["latest_trades_by_period"] = [latest[hour] for hour in sorted(latest)]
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
                 "settled_energy_yuan": self.statement_totals(key)["closed_day_statement_yuan"]}
                for key, seat in self.seats.items() if key in visible]
        else:
            seat = self.seats[seat_id]
            model = self.production.get(seat_id)
            target = target_day or self.earliest_delivery or self.month_end
            trading_target = bool(self.earliest_delivery and self.earliest_delivery <= target <= self.month_end)
            payload["selected_delivery_day"] = target.isoformat()
            payload["selected_day_tradable"] = trading_target
            telemetry = self._telemetry(seat_id) if model and self.started else None
            daily_display = payload["query_data"]["settlements"]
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
                "positions_mwh": ([self._position(seat_id, target, period)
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
                    for period in range(self.rules.periods_per_day)] if trading_target else [0.0] * self.rules.periods_per_day),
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
                    for period in range(self.rules.periods_per_day)] if trading_target else [0.0] * self.rules.periods_per_day),
                "production": self.physical.production_summary(seat_id,target) if model and target else None,
                "resources": self.physical.resources(seat_id),
                "telemetry": telemetry,
                "settlements": [{key:value for key,value in row.items() if key != "point_rows"}
                                for row in daily_display],
                "total_yuan": self.statement_totals(seat_id)["closed_day_statement_yuan"],
                "settlement_adjustments": plain_records(self.settlement_adjustments.get(seat_id,[])),
                "training_evaluation": self.evaluation(seat_id),
                "latest_point_rows": (daily_display[-1]["point_rows"]
                                      if self.settlements[seat_id] else []),
            }
        if seat_id and issue_observation:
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
            observed = json.loads(zlib.decompress(stored[1]))
            review = observed.get("review")
            prefix = review.get("evidence_prefix") if isinstance(review, dict) else None
            if (isinstance(prefix, dict) and prefix.get("projection_version") == "member-review-1"
                    and prefix.get("room_id") == self.room_id and prefix.get("seat_id") == seat_id):
                # Each old original action already lives independently in SQLite.
                # Preserve every other published before-action field, while
                # referencing (rather than recursively copying) its old evidence.
                review.pop("events", None)
                review["events_ref"] = review.pop("evidence_prefix")
                result["client_snapshot_projection"] = "review_events_by_immutable_prefix_v1"
                projected = json.dumps(observed, sort_keys=True, ensure_ascii=False, allow_nan=False).encode()
                result["client_snapshot_projection_version"] = sha256(projected).hexdigest()
            result["client_snapshot"] = observed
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
            while day <= self.training_end_day:
                for period in range(self.rules.periods_per_day):
                    key = (day, period)
                    base = self._baseline(seat_id, day, period)
                    quantity = base + quantities[key]
                    value = self.contract_book.terms(seat_id, day, period)[1] + values[key]
                    contracts.append({"delivery_day": day.isoformat(), "period": period,
                                      "quantity_mwh": round(quantity, 6),
                                      "price_yuan_per_mwh": (round(value / quantity, 6)
                                                             if abs(quantity) > 1e-9 else None),
                                      "contract_value_yuan": round(value, 6)})
                day += timedelta(days=1)
        day_ahead = self.published_day_ahead()
        return {"contracts": contracts,
                "trades": [{**asdict(trade), "delivery_day": trade.delivery_day.isoformat(),
                            "market_type": getattr(self.market.orders.get(trade.buy_order_id),
                                                   "market_type", "unknown")}
                           for trade in own_trades],
                "realtime": [{"day": day, "prices": list(prices), "price_unit": "yuan/kWh"}
                             for day, prices in sorted(self.public_spot.items())],
                "day_ahead": day_ahead,
                "settlements": self.display_settlements(seat_id)}

    def published_day_ahead(self):
        if not self.started:
            return []
        return [deepcopy(value) for day, value in sorted(self.day_ahead_results.items())
                if day <= self.trading_day.isoformat() and value["published_step"] <= self.physical.step]

    @property
    def battery_plans(self):
        return dict(self.physical.battery_plans)

    @property
    def opening_contracts(self):
        return deepcopy(self._opening_contract_cache)

    def set_battery_plan(self, seat_id: str, power_mw: float) -> None:
        if not self.started or self.finished:
            raise ValueError("battery plan is unavailable")
        self.physical.set_battery_plan(seat_id, power_mw)
        self.commands.append({"type":"battery_plan", "seat_id":seat_id, "power_mw":float(power_mw)})

    def _opening_contracts(self, day):
        key = day.isoformat()
        if key not in self._opening_contract_cache:
            self._opening_contract_cache[key] = self.contract_book.day_quantities(day)
        return self._opening_contract_cache[key]

    def _slot_contracts(self, day, hour):
        if self._contract_index_revision != len(self.market.trades):
            index = defaultdict(lambda: defaultdict(lambda:[0.,0.]))
            for trade in self.market.trades:
                slot = index[(trade.delivery_day,trade.period)]
                for actor,sign in ((trade.buyer_id,1.),(trade.seller_id,-1.)):
                    slot[actor][0] += sign*trade.quantity_mwh
                    slot[actor][1] += sign*trade.quantity_mwh*trade.price*1000
            self._contract_slots = dict(index)
            self._contract_index_revision = len(self.market.trades)
        return self._contract_slots.get((day,hour),{})

    def _interval_account(self, seat_id, row, *, omit_trade=None, final=None):
        day = date.fromisoformat(row["day"]); hour=row["point"]//4
        opening=self._opening_contracts(day).get(seat_id,[0.]*24)[hour]
        fusion,value=self._slot_contracts(day,hour).get(seat_id,(0.,0.))
        if omit_trade and omit_trade.delivery_day == day and omit_trade.period == hour and seat_id in (omit_trade.buyer_id,omit_trade.seller_id):
            sign=1. if seat_id==omit_trade.buyer_id else -1.
            fusion-=sign*omit_trade.quantity_mwh; value-=sign*omit_trade.quantity_mwh*omit_trade.price*1000
        contract=(opening+fusion)/4
        contract_cash=(self.contract_book.terms(seat_id,day,hour)[1]+value)/4
        subject=self.participants.get(seat_id)
        if subject is None:
            meter=row["meters_mwh"].get(seat_id,0.)
            price=row["prices_yuan_per_mwh"].get(self.physical.assets.get(seat_id,{}).get("node"),row["user_price_yuan_per_mwh"])
            kind="exempt_generator"
        else:
            meter=self.physical.account_meter(row,subject)
            price=row["prices_yuan_per_mwh"][subject.zone] if subject.kind=="generator" else row["user_price_yuan_per_mwh"]
            kind="exempt_generator" if subject.archetype=="hydro" else "generator" if subject.kind=="generator" else "user"
        use_final = self._month_finalized(day) if final is None else final
        group = subject.archetype if subject and subject.kind == "generator" else "user"
        reference = row.get("settlement_references", {}).get(group)
        if subject and (use_final or omit_trade):
            cutoff = self.finalized_months.get(day.strftime("%Y-%m"), {}).get("as_of_trade_count", len(self.market.trades))
            known_cutoff = cutoff if use_final else reference["as_of_trade_count"]
            # The reference engine only reads its input. Month close normally
            # uses the entire committed trade list; avoid copying that growing
            # list for every actor at every 15-minute point. Historical prefixes
            # still use their exact sealed cutoff, excluding all later trades.
            known = self.market.trades if known_cutoff == len(self.market.trades) else self.market.trades[:known_cutoff]
            reference = self.contract_book.reference(subject,day,hour,known,final=use_final,omit_trade=omit_trade)
        calc=volume_difference_point(meter,contract,contract_cash,price/1000,self.spot_rules,kind,
             fallback_reference=reference,min_contract_price=0.,
             max_contract_price=self.rules.fusion_price_max,reference_phase="final" if use_final else "provisional")
        account = {"step":row["step"],"day":row["day"],"point":row["point"],"meter_mwh":meter,
                "contract_mwh":contract,"base_contract_mwh":opening/4,"fusion_contract_mwh":fusion/4,
                "contract_cash_yuan":contract_cash,"spot_cash_yuan":calc["spot_energy_yuan"],
                "recovery_charge_yuan":calc["recovery_charge_yuan"],"cash_yuan":calc["total_yuan"],
                "physical_cash_yuan":meter*price,"contract_effect_yuan":contract_cash-contract*price,
                "price_yuan_per_mwh":price,"reference_price_yuan_per_mwh":price,
                "over_contract_exposure_mwh":calc["over_contract_exposure_mwh"],
                "under_contract_exposure_mwh":calc["under_contract_exposure_mwh"],
                "contract_price_yuan_per_kwh":calc["contract_price_yuan_per_kwh"],
                "contract_price_source":calc["contract_price_source"],
                "settlement_status":calc["settlement_status"],"recovery_pending":calc["recovery_pending"],
                "reference_scope":(reference or {}).get("scope"),
                "reference_version":(reference or {}).get("version"),
                "as_of_trade_count":(reference or {}).get("as_of_trade_count",0)}
        if use_final and omit_trade is None:
            original = self._interval_account(seat_id,row,final=False)
            account.update(original_cash_yuan=original["cash_yuan"],
                original_recovery_yuan=original["recovery_charge_yuan"],
                original_recovery_pending=original["recovery_pending"],
                original_reference_version=original["reference_version"],
                settlement_adjustment_yuan=account["cash_yuan"]-original["cash_yuan"])
        else:
            account.update(original_cash_yuan=account["cash_yuan"],
                           settlement_adjustment_yuan=0.)
        return account

    def _commit_interval(self, day, point):
        row,state=self.physical.propose(day,point,self.generation_plans)
        # Reference metadata is frozen with the original interval. Later monthly
        # contracts cannot silently rewrite this provisional financial entry.
        row["settlement_references"] = {}
        for subject in self.roster:
            if subject.kind == "retail_customer": continue
            group = subject.archetype if subject.kind == "generator" else "user"
            if group not in row["settlement_references"]:
                row["settlement_references"][group] = self.contract_book.reference(
                    subject,day,point//4,self.market.trades)
        actors=[p.id for p in self.roster if p.kind != "retail_customer"]
        actors += [self.opening_contract_counterparty,"physical_import"] + ["background:"+n for n in NODES] + ["dump:"+n for n in NODES]
        meter=contract=contract_cash=physical_cash=contract_reference=recovery=cash=0.
        for actor in actors:
            account=self._interval_account(actor,row,final=False)
            meter+=account["meter_mwh"]; contract+=account["contract_mwh"]; contract_cash+=account["contract_cash_yuan"]
            physical_cash+=account["physical_cash_yuan"]; contract_reference+=account["contract_mwh"]*account["reference_price_yuan_per_mwh"]
            recovery+=account["recovery_charge_yuan"]; cash+=account["cash_yuan"]
        if abs(meter)>1e-6 or abs(contract)>1e-6 or abs(contract_cash)>1e-5:
            raise ValueError("shared physical/paired contract ledger does not balance")
        raw_cash=sum(q*row["raw_nodal_marginal_yuan_per_mwh"][self.physical.assets[k]["node"]] for k,q in row["meters_mwh"].items())
        for node in NODES:
            net_meter_mw=sum(q/.25 for key,q in row["meters_mwh"].items() if self.physical.assets[key]["node"]==node)
            inflow_mw=sum(row["flows_mw"][line["id"]]*(float(line["target"]==node)-float(line["source"]==node)) for line in row["lines"])
            if abs(net_meter_mw-inflow_mw)>1e-6:
                raise ValueError("committed meters violate nodal energy balance")
        if abs(raw_cash-row["network_congestion_rent_yuan"])>1e-5:
            raise ValueError("physical nodal cash differs from DC congestion rent")
        bounded_cash=sum(q*row["prices_yuan_per_mwh"][self.physical.assets[k]["node"]] for k,q in row["meters_mwh"].items())
        pool=-cash
        breakdown={"raw_network_congestion_yuan":-raw_cash,
                   "settlement_floor_cap_adjustment_yuan":raw_cash-bounded_cash,
                   "user_uniform_price_adjustment_yuan":bounded_cash-physical_cash,
                   "financial_reference_basis_yuan":contract_reference,
                   "recovery_pool_yuan":-recovery}
        if abs(pool-sum(breakdown.values()))>1e-5:
            raise ValueError("named clearing pool components do not reconcile")
        ledger={"step":row["step"],"day":row["day"],"point":point,"account_cash_yuan":cash,
                "clearing_pool_cash_yuan":pool,"clearing_pool_components":breakdown,
                "network_congestion_rent_yuan":row["network_congestion_rent_yuan"],
                "sum_meter_mwh":meter,"sum_contract_mwh":contract,"sum_contract_cash_yuan":contract_cash,
                "recovery_charge_yuan":recovery,"cash_balance_yuan":cash+pool}
        # Physics and its validated financial entry share one commit boundary.
        self.physical.commit(row,state)
        self.interval_ledger.append(ledger)
        self.public_spot.setdefault(day.isoformat(),[]).append(row["user_price_yuan_per_mwh"]/1000)

    def _settlement_for(self, seat_id, day, *, omit_trade=None, final=None):
        phase = self._month_finalized(day) if final is None else final
        cutoff = self.finalized_months.get(day.strftime("%Y-%m"), {}).get("as_of_trade_count", len(self.market.trades))
        cached = self._final_settlements.get((seat_id, day))
        if cached and cached[0] != cutoff:
            self._final_settlements.pop((seat_id, day), None)
            cached = None
        if phase and omit_trade is None and cached and cached[0] == cutoff:
            return cached[1].unpack()
        accounts = [self._interval_account(seat_id,r,omit_trade=omit_trade,final=final)
                    for r in self.physical.settlement_rows(day)]
        def total(key): return fsum(a[key] for a in accounts)
        pending = sum(a["recovery_pending"] for a in accounts)
        point_rows = tuple({**a,"period":a["point"]//4,
            "net_contract_mwh":a["contract_mwh"],"contract_value_yuan":a["contract_cash_yuan"],
            "spot_price_yuan_per_kwh":a["price_yuan_per_mwh"]/1000,
            "spot_energy_yuan":a["spot_cash_yuan"],"contract_adjustment_yuan":a["contract_cash_yuan"],
            "total_yuan":a["cash_yuan"],"settlement_mode":"volume_difference"} for a in accounts)
        return SettlementResult(seat_id,day,_money(total("spot_cash_yuan")),
            _money(total("contract_cash_yuan")),_money(total("cash_yuan")),
            round(total("meter_mwh"),3),round(total("contract_mwh"),3),
            round(total("over_contract_exposure_mwh"),3),round(total("under_contract_exposure_mwh"),3),
            point_rows,_money(total("recovery_charge_yuan")),"volume_difference",_money(total("physical_cash_yuan")),
            settlement_status="pending_reference" if pending else "final" if phase else "provisional",
            pending_reference_points=pending)

    def _finalize_month(self, day=None):
        day = day or self.trading_day
        month = day.strftime("%Y-%m")
        if month in self.finalized_months: return
        per_point = defaultdict(lambda: [0.,0])
        # Hold only one day's 96 decoded physical rows. Within each point,
        # actors are still summed in the original dictionary/roster order.
        by_day = defaultdict(list)
        adjustments_by_actor = {}
        for actor, bills in self.settlements.items():
            for index, bill in enumerate(bills.iter_summaries()):
                if bill.delivery_day.strftime("%Y-%m") == month:
                    by_day[bill.delivery_day].append((actor, index))
        for delivery in sorted(by_day):
            for actor, index in by_day[delivery]:
                bill = self.settlements[actor][index]
                final = self._settlement_for(actor,bill.delivery_day,final=True)
                self._final_settlements[(actor, bill.delivery_day)] = (len(self.market.trades), PackedValue(final))
                points = []
                for a in final.point_rows:
                    delta = a["settlement_adjustment_yuan"]
                    per_point[a["step"]][0] += delta
                    per_point[a["step"]][1] += int(a["recovery_pending"])
                    if abs(delta)>1e-10 or (a.get("original_recovery_pending") and not a["recovery_pending"]):
                        points.append({"point":a["point"],"original_entry_id":f'{actor}:{a["day"]}:{a["point"]}',
                            "original_cash_yuan":a["original_cash_yuan"],"final_cash_yuan":a["cash_yuan"],
                            "adjustment_yuan":delta,"original_recovery_yuan":a["original_recovery_yuan"],
                            "final_recovery_yuan":a["recovery_charge_yuan"],
                            "old_reference_version":a["original_reference_version"],
                            "new_reference_version":a["reference_version"],"settlement_status":a["settlement_status"]})
                if points:
                    raw = fsum(p["adjustment_yuan"] for p in points)
                    display_delta = _money(final.total_yuan-bill.total_yuan)
                    adjustments_by_actor.setdefault(actor, CompactSequence()).append_packed({"id":f'month-adjust:{actor}:{bill.delivery_day}',"actor":actor,"calendar_month":month,
                        "delivery_day":bill.delivery_day.isoformat(),"original_total_yuan":bill.total_yuan,
                        "adjustment_yuan":display_delta,"raw_adjustment_yuan":raw,
                        "rounding_adjustment_yuan":_money(display_delta-_money(raw)),
                        "final_total_yuan":final.total_yuan,"point_rows":points,
                        "reason":"final_calendar_month_contract_reference","as_of_trade_count":len(self.market.trades)})
        # Keep the original actor/day output ordering as well as point totals.
        for actor in self.settlements:
            adjustments = adjustments_by_actor.get(actor)
            if adjustments:
                self.settlement_adjustments.setdefault(actor, CompactSequence()).extend_compact(adjustments)
        self.monthly_adjustment_ledger.extend([{"step":r["step"],"day":r["day"],"point":r["point"],"calendar_month":month,
            "account_adjustment_yuan":per_point[r["step"]][0],
            "clearing_pool_adjustment_yuan":-per_point[r["step"]][0],
            "pending_reference_accounts":per_point[r["step"]][1],"cash_balance_yuan":0.,
            "sum_meter_mwh":0.,"sum_contract_mwh":0.,"sum_contract_cash_yuan":0.,
            "clearing_pool_components":{"recovery_reference_adjustment_yuan":-per_point[r["step"]][0]},
            "as_of_trade_count":len(self.market.trades),"id":f'month-adjust-pool:{r["step"]}'}
            for r in self.interval_ledger if r["day"][:7] == month])
        self.finalized_months[month] = {"as_of_trade_count":len(self.market.trades),"finalized_on":day.isoformat()}

    def display_settlements(self, seat_id):
        output = []
        bills = self.settlements.get(seat_id)
        if bills is None:
            return output
        for index, original in enumerate(bills.iter_summaries()):
            value = self._settlement_for(seat_id,original.delivery_day) if self._month_finalized(original.delivery_day) else bills[index]
            output.append({**asdict(value),"delivery_day":original.delivery_day.isoformat(),
                "calendar_month":original.delivery_day.strftime("%Y-%m"),
                "calendar_month_finalized":self._month_finalized(original.delivery_day),
                "original_total_yuan":original.total_yuan,
                "monthly_adjustment_yuan":_money(value.total_yuan-original.total_yuan)})
        return output

    def _telemetry(self, seat_id):
        model=self.production[seat_id]; rows=self.physical.day_rows(self.trading_day)
        delay=0 if model.telemetry_mode=="iot" else 16
        visible=max(0,len(rows)-delay); visible_rows=rows[:visible]
        metered=[r["meters_mwh"][seat_id] for r in visible_rows]
        onsite=[self.physical.realized_factory_onsite(r,seat_id) for r in visible_rows]
        result={"mode":model.telemetry_mode,"delay_minutes":delay*15,"visible_points":visible,
                "last_observed_mwh":metered[-1] if metered else None,"observed_energy_mwh":round(sum(metered),3),
                "observed_gross_mwh":round(sum(r["produced_units"][seat_id] for r in visible_rows),3),
                "observed_pv_mwh":round(sum(r['pv_mwh'] for r in onsite),3),
                "observed_waste_heat_mwh":round(sum(r['waste_heat_mwh'] for r in onsite),3),
                "observed_unserved_grid_mwh":round(sum(r["lost_output_mwh"][seat_id] for r in visible_rows),3),
                "as_of_point":visible-1 if visible else None}
        if self.physical.cooling and seat_id==self.physical.cooling.client_id and self.physical.cooling.energy_enabled:
            components=[r['data_center_cooling'][seat_id] for r in visible_rows]
            result.update(observed_gross_mwh=round(fsum(c['served_total_mwh'] for c in components),3),
                observed_it_mwh=round(fsum(c['it_served_mwh'] for c in components),3),
                observed_cooling_mwh=round(fsum(c['cooling_served_mwh'] for c in components),3),
                observed_unserved_grid_mwh=round(fsum(c['unserved_total_mwh'] for c in components),3))
        return result

    def financial_months(self, seat_id=None, accounts=None):
        """Month-scoped status; finalized months retain their reference cutoff."""
        pending_by_month = defaultdict(int)
        if seat_id:
            if accounts is None:
                accounts = [self._interval_account(seat_id, r) for r in self.physical.settlement_rows()]
            for row in accounts:
                pending_by_month[row["day"][:7]] += int(row["recovery_pending"])
        else:
            for rows in self.settlements.values():
                for bill in rows.iter_summaries():
                    month = bill.delivery_day.strftime("%Y-%m")
                    if month not in self.finalized_months:
                        pending_by_month[month] += bill.pending_reference_points
            for row in self.monthly_adjustment_ledger:
                pending_by_month[row["calendar_month"]] += row["pending_reference_accounts"]
        result = []
        day = self.start_day.replace(day=1)
        while day <= self.training_end_day:
            month = day.strftime("%Y-%m")
            finalized = month in self.finalized_months
            pending = pending_by_month[month]
            result.append({"month":month,"calendar_month_finalized":finalized,
                "phase":"pending_reference" if pending else "final" if finalized else "provisional" if day <= self.trading_day else "not_started",
                "pending_reference_points":pending,"known_amount_only":bool(pending),
                "as_of_trade_count":self.finalized_months[month]["as_of_trade_count"] if finalized else len(self.market.trades)})
            day = date(day.year + (day.month == 12), day.month % 12 + 1, 1)
        return result

    def statement_totals(self, seat_id, accounts=None):
        """Read model only: sum immutable daily cents and existing adjustments.

        Supplying the already-computed own interval ledger adds month-scoped
        unbilled realized amounts and two explicit display-rounding bridges.
        Without it, analysis/evaluation retain their settled-days-only scope and
        never decode all physical history once per subject. No economic ledger,
        original daily bill, reference calculation or adjustment is rewritten.
        """
        def cents(value):
            return Decimal(str(_money(value)))
        def add(values):
            return sum(values, Decimal("0.00"))
        months = {}
        day = self.start_day.replace(day=1)
        while day <= self.training_end_day:
            month = day.strftime("%Y-%m")
            months[month] = {"month": month, "original": Decimal("0.00"),
                "adjustment": Decimal("0.00"), "billed_days": set(), "accounts": []}
            day = date(day.year + (day.month == 12), day.month % 12 + 1, 1)
        bills = self.settlements.get(seat_id, CompactSequence())
        for bill in bills.iter_summaries():
            entry = months[bill.delivery_day.strftime("%Y-%m")]
            entry["original"] += cents(bill.total_yuan)
            entry["billed_days"].add(bill.delivery_day.isoformat())
        for adjustment in self.settlement_adjustments.get(seat_id, ()):
            months[adjustment["delivery_day"][:7]]["adjustment"] += cents(adjustment["adjustment_yuan"])
        if accounts is not None:
            for account in accounts:
                months[account["day"][:7]]["accounts"].append(account)

        def bridges(rows, statement):
            raw = fsum(row["cash_yuan"] for row in rows)
            rounded = cents(raw)
            components = {key: cents(fsum(row[key] for row in rows)) for key in
                          ("physical_cash_yuan", "contract_effect_yuan", "recovery_charge_yuan")}
            component_total = add(components.values())
            return {"raw_point_total_yuan": raw, "rounded_point_total_yuan": float(rounded),
                "display_components_yuan": {key: float(value) for key, value in components.items()},
                "display_component_total_yuan": float(component_total),
                "component_rounding_yuan": float(rounded - component_total),
                "statement_rounding_yuan": float(statement - rounded),
                "raw_minus_statement_yuan": float(rounded - statement)}

        output = []
        for month, entry in months.items():
            closed = entry["original"] + entry["adjustment"]
            row = {"month": month, "closed_day_count": len(entry["billed_days"]),
                "closed_day_original_yuan": float(entry["original"]),
                "closed_day_adjustment_yuan": float(entry["adjustment"]),
                "closed_day_statement_yuan": float(closed),
                "calendar_month_finalized": month in self.finalized_months}
            if accounts is not None:
                points = entry["accounts"]
                unbilled = [point for point in points if point["day"] not in entry["billed_days"]]
                provisional = cents(fsum(point["cash_yuan"] for point in unbilled))
                pending = sum(point["recovery_pending"] for point in points)
                known = closed + provisional
                final = row["calendar_month_finalized"] and not unbilled and not pending
                row.update(realized_point_count=len(points), unbilled_point_count=len(unbilled),
                    unbilled_day_count=len({point["day"] for point in unbilled}),
                    unbilled_known_yuan=float(provisional), cumulative_known_yuan=float(known),
                    pending_reference_points=pending, known_amount_only=bool(pending),
                    phase="final" if final else "pending_reference" if pending else "provisional" if points else "not_started",
                    final_total_yuan=float(known) if final else None,
                    **bridges(points, known))
            output.append(row)
        result = {key: float(add(cents(row[key]) for row in output)) for key in
                  ("closed_day_original_yuan", "closed_day_adjustment_yuan", "closed_day_statement_yuan")}
        result.update(scope="whole_training_range", months=output,
            rounding_scope="immutable_daily_cents_plus_daily_adjustments_and_month_scoped_unbilled_half_up",
            bridge_scope="display_only_not_an_economic_adjustment")
        if accounts is not None:
            provisional = add(cents(row["unbilled_known_yuan"]) for row in output)
            known = add(cents(row["cumulative_known_yuan"]) for row in output)
            pending = sum(row["pending_reference_points"] for row in output)
            final = all(row["phase"] == "final" for row in output)
            result.update(unbilled_known_yuan=float(provisional), cumulative_known_yuan=float(known),
                realized_point_count=len(accounts),
                unbilled_point_count=sum(row["unbilled_point_count"] for row in output),
                pending_reference_points=pending, known_amount_only=bool(pending),
                phase="final" if final else "pending_reference" if pending else "provisional" if accounts else "not_started",
                final_total_yuan=float(known) if final else None, **bridges(accounts, known))
        return result

    def world_snapshot(self, seat_id=None, organizer=False, *, include_records=False, history_limit=None):
        from .weather_publication import rolling_diagnostic
        if seat_id is not None and seat_id not in self.participants: raise ValueError("unknown subject")
        own=[self._interval_account(seat_id,r) for r in self.physical.settlement_rows()] if seat_id else []
        keys=("meter_mwh","contract_mwh","contract_cash_yuan","spot_cash_yuan","recovery_charge_yuan","cash_yuan","physical_cash_yuan","contract_effect_yuan","original_cash_yuan","settlement_adjustment_yuan")
        totals={key:fsum(row[key] for row in own) for key in keys}
        totals["realized_spot_mwh"]=totals["meter_mwh"]-totals["contract_mwh"]
        pending = sum(row["recovery_pending"] for row in own)
        totals.update(pending_reference_points=pending,
            settlement_status="pending_reference" if pending else "final" if self.financial_finalized else "provisional")
        months = self.financial_months(seat_id, own)
        financial_pending = pending if seat_id else sum(m["pending_reference_points"] for m in months)
        resources=self.physical.resources(seat_id) if seat_id else {}
        output={"step":self.physical.step,
                "time":f"{self.start_day+timedelta(days=self.physical.step//96)}T{(self.physical.step%96)//4:02d}:{(self.physical.step%4)*15:02d}:00+08:00",
                "weather":{"cloud":self.physical.cloud,"wind_factor":self.physical.wind_factor},
                "forecast":rolling_diagnostic(self,self.physical.forecast()),
                "public_notices":[dict(e) for e in self.physical.events if e["published_step"]<=self.physical.step],
                "history":self.physical.public_history(history_limit),
                "resources":resources,"own_ledger":own,"own_totals":totals,
                "own_statement_totals":self.statement_totals(seat_id, own) if seat_id else {},
                "production":resources.get("production") or resources.get("portfolio_production"),
                "assets":[dict(a) for a in self.physical.assets.values()],
                "settlement_mode":"V6_volume_difference_with_synthetic_DC_prices",
                "opening_contract_counterparty":self.opening_contract_counterparty,
                "training_end_day":self.training_end_day.isoformat(),
                "own_settlement_adjustments":plain_records(self.settlement_adjustments.get(seat_id,[])),
                "own_initial_contracts":[deepcopy(r) for r in self.contract_book.records if r["actor_id"]==seat_id and (not self.preseason["enabled"] or any(r["quantity_mwh"]))],
                "financial_status":{"phase":"pending_reference" if financial_pending else "final" if self.financial_finalized else "provisional",
                    "pending_reference_points":financial_pending,
                    "known_amount_only":bool(financial_pending),"calendar_month_finalized":self.financial_finalized,
                    "months":months,
                    "reference_policy":"confirmed_gross_directional_quantity_weighted_v1",
                    "rounding_policy":"fsum_binary_components_then_decimal_half_up_cents",
                    "initial_contracts":"paired_preseason_allocations" if self.preseason["enabled"] else "confirmed_synthetic_initial_portfolio_not_observed_distribution"}}
        if organizer:
            output.update(physical_state={"step":self.physical.step,"generation":deepcopy(self.physical.generator_state),
                                          "production":deepcopy(self.physical.production_state),"batteries":deepcopy(self.physical.batteries)},
                          record_counts={"physical_rows":len(self.physical.rows),"interval_ledger":len(self.interval_ledger)})
            output.update(initial_contracts={"manifest":self.contract_book.manifest,
                          "record_count":sum(any(r["quantity_mwh"]) for r in self.contract_book.records) if self.preseason["enabled"] else len(self.contract_book.records)},
                          settlement_adjustments={"actor_count":len(self.settlement_adjustments),
                              "record_count":sum(len(v) for v in self.settlement_adjustments.values())},
                          monthly_adjustment_ledger=deepcopy(self.monthly_adjustment_ledger[-4:]))
            if include_records:
                output.update(rows=plain_records(self.physical.rows),interval_ledger=deepcopy(self.interval_ledger),
                              opening_contracts=deepcopy(self._opening_contract_cache),
                              initial_contracts=deepcopy(self.contract_book.records),
                              settlement_adjustments=plain_records(self.settlement_adjustments),
                              monthly_adjustment_ledger=deepcopy(self.monthly_adjustment_ledger))
        return output

    def contract_impacts(self, seat_id):
        result=[]
        for trade in self.market.trades:
            if seat_id not in (trade.buyer_id,trade.seller_id): continue
            rows=self.physical.day_rows(trade.delivery_day)
            if len(rows)!=96: continue
            actual=self._settlement_for(seat_id,trade.delivery_day)
            without=self._settlement_for(seat_id,trade.delivery_day,omit_trade=trade)
            result.append({"trade_id":trade.id,"delivery_day":trade.delivery_day.isoformat(),"hour":trade.period,
                           "side":"buy" if trade.buyer_id==seat_id else "sell","quantity_mwh":trade.quantity_mwh,
                           "price_yuan_per_mwh":trade.price*1000,"effect_yuan":round(actual.total_yuan-without.total_yuan,2),
                           "recovery_effect_yuan":round(actual.recovery_charge_yuan-without.recovery_charge_yuan,2),
                           "cash_without_this_contract_yuan":without.total_yuan,
                           "interpretation":"Fixed committed meters and node/user reference prices; V6 recovery recomputed; not a market counterfactual or optimal strategy."})
        return result

    def export(self, token: str) -> dict:
        from .data_center_cooling import public_options
        is_host, _ = self.authenticate(token)
        if not is_host:
            raise PermissionError("only the organizer can export the full room")
        if self.preseason["enabled"] and not self.finished:
            raise PermissionError("集中竞价房间全场审计记录须终场后导出")
        return {"rules": asdict(self.rules), "spot_rules": self.spot_rules,
                "start_day": self.start_day.isoformat(),
                "month_preset": self.month_preset,
                "roster_summary": self.roster_summary,
                "seed": self.seed, "commands": [{key: value for key, value in command.items()
                                                  if key not in {"token_digest", "name"}}
                                                 for command in self.commands],
                "events": list(self.market.events),
                "training_end_day": self.training_end_day.isoformat(),
                "horizon_days": self.horizon_days,
                "physical_options": public_options(self.physical_options,self.physical.step),
                "physical_rows": plain_records(self.physical.rows),
                "interval_ledger": deepcopy(self.interval_ledger),
                "opening_contract_counterparty": self.opening_contract_counterparty,
                "initial_contracts": deepcopy(self.contract_book.records),
                "settlement_adjustments": plain_records(self.settlement_adjustments),
                "monthly_adjustment_ledger": deepcopy(self.monthly_adjustment_ledger),
                "financial_finalized": self.financial_finalized,
                "finalized_months": deepcopy(self.finalized_months),
                "public_spot": self.public_spot,
                "settlements": {seat_id: [{**asdict(row), "delivery_day": row.delivery_day.isoformat()}
                                         for row in rows]
                                for seat_id, rows in self.settlements.items()}}
