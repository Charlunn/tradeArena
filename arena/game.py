"""Playable month-long match around the deterministic market core.

The physical system and AI forecasts here are synthetic. The rule engine stays
separate so official data and settlement policies can replace these fixtures.
"""

from dataclasses import asdict, dataclass
from datetime import date, timedelta
from copy import deepcopy
from hashlib import sha256
from math import pi, sin
from random import Random
from typing import Callable, Mapping

from .solar_geometry import solar_shape
from .agents import AgentPolicy, Observation, ThresholdAgent, visible_book
from .config import MarketRules
from .core import Market, MarketError
from .settlement import IllustrativeTwoSettlement, V6VolumeDifferenceSettlement, SettlementResult
from .spot_rules import load_spot_rules_for_date
from .monthly import MonthlyLevers
from .production import ProductionModel, profiles
from .grid import clear_grid
from .generation import dispatch_day, fleet_config
from .statement import build_statement
from .compact_records import plain_records


def _rng(*parts: object) -> Random:
    key = ":".join(str(part) for part in parts).encode("utf-8")
    return Random(int.from_bytes(sha256(key).digest()[:8], "big"))


def _clamp(value: float, lower: float, upper: float) -> float:
    return max(lower, min(upper, value))


@dataclass(frozen=True)
class BotProfile:
    id: str
    name: str
    archetype: str
    side: str
    base_price: float
    base_volume_mwh: float


BASE_BOTS = (
    BotProfile("hydro", "水电 AI", "hydro", "sell", 0.170, 2.2),
    BotProfile("thermal", "火电 AI", "thermal", "sell", 0.235, 2.4),
    BotProfile("solar", "光伏 AI", "solar", "sell", 0.105, 4.0),
    BotProfile("wind", "风电 AI", "wind", "sell", 0.155, 1.8),
    BotProfile("retailer", "售电公司 AI", "retailer", "buy", 0.135, 2.4),
    BotProfile("industry", "工业用户 AI", "industry", "buy", 0.125, 2.0),
)
BOTS = BASE_BOTS + (
    BotProfile("poly_user", "多晶硅企业 AI", "polysilicon", "buy", 0.145, 2.0),
    BotProfile("cement_user", "水泥企业 AI", "cement", "buy", 0.135, 2.0),
    BotProfile("steel_user", "特钢企业 AI", "special_steel", "buy", 0.165, 2.0),
)
LEGACY_BOTS = BASE_BOTS[:4] + (
    BotProfile("external", "外购电 AI", "external", "sell", 0.205, 1.6),
) + BASE_BOTS[4:]
GAME_SCENARIO_KEYS = {"hydro_inflow", "wind_resource", "solar_resource",
                      "load_factor", "import_capacity_factor",
                      "coal_cost_yuan_per_mwh", "west_central_capacity_mw",
                      "east_central_capacity_mw", "onsite_pv_capacity_mw",
                      "waste_heat_capacity_mw"}


