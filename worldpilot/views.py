"""Allowlisted HTTP projections; economic replay records remain internal."""
from copy import deepcopy

VIEWS = {"public", "trade", "enterprise", "organizer"}
ROOM_FIELDS = ("id", "delivery_day", "revision", "started", "closed", "steps", "scripted_opponent",
               "practice", "parent_room_id", "clock", "completed", "rules_version")
ORDER_FIELDS = ("id", "actor", "side", "hour", "price_yuan_per_mwh", "quantity_mwh", "remaining_mwh", "status")
TRADE_FIELDS = ("id", "hour", "side", "quantity_mwh", "price_yuan_per_mwh", "counterparty", "delivery_day")
HOURLY_FIELDS = ("hour", "forecast_mwh", "contract_mwh", "planned_meter_mwh", "uncovered_mwh", "open_quantity_mwh", "available_mwh")
LEDGER_FIELDS = ("step", "meter_mwh", "contract_mwh", "contract_cash_yuan", "spot_cash_yuan", "cash_yuan",
                 "reference_price_yuan_per_mwh", "price_yuan_per_mwh")
TOTAL_FIELDS = ("cash_yuan", "contract_mwh", "meter_mwh", "contract_cash_yuan", "spot_cash_yuan", "physical_cash_yuan", "contract_effect_yuan")
OWN_FIELDS = ("actor", "name", "side", "plan", "orders", "trades", "hourly", "ledger", "totals",
              "resources", "production", "actions_used", "actions_remaining")
EVENT_FIELDS = ("event_type", "id", "occurred_at_utc", "username", "actor", "revision_before", "revision_after",
                "order_id", "trade_id", "trade_ids", "hour", "side", "quantity_mwh", "price_yuan_per_mwh",
                "counterparty_actor", "initiated_by_actor", "action_context", "observation_ref", "proof_of_read",
                "plan_before", "plan_after", "exposure_before", "exposure_after", "observation")
HIDDEN_FIELDS = {"seed", "scenario", "created_order", "private_factory", "available_mw", "generation_mw",
                 "requested_mw", "unserved_mw", "meters_mwh", "before", "after", "controls", "claims",
                 "plans", "rows", "state", "config", "audit", "accounts", "factory_task_units",
                 "account_payments_yuan", "thermal_repair_step"}


def _pick(value, fields):
    return {key: deepcopy(value[key]) for key in fields if key in value} if isinstance(value, dict) else {}


def scrub_hidden(value):
    """Defense for pre-projection archives, including arbitrary old nested fields."""
    if isinstance(value, dict):
        return {key: scrub_hidden(item) for key, item in value.items() if key not in HIDDEN_FIELDS or (key == "state" and isinstance(item, str))}
    if isinstance(value, list):
        return [scrub_hidden(item) for item in value]
    return deepcopy(value)


def public_world(value, step=None):
    out = _pick(value, ("version", "step", "time", "weather", "public_notices", "last_prices"))
    cutoff = out.get("step", 0) if step is None else step
    out["weather"] = _pick(out.get("weather"), ("cloud", "wind_factor"))
    out["last_prices"] = _pick(out["last_prices"], ("west", "central", "east")) if out.get("last_prices") is not None else None
    out["public_notices"] = [_pick(n, ("id", "kind", "effective_step", "published_step", "expected_return_step", "source"))
                             for n in out.get("public_notices", [])
                             if isinstance(n, dict) and type(n.get("published_step")) is int and n["published_step"] <= cutoff]
    return out


def forecast(value):
    out = _pick(value, ("issued_step", "kind", "issued_time", "delivery_day"))
    out["points"] = [_pick(point, ("step", "solar_mw", "wind_mw")) for point in value.get("points", [])]
    return out


def aggregate_history(rows, step, dt=.25):
    return [{"step": row["step"], "total_supply_mw": sum(row["generation_mw"].values()),
             "total_requested_mw": sum(row["requested_mw"].values()),
             "total_unserved_mwh": sum(row["unserved_mw"].values()) * dt,
             "prices_yuan_per_mwh": _pick(row["prices_yuan_per_mwh"], ("west", "central", "east"))}
            for row in rows if row["step"] < step]