class SyntheticScenario:
    """Seeded 15-minute curves. Values are game assumptions, not Qinghai data."""

    def __init__(self, seed: int, rules: MarketRules,
                 controls: Mapping[str, float] | None = None,
                 legacy_external_bot: bool = False,
                 production: ProductionModel | None = None,
                 network_enabled: bool = False,
                 generation_config: dict | None = None,
                 additional_production: Mapping[str, ProductionModel] | None = None,
                 additional_retailer_count: int = 0,
                 include_default_industrial_load: bool = True,
                 network_scale: float = 1.0,
                 demand_adjustment: Callable[[date, int], Mapping[str, float]] | None = None,
                 generation_factors: Callable[[date], Mapping[str, float]] | None = None,
                 start_day: date | None = None):
        self.seed = seed
        self.start_day = start_day
        self._dispatch_end: dict[date, dict] = {}
        self.rules = rules
        scenario_values = dict(controls or {})
        self.west_central_capacity_mw = scenario_values.pop("west_central_capacity_mw", 4.0)
        self.east_central_capacity_mw = scenario_values.pop("east_central_capacity_mw", 8.0)
        scenario_values.pop("onsite_pv_capacity_mw", None)
        scenario_values.pop("waste_heat_capacity_mw", None)
        if any(type(value) not in (int, float) or not 0 <= value <= 1000
               for value in (self.west_central_capacity_mw, self.east_central_capacity_mw)):
            raise ValueError("line capacities must be between 0 and 1000 MW")
        if not 0 < network_scale <= 100:
            raise ValueError("invalid network scale")
        self.controls = MonthlyLevers.from_dict(scenario_values)
        self.legacy_external_bot = legacy_external_bot
        self.production = production
        self.network_enabled = network_enabled
        self.generation_config = generation_config or fleet_config()
        self.additional_production = dict(additional_production or {})
        self.additional_retailer_count = additional_retailer_count
        self.include_default_industrial_load = include_default_industrial_load
        self.network_scale = network_scale
        self.demand_adjustment = demand_adjustment
        self.generation_factors = generation_factors
        self._price_cache: dict[date, list[float]] = {}
        self._grid_cache: dict[date, list[dict]] = {}

    def invalidate(self, day: date) -> None:
        # A physical state change affects subsequent days, not just this cache key.
        for cache in (self._price_cache, self._grid_cache, self._dispatch_end):
            for cached_day in list(cache):
                if cached_day >= day:
                    cache.pop(cached_day)

    def _weather(self, day: date) -> tuple[float, float, float]:
        rng = _rng(self.seed, day.isoformat(), "weather")
        return (rng.uniform(0.55, 1.0) * self.controls.solar_resource,
                rng.uniform(0.25, 0.95) * self.controls.wind_resource,
                rng.uniform(0.4, 0.9) * self.controls.hydro_inflow)

    def availability(self, archetype: str, day: date, period: int) -> float:
        solar, wind, hydro = self._weather(day)
        hour = period * 24 / self.rules.periods_per_day
        daylight = max(0.0, sin(pi * (hour - 6) / 12))
        if archetype == "solar":
            return solar * daylight
        if archetype == "wind":
            variation = 0.20 * self.controls.wind_resource * sin(2 * pi * (hour + 3) / 24)
            return _clamp(wind + variation, 0.1 if self.legacy_external_bot else 0, 1)
        if archetype == "hydro":
            return hydro
        if archetype == "thermal":
            return 0.75
        if archetype == "external":
            return 0.7
        return 1.0

    def prices(self, day: date) -> list[float]:
        if day in self._price_cache:
            return self._price_cache[day]
        previous_state = None
        if self.network_enabled and self.start_day is not None:
            if day < self.start_day:
                raise ValueError("physical day precedes scenario start")
            if day > self.start_day:
                previous_day = day - timedelta(days=1)
                self.prices(previous_day)
                previous_state = self._dispatch_end[previous_day]
        solar, wind, hydro = self._weather(day)
        rng = _rng(self.seed, day.isoformat(), "spot")
        prices = []
        grid_states = []
        points = self.rules.periods_per_day * self.rules.points_per_period
        production_points = self.production.actual_points(day) if self.production else None
        extra_points = {key: model.actual_points(day)
                        for key, model in self.additional_production.items()}
        network_demand = []
        if self.network_enabled:
            for point in range(points):
                hour = point * 24 / points
                peak = max(0.0, sin(pi * (hour - 16) / 8))
                own_mw = (production_points[point] * self.rules.points_per_period
                          if production_points else
                          (1.45 * self.controls.load_factor * self.rules.points_per_period
                           if self.include_default_industrial_load else 0.0))
                demand_by_zone = {"west": 1.6 * self.controls.load_factor * self.network_scale,
                                  "central": (2.0 + peak * 1.2) * self.controls.load_factor * self.network_scale,
                                  "east": 1.5 * self.controls.load_factor * self.network_scale}
                demand_by_zone[self.production.profile["zone"] if self.production else "central"] += own_mw
                for key, model in self.additional_production.items():
                    demand_by_zone[model.profile["zone"]] += (
                        extra_points[key][point] * self.rules.points_per_period)
                demand_by_zone["central"] += self.additional_retailer_count * 0.9 * self.controls.load_factor
                if self.demand_adjustment:
                    for zone, reduction in self.demand_adjustment(day, point).items():
                        demand_by_zone[zone] = max(0.0, demand_by_zone[zone] - reduction)
                network_demand.append(demand_by_zone)
            daily_generation_config = self.generation_config
            if self.generation_factors:
                daily_generation_config = deepcopy(self.generation_config)
                for kind, factor in self.generation_factors(day).items():
                    if not 0 <= factor <= 1:
                        raise ValueError("generator availability factor must be 0-1")
                    for field, value in daily_generation_config[kind].items():
                        if field.endswith("_mw") or field.endswith("_mwh") or field == "ramp_mw_per_point":
                            daily_generation_config[kind][field] = value * factor
            dispatch = dispatch_day([sum(values.values()) for values in network_demand],
                                    solar, wind, hydro, self.rules.points_per_period,
                                    daily_generation_config, initial_state=previous_state)
            self._dispatch_end[day] = dict(dispatch[-1])
        for point in range(points):
            hour = point * 24 / points
            daylight = max(0.0, sin(pi * (hour - 6) / 12))
            peak = max(0.0, sin(pi * (hour - 16) / 8))
            local_supply = solar * daylight * 7.0 + wind * 2.2 + hydro * 2.0 + 3.0
            demand = (8.7 + peak * 2.4 + rng.uniform(-0.35, 0.35)) * self.controls.load_factor
            if self.legacy_external_bot:
                price = 0.205 - 0.033 * (local_supply + 1.0 - demand) + peak * 0.025
            elif self.network_enabled:
                unit = dispatch[point]
                generation = {"west": unit["solar_mw"] + unit["wind_mw"],
                              "central": unit["thermal_mw"], "east": unit["hydro_mw"]}
                grid = clear_grid(generation, network_demand[point],
                                  self.west_central_capacity_mw,
                                  self.east_central_capacity_mw,
                                  self.controls.import_capacity_factor * self.network_scale)
                metered = dict(unit)
                for kind, zone in (("solar", "west"), ("wind", "west"),
                                   ("thermal", "central"), ("hydro", "east")):
                    supplied_fraction = (1 - grid.surplus_by_zone_mw[zone] / generation[zone]
                                         if generation[zone] > 0 else 0.)
                    metered[kind + "_mw"] = unit[kind + "_mw"] * supplied_fraction
                grid_states.append({**grid.to_dict(), "generation": unit,
                                    "metered_generation": metered,
                                    "demand_by_zone_mw": network_demand[point]})
                price = (0.155 + peak * 0.025 + grid.price_adder_yuan_per_kwh
                         + grid.imports_mw * 0.006
                         + (self.controls.coal_cost_yuan_per_mwh - 190) / 5000)
            else:
                import_power = min(max(demand - local_supply, 0), self.controls.import_capacity_factor)
                net_supply = local_supply + import_power
                price = (0.205 - 0.033 * (net_supply - demand) + peak * 0.025
                         + import_power * 0.01
                         + (self.controls.coal_cost_yuan_per_mwh - 190) / 5000)
            prices.append(round(_clamp(price, self.rules.spot_price_min,
                                       self.rules.spot_price_max), 4))
        self._price_cache[day] = prices
        if self.network_enabled:
            self._grid_cache[day] = grid_states
        return prices

    def grid_at(self, day: date, point: int) -> dict | None:
        if not self.network_enabled:
            return None
        if day not in self._grid_cache:
            self.prices(day)
        return self._grid_cache[day][point]

    def actual_consumption(self, role: str, day: date) -> list[float]:
        if role == "industrial_user" and self.production:
            requested = self.production.actual_points(day)
            if not self.network_enabled:
                return requested
            self.prices(day)
            zone = self.production.profile["zone"]
            return [round(value * grid["served_fraction_by_zone"][zone], 6)
                    for value, grid in zip(requested, self._grid_cache[day])]
        rng = _rng(self.seed, day.isoformat(), role, "load")
        points = self.rules.periods_per_day * self.rules.points_per_period
        scale = (1.0 if role == "industrial_user" else 0.75) * self.controls.load_factor
        return [round(scale * (1.45 + rng.uniform(-0.09, 0.09)), 4)
                for _ in range(points)]

    def forecast_hourly_consumption(self, role: str, day: date, period: int) -> float:
        """Public planning curve, deliberately separate from hidden actual load."""
        if role == "industrial_user" and self.production:
            return self.production.forecast_hourly(day, period)
        scale = (1.0 if role == "industrial_user" else 0.75) * self.controls.load_factor
        return round(1.45 * scale * self.rules.points_per_period, 4)

    def contract_baseline_hourly_consumption(self, role: str, day: date, period: int) -> float:
        if role == "industrial_user" and self.production:
            return self.production.baseline_hourly(day, period)
        return self.forecast_hourly_consumption(role, day, period)


class _SoloCommittedScenario:
    """Solo API names backed by the shared TrainingRoom physical authority."""
    def __init__(self, room, role):
        self.room=room; self.role=role; self.controls=room.scenario.controls
        self.production=room.production.get("you")
        self.generation_config=room.generation_snapshot
        self.west_central_capacity_mw=room.scenario_controls["west_central_capacity_mw"]
        self.east_central_capacity_mw=room.scenario_controls["east_central_capacity_mw"]
    def prices(self, day):return self.room.scenario.prices(day)
    def grid_at(self, day, point):return self.room.scenario.grid_at(day,point)
    def invalidate(self, day):return None
    def actual_consumption(self, role, day):return self.room._actual("you",day)
    def forecast_hourly_consumption(self, role, day, period):return self.room._forecast("you",day,period)
    def contract_baseline_hourly_consumption(self, role, day, period):
        p=self.room.participants["you"]
        if p.profile_id:return self.room.production["you"].baseline_hourly(day,period)
        return sum(self.room.production[key].baseline_hourly(day,period) for key in p.client_ids)


class GameSession:
    def __init__(self, rules: MarketRules, start_day: date, seed: int,
                 human_role: str = "industrial_user",
                 bot_policies: Mapping[str, AgentPolicy] | None = None,
                 legacy_external_bot: bool = False,
                 scenario_controls: Mapping[str, float] | None = None,
                 production_profile: str | None = None,
                 telemetry_mode: str = "delayed",
                 network_enabled: bool = False,
                 production_profile_snapshot: dict | None = None,
                 bot_profile_snapshots: Mapping[str, dict] | None = None,
                 generation_snapshot: dict | None = None,
                 spot_rules_snapshot: dict | None = None):
        if human_role not in {"industrial_user", "retailer"}:
            raise ValueError("human_role must be industrial_user or retailer")
        if not 0 <= seed <= 2**32 - 1:
            raise ValueError("seed must fit in 32 bits")
        self.rules = rules
        self.spot_rules = load_spot_rules_for_date(start_day) if spot_rules_snapshot is None else dict(spot_rules_snapshot)
        self.start_day = start_day
        self.seed = seed
        self.human_role = human_role
        self.human_id = "you"
        self.legacy_external_bot = legacy_external_bot
        self.scenario_controls = dict(scenario_controls or {})
        if not set(self.scenario_controls) <= GAME_SCENARIO_KEYS:
            raise ValueError("unsupported live match scenario control")
        if production_profile is not None and human_role != "industrial_user":
            raise ValueError("retailer cannot operate a factory")
        if production_profile is not None and (rules.periods_per_day != 24 or rules.points_per_period != 4):
            raise ValueError("factory model requires 24 hours and 15-minute points")
        profile_values = dict(production_profile_snapshot or profiles()[production_profile]) if production_profile else None
        if profile_values:
            for control, field in (("onsite_pv_capacity_mw", "onsite_pv_mw"),
                                   ("waste_heat_capacity_mw", "waste_heat_mw")):
                if control in self.scenario_controls:
                    value = self.scenario_controls[control]
                    if type(value) not in (int, float) or not 0 <= value <= 50:
                        raise ValueError("onsite generation capacity must be between 0 and 50 MW")
                    profile_values[field] = value
        self.production = (ProductionModel(production_profile, telemetry_mode, seed,
                                           self.scenario_controls.get("load_factor", 1.0),
                                           profile_snapshot=profile_values)
                           if production_profile is not None else None)
        self.telemetry_mode = telemetry_mode
        self.network_enabled = network_enabled
        self.generation_snapshot = generation_snapshot or fleet_config()
        self.bots = LEGACY_BOTS if legacy_external_bot else (BOTS if network_enabled else BASE_BOTS)
        self.bot_production = {
            bot.id: ProductionModel(bot.archetype, "delayed", seed,
                                    self.scenario_controls.get("load_factor", 1.0),
                                    profile_snapshot=(bot_profile_snapshots or {}).get(bot.id))
            for bot in self.bots if bot.archetype in {"polysilicon", "cement", "special_steel"}
        }
        for bot_id, model in self.bot_production.items():
            if bot_id in {"cement_user", "steel_user"}:
                for ordinal in range(1, 32):
                    try:
                        day = date(start_day.year, start_day.month, ordinal)
                    except ValueError:
                        break
                    model.set_plan(day, "avoid_peak")
        self.month_end = date(start_day.year + (start_day.month == 12),
                              start_day.month % 12 + 1, 1) - timedelta(days=1)
        from .room import TrainingRoom, token_hash
        from .roster import Participant
        from dataclasses import replace
        registered=[]; production_snapshots={}; catalog=profiles()
        for bot in self.bots:
            if bot.archetype in {"hydro","thermal","solar","wind"}:
                zone={"hydro":"east","thermal":"central","solar":"west","wind":"west"}[bot.archetype]
                registered.append(Participant(bot.id,bot.name,"generator",bot.archetype,"sell",zone,"中型",1.,bot.base_price))
            elif bot.archetype=="external":
                registered.append(Participant(bot.id,bot.name,"external","external","sell","central","中型",1.,bot.base_price))
            elif bot.archetype=="retailer":
                key=bot.id+"_client"
                registered.append(Participant(key,key,"retail_customer","generic","none","central","中型",1.,bot.base_price,
                                              profile_id="generic",retailer_id=bot.id,claimable=False))
                registered.append(Participant(bot.id,bot.name,"retailer","retailer","buy","central","中型",1.,bot.base_price,client_ids=(key,)))
            else:
                profile=bot.archetype if bot.archetype in catalog else "generic"
                registered.append(Participant(bot.id,bot.name,"industrial",profile,"buy",catalog[profile]["zone"],"中型",1.,bot.base_price,profile_id=profile))
                if bot.id in self.bot_production:production_snapshots[bot.id]=self.bot_production[bot.id].profile
        if human_role=="retailer":
            key="you_client"
            registered.append(Participant(key,key,"retail_customer","generic","none","central","中型",1.,.18,
                                          profile_id="generic",retailer_id="you",claimable=False))
            registered.append(Participant("you","本人","retailer","retailer","both","central","中型",1.,.18,client_ids=(key,)))
            production_snapshots[key]={**catalog["generic"],"rated_mw":catalog["generic"]["rated_mw"]*.75}
        else:
            profile=production_profile or "generic"
            registered.append(Participant("you","本人","industrial",profile,"both",catalog[profile]["zone"],"中型",1.,.18,profile_id=profile))
            production_snapshots["you"]=profile_values or catalog[profile]
        controls={**asdict(MonthlyLevers()),"west_central_capacity_mw":4.,"east_central_capacity_mw":8.}
        controls.update({key:value for key,value in self.scenario_controls.items() if key not in {"onsite_pv_capacity_mw","waste_heat_capacity_mw"}})
        physical_rules=replace(rules,initial_user_contract_ratio=0.) if legacy_external_bot else rules
        self._training_room=TrainingRoom(physical_rules,start_day,seed,token_hash("solo-authority"),token_hash("solo-invite"),
                                        scenario_controls=controls,profile_snapshots=production_snapshots,
                                        generation_snapshot=self.generation_snapshot,
                                        roster_saved=[asdict(p) for p in registered],
                                        roster_settings={"generation_scale":1,"industry_base_load_factor":1.},
                                        spot_rules_snapshot=self.spot_rules,physical_options={"npc_enabled":False})
        # Preserve existing process controllers and their declared schedules while
        # transferring all actual operation to the authority's single registry.
        if self.production:self._training_room.production["you"]=self.production
        for key,model in self.bot_production.items():self._training_room.production[key]=model
        for key,model in self._training_room.production.items():
            self._training_room.physical.assets[key]["capacity_mw"]=model.profile["rated_mw"]*model.load_factor
        self.physical=self._training_room.physical
        self.market=self._training_room.market
        self.scenario=_SoloCommittedScenario(self._training_room,human_role)
        self.bot_policies = dict(bot_policies) if bot_policies is not None else {
            bot.id: ThresholdAgent(bot.side, margin=0) for bot in self.bots
        }
        if set(self.bot_policies) != {bot.id for bot in self.bots}:
            raise ValueError("bot_policies must provide one policy per AI participant")
        self.settlement_policy = (V6VolumeDifferenceSettlement(self.spot_rules)
                                  if self.spot_rules else IllustrativeTwoSettlement())
        self.settlements: list[SettlementResult] = []
        self.public_spot = self._training_room.public_spot
        self.current_point = 0
        self.ai_rounds_today = 0
        self.finished = False
        self.statement_status = "unavailable"
        self.statement_queries: list[dict] = []
        self.price_response: dict | None = None
        self.automatic_curtailments = 0
        self.commands: list[dict] = []
        self._bot_ordered: set[tuple[str, date, int, int]] = set()
        self._seed_opening_orders()

    @property
    def trading_day(self) -> date:
        return self.market.trading_day

    @property
    def last_day(self) -> date:
        return self.month_end

    @property
    def earliest_delivery(self) -> date | None:
        day = self.trading_day + timedelta(days=self.rules.earliest_delivery_offset_days)
        return day if day <= self.last_day else None

    def _quote(self, bot: BotProfile, day: date, period: int, round_number: int) -> tuple[float, float] | None:
        # Independent forecast stream; never inspect hidden future weather.
        forecast_rng = _rng(self.seed, self.trading_day, day, bot.id, "availability_forecast")
        daylight = solar_shape(day,period+.5)
        availability = ({"solar": .775 * daylight * self.scenario.controls.solar_resource,
                         "wind": .60 * self.scenario.controls.wind_resource,
                         "hydro": .65 * self.scenario.controls.hydro_inflow,
                         "thermal": .75}.get(bot.archetype, 1.))
        availability = min(1., max(0., availability * forecast_rng.uniform(.9, 1.1)))
        if availability < 0.06:
            return None
        rng = _rng(self.seed, self.trading_day.isoformat(), day.isoformat(),
                   period, bot.id, round_number)
        price_noise = rng.uniform(-0.012, 0.012)
        urgency = round_number * (0.008 if bot.side == "buy" else -0.008)
        fuel_effect = ((self.scenario.controls.coal_cost_yuan_per_mwh - 190) / 1000
                       if bot.archetype == "thermal" else 0)
        price = round(_clamp(bot.base_price + price_noise + urgency + fuel_effect,
                             self.rules.fusion_price_min, self.rules.fusion_price_max), 4)
        volume = round(bot.base_volume_mwh * availability * rng.uniform(0.8, 1.2), 3)
        if bot.id in self.bot_production:
            volume = round(min(volume, self.bot_production[bot.id].forecast_hourly(day, period) * 0.45), 3)
        return price, volume

    def _bot_actions(self, round_number: int) -> int:
        delivery = self.earliest_delivery
        if delivery is None or not self.market.is_trading_day:
            return 0
        placed = 0
        for period in range(self.rules.periods_per_day):
            for bot in self.bots:
                key = (bot.id, delivery, period, round_number)
                if key in self._bot_ordered:
                    continue
                quote = self._quote(bot, delivery, period, round_number)
                if quote is None:
                    continue
                if self.rules.count_submit and self.market.actions_used(bot.id) >= self.rules.max_monthly_actions:
                    continue
                history = tuple(self.public_spot[max(self.public_spot)]) if self.public_spot else ()
                observation = Observation(
                    self.trading_day, delivery, period,
                    self.market.position_mwh(bot.id, delivery, period),
                    (self.rules.max_monthly_actions - self.market.actions_used(bot.id))
                    if self.rules.count_submit else 10**9,
                    history, quote[0], quote[1],
                    self.rules.fusion_price_min, self.rules.fusion_price_max,
                    book=visible_book(self.market, bot.id, delivery, period),
                    max_order_quantity_mwh=self.rules.max_order_quantity_mwh,
                )
                intents = self.bot_policies[bot.id].decide(observation)
                for intent in intents:
                    if intent.action == "cancel":
                        self.market.cancel(bot.id, intent.order_id)
                    elif intent.action == "submit":
                        try:
                            if bot.archetype != "external":
                                self._training_room._validate_position(bot.id,intent.side,delivery,period,intent.quantity_mwh)
                            self.market.submit(bot.id,intent.side,delivery,period,intent.price,intent.quantity_mwh)
                        except MarketError:
                            continue
                        placed += 1
                    elif intent.action != "wait":
                        raise ValueError("unknown policy action")
                self._bot_ordered.add(key)
        return placed

    def _seed_opening_orders(self) -> None:
        self._bot_actions(0)

    def ai_round(self) -> int:
        if self.finished:
            raise MarketError("match is finished")
        if not self.market.is_trading_day:
            raise MarketError("market is closed today")
        if self.ai_rounds_today >= 2:
            raise MarketError("no AI rounds remain today")
        self.ai_rounds_today += 1
        placed = self._bot_actions(self.ai_rounds_today)
        self.commands.append({"type": "ai_round"})
        return placed

    def submit_human(self, side: str, delivery_day: date, period: int,
                     price: float, quantity_mwh: float) -> dict:
        if self.finished:
            raise MarketError("match is finished")
        if not self.legacy_external_bot and side in ("buy", "sell") and 0 <= period < self.rules.periods_per_day:
            forecast = self.scenario.forecast_hourly_consumption(
                self.human_role, delivery_day, period)
            base = self.scenario.contract_baseline_hourly_consumption(
                self.human_role, delivery_day, period) * self.rules.initial_user_contract_ratio
            net = base + self.market.position_mwh(self.human_id, delivery_day, period)
            open_buy = sum(order.remaining_mwh for order in self.market.orders.values()
                           if order.agent_id == self.human_id and order.status == "open"
                           and order.delivery_day == delivery_day and order.period == period
                           and order.side == "buy")
            open_sell = sum(order.remaining_mwh for order in self.market.orders.values()
                            if order.agent_id == self.human_id and order.status == "open"
                            and order.delivery_day == delivery_day and order.period == period
                            and order.side == "sell")
            if side == "buy" and net + open_buy + quantity_mwh > (
                forecast * self.rules.max_user_contract_to_forecast_ratio + 1e-9
            ):
                raise MarketError("buy quantity exceeds forecast load ceiling")
            if side == "sell" and quantity_mwh > net - open_sell + 1e-9:
                raise MarketError("sell quantity exceeds owned contracts")
        order = self.market.submit(self.human_id, side, delivery_day, period,
                                   price, quantity_mwh)
        self.commands.append({"type": "submit", "side": side,
                              "delivery_day": delivery_day.isoformat(),
                              "period": period, "price": price,
                              "quantity_mwh": quantity_mwh})
        return self._order_data(order)

    def cancel_human(self, order_id: int) -> None:
        if self.finished:
            raise MarketError("match is finished")
        self.market.cancel(self.human_id, order_id)
        self.commands.append({"type": "cancel", "order_id": order_id})

    def set_production_plan(self, delivery_day: date, mode: str,
                            recovery_mwh: float | None = None) -> None:
        if self.finished or not self.production:
            raise ValueError("factory production is unavailable")
        if (delivery_day < self.trading_day + timedelta(days=self.rules.earliest_delivery_offset_days)
                or delivery_day > self.last_day):
            raise ValueError("production plan must target D+2 through month end")
        if mode == "catch_up":
            if recovery_mwh is None:
                rows = self._onsite_daily_rows()
                backlog = max(0.0, sum(row["lost_production_energy_mwh"] - row["recovered_work_mwh"]
                                       for row in rows))
                reserved = sum(value for day, value in self.production.recovery_targets.items()
                               if day != delivery_day and day > self.trading_day)
                recovery_mwh = round(min(max(backlog - reserved, 0),
                                         self.production.recovery_capacity_mwh()), 4)
            if recovery_mwh <= 0:
                raise ValueError("no production backlog is available for catch-up")
        else:
            recovery_mwh = 0.0
        self.production.set_plan(delivery_day, mode, recovery_mwh)
        self.scenario.invalidate(delivery_day)
        self.commands.append({"type": "production_plan", "delivery_day": delivery_day.isoformat(),
                              "mode": mode, "recovery_mwh": recovery_mwh})

    def curtail_production(self, duration_points: int, fraction: float) -> None:
        if self.finished or not self.production:
            raise ValueError("factory production is unavailable")
        self.production.curtail(self.trading_day, self.current_point,
                                duration_points, fraction)
        self.scenario.invalidate(self.trading_day)
        self.commands.append({"type": "production_curtail",
                              "duration_points": duration_points, "fraction": fraction})

    def set_price_response(self, threshold: float | None,
                           fraction: float = 0.0) -> None:
        if self.finished or not self.production or self.production.telemetry_mode != "iot":
            raise ValueError("price response requires an IoT factory")
        if threshold is None:
            self.price_response = None
        else:
            if (type(threshold) not in (float, int) or
                    not self.rules.spot_price_min <= threshold <= self.rules.spot_price_max or
                    type(fraction) not in (float, int) or
                    not 0 < fraction <= self.production.profile["max_realtime_curtail_fraction"]):
                raise ValueError("invalid factory price response")
            self.price_response = {"threshold_yuan_per_kwh": threshold,
                                   "fraction": fraction}
        self.commands.append({"type": "price_response", "threshold": threshold,
                              "fraction": fraction})

    def confirm_statement(self) -> None:
        if not self.finished or self.statement_status == "queried":
            raise ValueError("statement is not ready for confirmation")
        self.statement_status = "confirmed"
        self.commands.append({"type": "statement_confirm"})

    def query_statement(self, category: str, note: str) -> None:
        if not self.finished or category not in {"meter", "contract", "spot", "fees", "other"}:
            raise ValueError("statement query is unavailable")
        if not isinstance(note, str) or not 1 <= len(note.strip()) <= 500:
            raise ValueError("statement query note must be 1-500 characters")
        self.statement_queries.append({"category": category, "note": note.strip()})
        self.statement_status = "queried"
        self.commands.append({"type": "statement_query", "category": category,
                              "note": note.strip()})

    def advance(self) -> None:
        if self.finished:
            raise MarketError("match is finished")
        original_day = self.trading_day
        while not self.finished and self.trading_day == original_day:
            self._tick()
        self.commands.append({"type": "advance"})

    def advance_tick(self) -> None:
        if self.finished:
            raise MarketError("match is finished")
        self._tick()
        self.commands.append({"type": "tick"})

    def _tick(self) -> None:
        day = self.trading_day
        if (self.price_response and self.production and self.current_point > 0 and
                self.public_spot.get(day.isoformat()) and
                self.public_spot[day.isoformat()][-1] >= self.price_response["threshold_yuan_per_kwh"]):
            try:
                self.production.curtail(day, self.current_point, 1,
                                        self.price_response["fraction"])
            except ValueError as error:
                if str(error) not in {"no adjustable machine is running in that interval",
                                      "curtailment already covers that interval"}:
                    raise
            else:
                self.automatic_curtailments += 1
                self.scenario.invalidate(day)
        self._training_room._commit_interval(day,self.current_point)
        spot = self.scenario.prices(day)
        self.current_point += 1
        if self.current_point < 96:
            return
        self._settle_day(day, spot)
        if day >= self.last_day:
            self.market.expire_open_orders()
            self.finished = True
            self.statement_status = "draft"
            return
        self.market.advance_to(day + timedelta(days=1))
        self.current_point = 0
        self.ai_rounds_today = 0
        self._seed_opening_orders()

    def _settle_day(self, day: date, spot: list[float]) -> None:
        self.settlements.append(self._training_room._settlement_for("you",day))

    def _onsite_daily_rows(self) -> list[dict]:
        if not self.production:
            return []
        rows = []
        for item in self.settlements:
            data = self.production.actual_breakdown(item.delivery_day)
            full_run = self.production.actual_breakdown(item.delivery_day, apply_curtail=False)
            delivered = self.scenario.actual_consumption(self.human_role, item.delivery_day)
            unserved = max(0.0, sum(data["grid_mwh"]) - sum(delivered))
            curtail_loss = max(0.0, sum(full_run["gross_mwh"]) - sum(data["gross_mwh"]))
            lost = curtail_loss + unserved
            recovered = 0.0
            if self.production.plans.get(item.delivery_day) == "catch_up":
                normal_fixed, normal_flex = self.production.hourly_parts(item.delivery_day, "normal")
                actual_fixed, actual_flex = self.production.hourly_parts(item.delivery_day)
                for point in range(len(delivered)):
                    hour = point // self.rules.points_per_period
                    extra = max(actual_flex[hour] - normal_flex[hour], 0)
                    planned_gross = actual_fixed[hour] + actual_flex[hour]
                    delivered_gross = data["gross_mwh"][point] - max(
                        data["grid_mwh"][point] - delivered[point], 0)
                    if planned_gross > 0:
                        recovered += delivered_gross * extra / planned_gross
            rows.append({"delivery_day": item.delivery_day.isoformat(),
                         "gross_mwh": round(sum(data["gross_mwh"]) - unserved, 3),
                         "requested_gross_mwh": round(sum(data["gross_mwh"]), 3),
                         "onsite_pv_mwh": round(sum(data["pv_mwh"]), 3),
                         "waste_heat_mwh": round(sum(data["waste_heat_mwh"]), 3),
                         "grid_purchase_mwh": round(sum(delivered), 3),
                         "unserved_grid_mwh": round(unserved, 3),
                         "curtailed_generation_mwh": round(sum(data["curtailed_generation_mwh"]), 3),
                         "lost_due_curtail_mwh": round(curtail_loss, 3),
                         "lost_due_grid_mwh": round(unserved, 3),
                         "recovered_work_mwh": round(recovered, 3),
                         "lost_production_energy_mwh": round(lost, 3),
                         "lost_output_value_yuan": round(
                             lost * self.production.profile["output_value_yuan_per_mwh"], 2),
                         "recovered_output_value_yuan": round(
                             recovered * self.production.profile["output_value_yuan_per_mwh"], 2)})
        return rows

    def _production_backlog_mwh(self, rows: list[dict] | None = None) -> float:
        rows = self._onsite_daily_rows() if rows is None else rows
        return round(max(0.0, sum(row["lost_production_energy_mwh"] -
                                  row["recovered_work_mwh"] for row in rows)), 3)

    def _production_telemetry(self) -> dict | None:
        if not self.production:
            return None
        telemetry = self.production.telemetry(self.trading_day, self.current_point)
        visible = telemetry["visible_points"]
        if self.network_enabled and visible:
            requested = self.production.actual_points(self.trading_day)[:visible]
            delivered = self.scenario.actual_consumption(
                self.human_role, self.trading_day)[:visible]
            unserved = max(0.0, sum(requested) - sum(delivered))
            telemetry["observed_energy_mwh"] = round(sum(delivered), 3)
            telemetry["observed_gross_mwh"] = round(
                telemetry["observed_gross_mwh"] - unserved, 3)
            telemetry["observed_unserved_grid_mwh"] = round(unserved, 3)
            telemetry["last_observed_mwh"] = delivered[-1]
        else:
            telemetry["observed_unserved_grid_mwh"] = 0.0
        return telemetry

    @staticmethod
    def _order_data(order) -> dict:
        return {
            "id": order.id, "agent_id": order.agent_id, "side": order.side,
            "delivery_day": order.delivery_day.isoformat(), "period": order.period,
            "submitted_day": order.submitted_day.isoformat(),
            "price": order.price, "quantity_mwh": order.quantity_mwh,
            "remaining_mwh": order.remaining_mwh, "status": order.status,
        }

    def snapshot(self) -> dict:
        target = self.earliest_delivery
        open_orders = [
            self._order_data(order) for order in self.market.orders.values()
            if order.status == "open"
        ]
        human_orders = [self._order_data(order) for order in self.market.orders.values()
                        if order.agent_id == self.human_id]
        positions_by_day: dict[str, list[float]] = {}
        if target is not None:
            cursor = target
            while cursor <= self.last_day:
                positions_by_day[cursor.isoformat()] = [
                    0.0 if self.legacy_external_bot else
                    round(self.scenario.contract_baseline_hourly_consumption(self.human_role, cursor, period)
                          * self.rules.initial_user_contract_ratio, 3)
                    for period in range(self.rules.periods_per_day)
                ]
                cursor += timedelta(days=1)
        for trade in self.market.trades:
            if self.human_id not in (trade.buyer_id, trade.seller_id):
                continue
            day_key = trade.delivery_day.isoformat()
            values = positions_by_day.setdefault(day_key, [
                0.0 if self.legacy_external_bot else
                self.scenario.contract_baseline_hourly_consumption(self.human_role, trade.delivery_day, period)
                * self.rules.initial_user_contract_ratio
                for period in range(self.rules.periods_per_day)
            ])
            values[trade.period] += (1 if trade.buyer_id == self.human_id else -1) * trade.quantity_mwh
        positions_by_day = {
            day: [round(value, 3) for value in values]
            for day, values in positions_by_day.items()
        }
        latest_spot_day = max(self.public_spot) if self.public_spot else None
        baseline = sum(item.spot_only_yuan if item.settlement_mode == "volume_difference"
                       else item.spot_energy_yuan for item in self.settlements)
        total = sum(item.total_yuan for item in self.settlements)
        onsite_rows = self._onsite_daily_rows()
        lost_output_value = sum(row["lost_output_value_yuan"] for row in onsite_rows)
        recovered_value = sum(row["recovered_output_value_yuan"] for row in onsite_rows)
        net_output_loss = max(0.0, lost_output_value - recovered_value)
        return {
            "rules": asdict(self.rules), "seed": self.seed,
            "scenario_controls": self.scenario_controls,
            "human_role": self.human_role, "trading_day": self.trading_day.isoformat(),
            "baseline_contract_ratio": 0 if self.legacy_external_bot else self.rules.initial_user_contract_ratio,
            "forecast_hourly_load_mwh": self.scenario.forecast_hourly_consumption(
                self.human_role, target, 0) if target else None,
            "forecast_hourly_load_curve_mwh": [
                self.scenario.forecast_hourly_consumption(self.human_role, target, period)
                for period in range(self.rules.periods_per_day)] if target else [],
            "forecast_hourly_load_by_day": {
                day: [self.scenario.forecast_hourly_consumption(
                    self.human_role, date.fromisoformat(day), period)
                    for period in range(self.rules.periods_per_day)]
                for day in positions_by_day
            },
            "base_contract_by_day": {
                day: [round(self.scenario.contract_baseline_hourly_consumption(
                    self.human_role, date.fromisoformat(day), period)
                    * self.rules.initial_user_contract_ratio, 3)
                    for period in range(self.rules.periods_per_day)]
                for day in positions_by_day
            },
            "production": self.production.summary(target or self.trading_day)
            if self.production else None,
            "production_by_day": {
                day: self.production.summary(date.fromisoformat(day))
                for day in sorted(set(positions_by_day) | {self.trading_day.isoformat()})
            } if self.production else {},
            "production_telemetry": self._production_telemetry(),
            "production_backlog_mwh": self._production_backlog_mwh(onsite_rows) if self.production else 0.0,
            "price_response": self.price_response,
            "automatic_curtailments": self.automatic_curtailments,
            "onsite_daily_rows": onsite_rows,
            "latest_grid": self.scenario.grid_at(self.trading_day, self.current_point - 1)
            if self.network_enabled and self.current_point > 0 else None,
            "network": {"enabled": self.network_enabled,
                        "west_central_capacity_mw": self.scenario.west_central_capacity_mw,
                        "east_central_capacity_mw": self.scenario.east_central_capacity_mw},
            "generation_fleet": self.generation_snapshot if self.network_enabled else None,
            "start_day": self.start_day.isoformat(),
            "last_day": self.last_day.isoformat(),
            "earliest_delivery": target.isoformat() if target else None,
            "finished": self.finished, "ai_rounds_remaining": 2 - self.ai_rounds_today,
            "is_trading_day": self.market.is_trading_day,
            "current_point": self.current_point,
            "points_per_day": self.rules.periods_per_day * self.rules.points_per_period,
            "actions_used": self.market.actions_used(self.human_id),
            "actions_remaining": self.rules.max_monthly_actions - self.market.actions_used(self.human_id),
            "human_traded_mwh": round(sum(
                trade.quantity_mwh for trade in self.market.trades
                if self.human_id in (trade.buyer_id, trade.seller_id)
            ), 3),
            "book": open_orders, "human_orders": human_orders,
            "recent_trades": [
                {"id": trade.id, "buyer_id": trade.buyer_id, "seller_id": trade.seller_id,
                 "delivery_day": trade.delivery_day.isoformat(), "period": trade.period,
                 "quantity_mwh": trade.quantity_mwh, "price": trade.price}
                for trade in self.market.trades[-100:]
            ],
            "positions_by_day": positions_by_day,
            "settlements": [
                {key: value for key, value in
                 {**asdict(item), "delivery_day": item.delivery_day.isoformat()}.items()
                 if key != "point_rows"}
                for item in self.settlements
            ],
            "statement": build_statement(self.settlements, self.rules.version,
                                           self.statement_status, self.statement_queries,
                                           onsite_rows, self.spot_rules.get("version")),
            "spot_rules": {"version": self.spot_rules.get("version"),
                           "settlement_mode": self.spot_rules.get("settlement", {}).get("initial_mode"),
                           "approximation": self.spot_rules.get("implementation", {}).get("approximation")}
                          if self.spot_rules else None,
            "score": {"spot_only_cost_yuan": round(baseline, 2),
                      "arena_cost_yuan": round(total, 2),
                      "illustrative_savings_yuan": round(baseline - total, 2),
                      "lost_output_value_yuan": round(net_output_loss, 2),
                      "energy_plus_output_loss_yuan": round(total + net_output_loss, 2)},
            "latest_spot": {"day": latest_spot_day,
                            "prices": self.public_spot[latest_spot_day]}
            if latest_spot_day else None,
            "recent_events": self.market.events[-24:],
        }

    def export(self) -> dict:
        return {"snapshot": self.snapshot(), "spot_rules": self.spot_rules,
                "authority":"shared-sequential-dc-v1",
                "physical_rows":plain_records(self.physical.rows),
                "interval_ledger":deepcopy(self._training_room.interval_ledger),
                "events": self.market.events,
                "public_spot": self.public_spot, "commands": self.commands}