def sanitize_exposure(value):
    if value is None:
        return None
    out = _pick(value, ("realized_spot_mwh", "planned_uncovered_mwh"))
    out["hourly"] = [_pick(row, HOURLY_FIELDS) for row in value.get("hourly", [])]
    return scrub_hidden(out)


def sanitize_observation(value, actor):
    out = _pick(value, ("revision", "step"))
    if "public_world" in value:
        out["public_world"] = public_world(value["public_world"], out.get("step", 0))
    if "forecast" in value:
        out["forecast"] = forecast(value["forecast"])
    if "book" in value:
        out["book"] = [_pick(order, ("id", "actor", "actor_name", "source", "side", "hour", "price_yuan_per_mwh",
                                    "quantity_mwh", "remaining_mwh", "status")) for order in value["book"]]
    if "own_exposure" in value:
        out["own_exposure"] = sanitize_exposure(value["own_exposure"])
    if "own_state" in value and value["own_state"] is not None:
        state = scrub_hidden(_pick(value["own_state"], OWN_FIELDS))
        if "orders" in state:
            state["orders"] = [_pick(order, ORDER_FIELDS) for order in state["orders"] if order.get("actor") == actor]
        for key, fields in (("trades", TRADE_FIELDS), ("hourly", HOURLY_FIELDS), ("ledger", LEDGER_FIELDS)):
            if key in state: state[key] = [_pick(row, fields) for row in state[key]]
        if "totals" in state: state["totals"] = _pick(state["totals"], TOTAL_FIELDS)
        if "production" in state: state["production"] = _pick(state["production"], ("produced", "remaining", "task_units"))
        if "actor" in state:
            state["actor"] = actor
        if "plan" in state:
            state["plan"] = _pick(state["plan"], ("factory_mw",) if actor == "factory" else ("battery_mw",) if actor == "battery" else ())
        # Resource/production ownership is enforced even for older saved observations.
        if actor != "factory": state.pop("production", None)
        resource_fields = ("stored_mwh", "capacity_mwh", "efficiency") if actor == "battery" else ("reservoir_m3", "capacity_m3") if actor == "hydro" else ()
        if "resources" in state: state["resources"] = _pick(state["resources"], resource_fields)
        out["own_state"] = state
    return out


def sanitize_event(event, actor):
    out = scrub_hidden(_pick(event, EVENT_FIELDS))
    if "observation" in event:
        out["observation"] = sanitize_observation(event["observation"], actor)
    if "observation_ref" in out:
        out["observation_ref"] = _pick(out["observation_ref"], ("version", "source"))
    for key in ("exposure_before", "exposure_after"):
        if key in out: out[key] = sanitize_exposure(out[key])
    for key in ("plan_before", "plan_after"):
        if key in out:
            out[key] = _pick(out[key], ("factory_mw",) if actor == "factory" else ("battery_mw",) if actor == "battery" else ())
    return out


def project(snapshot, view):
    """Select a workspace without elevating the caller's actor permissions."""
    if view is None:
        return snapshot
    common = _pick(snapshot, ("account", "room", "actors", "viewer", "disclaimer"))
    common["view"] = view
    if view == "organizer":
        common.update(_pick(snapshot, ("public_world", "organizer")))
    elif view == "public":
        common.update(_pick(snapshot, ("public_world", "forecast", "history")))
    elif view == "trade":
        common.update(_pick(snapshot, ("public_world", "book")))
        own = snapshot["own"]
        common["own"] = _pick(own, ("actor", "name", "side", "orders", "trades", "actions_used", "actions_remaining"))
        common["own"]["hourly"] = [_pick(row, ("hour", "available_mwh", "contract_mwh")) for row in own["hourly"]]
    elif view == "enterprise":
        common.update(_pick(snapshot, ("public_world", "forecast", "history", "own", "review", "result")))
    return common
