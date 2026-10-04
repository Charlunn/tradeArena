"""Authenticated HTTP adapter for isolated synthetic-world pilot rooms."""
from copy import deepcopy
from dataclasses import asdict
from datetime import date, datetime, timezone
from hashlib import sha256
import json
import math
from pathlib import Path
from secrets import token_hex
from threading import RLock

from arena.core import MarketError
from arena.training_clock import TrainingClock
from .world_training import WorldTrainingSession
from .world import ASSET_NODES
from . import views

ACTORS = ("factory", "thermal", "hydro", "solar", "wind", "battery", "residents", "external")
SCENARIOS = {"normal", "cloudy", "outage", "congested", "tight", "light_load"}
_stores, _stores_lock = {}, RLock()


class ApiError(Exception):
    def __init__(self, status, message): self.status, self.message = status, message


class Store:
    def __init__(self, directory):
        self.directory, self.lock, self.rooms = Path(directory), RLock(), {}
        self.directory.mkdir(parents=True, exist_ok=True)
        raw_rooms = []
        self.unavailable = {}
        for path in self.directory.glob("*.json"):
            try:
                raw = json.loads(path.read_text(encoding="utf-8"))
                if raw["room"]["id"] != path.stem:
                    raise ValueError("room identity differs from its archive")
                if raw.get("review_schema") != 1 or not isinstance(raw.get("audit"), list):
                    raise ValueError("unsupported or missing review archive schema")
                order = raw["room"]["created_order"]
                if type(order) is not int or order < 1:
                    raise ValueError("invalid room creation order")
                raw_rooms.append((order, raw))
            except (OSError, ValueError, KeyError, TypeError) as exc:
                self.unavailable[path.stem] = type(exc).__name__
        self.next_order = max((key for key, _ in raw_rooms), default=0) + 1
        for _, raw in sorted(raw_rooms, key=lambda pair: pair[0]):
            try:
                self.rooms[raw["room"]["id"]] = {"room": raw["room"], "session": WorldTrainingSession.replay(raw["record"]),
                                                    "claims": raw["claims"], "plans": raw["plans"],
                                                    "counterfactual": raw.get("counterfactual"), "clock": TrainingClock.restore(raw["clock"]),
                                                    "audit": raw["audit"], "_observation_cache": {}}
                entry = self.rooms[raw["room"]["id"]]
                if raw.get("clock_cursor") != _cursor(entry):
                    del self.rooms[raw["room"]["id"]]
                    raise ValueError("clock and economic cursor differ")
                clock, room = entry["clock"], entry["room"]
                session = entry["session"]
                if (room["steps"] != session.world.state.step or
                        room["steps"] != len(session.ledger) or
                        (room["steps"] > 0 and not session.closed) or
                        (not room["started"] and session.commands)):
                    del self.rooms[raw["room"]["id"]]
                    raise ValueError("room progress differs from replayed physical state")
                valid = ((not room["started"] and clock.phase == "waiting" and room["steps"] == 0) or
                         (room["started"] and clock.phase == "trading" and room["steps"] == 0 and not room["closed"]) or
                         (room["started"] and clock.phase == "delivery" and room["steps"] < 96 and room["closed"]) or
                         (clock.phase == "review" and room["steps"] == 96 and room["closed"]))
                if not valid:
                    del self.rooms[raw["room"]["id"]]
                    raise ValueError("clock phase differs from physical cursor")
            except (OSError, ValueError, KeyError, TypeError, RuntimeError) as exc:
                # Preserve the archive and reject this room. Never migrate or
                # silently recompute it, and do not block unrelated rooms.
                self.unavailable[raw["room"]["id"]] = type(exc).__name__

    def save(self, rid, entry):
        raw = {"room": entry["room"], "claims": entry["claims"], "plans": entry["plans"],
               "counterfactual": entry.get("counterfactual"), "record": entry["session"].export(),
               "clock": entry["clock"].export(), "clock_cursor": _cursor(entry),
               "review_schema": 1, "audit": entry.get("audit", [])}
        path = self.directory / f"{rid}.json"; tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(raw, ensure_ascii=False, allow_nan=False), encoding="utf-8")
        tmp.replace(path)


def _store(directory):
    key = str(Path(directory).resolve())
    with _stores_lock:
        if key not in _stores: _stores[key] = Store(directory)
        return _stores[key]


def _fields(body, allowed):
    if not isinstance(body, dict) or set(body) - allowed: raise ApiError(400, "invalid or unknown fields")


def _cursor(entry):
    room = entry["room"]
    return {"steps": room["steps"], "started": room["started"], "closed": room["closed"],
            "commands": len(entry["session"].commands), "trade_step": entry["clock"].trade_step,
            "physical_step": entry["session"].world.state.step}


def _end_trading(entry):
    clock = entry["clock"]
    if clock.phase != "trading":
        raise ApiError(409, "clock is not in trading preparation")
    clock.sync("delivery", 20)
    entry["room"]["closed"] = True


def _delivery_step(entry):
    room, s = entry["room"], entry["session"]
    if room["steps"] >= 96:
        raise ApiError(409, "room is complete")
    h = s.world.state.step // 4
    controls = {"factory_mw": entry["plans"].get("factory", {}).get("factory_mw", s.factory_task_units / 24),
                "battery_mw": entry["plans"].get("battery", {}).get("battery_mw", 0.)}
    if room["scenario"] == "cloudy" and 10 <= h < 16: controls["solar_multiplier"] = .25
    if room["scenario"] == "outage" and 10 <= h < 16: controls["thermal_available"] = False
    if room["scenario"] == "congested": controls["line_capacity_multiplier"] = .3
    if room["scenario"] == "tight":
        controls["line_capacity_multiplier"] = .3
        if 10 <= h < 16: controls["thermal_available"] = False
    s.advance(**controls)
    room["steps"] += 1
    room["closed"] = True
    if room["steps"] == 96:
        entry["clock"].sync("review", 20)
        entry["counterfactual"] = {a: _counterfactual(entry, a) for a in set(entry["claims"].values())}


def _clock_step(entry):
    clock = entry["clock"]
    if clock.phase == "trading":
        step = clock.trade_step + 1
        if step == 20:
            _end_trading(entry)
        else:
            clock.sync("trading", step)
    elif clock.phase == "delivery":
        _delivery_step(entry)
    else:
        raise ApiError(409, "clock is not in an active phase")
    clock.reset_interval()


def _drain_clock(store, rid):
    entry = store.rooms[rid]
    if not entry["clock"].running:
        return
    candidate = deepcopy(entry)
    if not candidate["clock"].due():
        return
    try:
        previous_phase = candidate["clock"].phase
        previous_physical_step = candidate["room"]["steps"]
        _clock_step(candidate)
        # A preparation tick changes only the operational clock. Keep the
        # public revision stable so a participant's open order form stays
        # valid across harmless countdown steps. Phase changes and physical
        # delivery still invalidate stale observations.
        if (candidate["clock"].phase != previous_phase or
                candidate["room"]["steps"] != previous_physical_step):
            candidate["room"]["revision"] += 1
        store.save(rid, candidate)
        candidate["clock"].published()
        store.rooms[rid] = candidate
    except Exception as exc:
        # Candidate economics never become visible after a failed save/step.
        entry["clock"].pause()
        entry["clock"].error = type(exc).__name__


def tick_clocks(directory):
    """Server worker entry; do not load archived rooms merely to start clocks."""
    key = str(Path(directory).resolve())
    with _stores_lock:
        store = _stores.get(key)
    if store is not None:
        with store.lock:
            for rid in list(store.rooms):
                _drain_clock(store, rid)


def _admin(account):
    if account.get("role") not in {"admin", "super_admin"}: raise ApiError(403, "administrator access required")


def _public_account(account):
    return {k: account.get(k) for k in ("username", "name", "role", "mode", "seat_id", "room_id", "enabled")}


def _actor(account, entry):
    return entry["claims"].get(account.get("username"))


def _forecast(s, actor, hour):
    points = s.initial_forecast["points"][hour * 4:hour * 4 + 4]
    if actor == "factory": return s.factory_task_units / 24
    if actor == "battery": return 10.
    if actor == "hydro": return 30.
    if actor == "thermal": return 100.
    if actor == "solar": return sum(p["solar_mw"] for p in points) / 4
    if actor == "wind": return sum(p["wind_mw"] for p in points) / 4
    return 0.


def _utc_now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _exposure(actor, hourly, ledger):
    spot = sum(row["accounts"][actor]["meter_mwh"] - row["accounts"][actor]["contract_mwh"]
               for row in ledger if actor in row["accounts"])
    uncovered = sum(row["uncovered_mwh"] for row in hourly)
    return {"realized_spot_mwh": round(spot, 6),
            "planned_uncovered_mwh": round(uncovered, 6),
            "hourly": [{k: row[k] for k in ("hour", "forecast_mwh", "contract_mwh", "planned_meter_mwh",
                                               "uncovered_mwh", "open_quantity_mwh")}
                       for row in hourly]}


def _observation_fields(entry, snapshot):
    observation = {"revision": entry["room"]["revision"], "step": entry["room"]["steps"]}
    for key in ("public_world", "forecast", "book"):
        if key in snapshot:
            observation[key] = deepcopy(snapshot[key])
    if "own" in snapshot:
        observation["own_state"] = deepcopy(snapshot["own"])
    exposure = snapshot.get("review", {}).get("exposure")
    if exposure is not None:
        observation["own_exposure"] = deepcopy(exposure)
    return observation


def _observation_ref(entry, account, actor, snapshot, cache=True):
    """Account-bound reference to the public/own fields actually delivered."""
    if actor is None or snapshot.get("view") == "organizer":
        return None
    room = entry["room"]
    observation = _observation_fields(entry, snapshot)
    content = json.dumps({"room_id": room["id"], "username": account.get("username"), "actor": actor,
                          "observation": observation}, sort_keys=True,
                         ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    version = sha256(content.encode("utf-8")).hexdigest()[:24]
    if cache:
        records = entry.setdefault("_observation_cache", {})
        records[version] = {"username": account.get("username"), "actor": actor,
                            "observation": deepcopy(observation)}
        while len(records) > 64:
            del records[next(iter(records))]
    return version


def _action_observation(entry, account, actor, version):
    cache = entry.setdefault("_observation_cache", {})
    cached = cache.get(version) if isinstance(version, str) else None
    if cached and cached["username"] == account.get("username") and cached["actor"] == actor:
        return {"version": version, "source": "published_snapshot",
                "proof_of_read": False, **views.sanitize_observation(cached["observation"], actor)}
    view = _snapshot(entry, account, issue_observation=False)
    observation = _observation_fields(entry, view)
    return {"version": _observation_ref(entry, account, actor, view, cache=False),
            "source": "server_reconstructed", "proof_of_read": False, **observation}


def _passive_observation(entry, username, actor, store):
    account = {"username": username, "role": "member"}
    cache = entry.setdefault("_observation_cache", {})
    for version, cached in reversed(list(cache.items())):
        obs = cached.get("observation", {})
        if (cached.get("username") == username and cached.get("actor") == actor and
                obs.get("revision") == entry["room"]["revision"] and obs.get("step") == entry["room"]["steps"]):
            return {"version": version, "source": "published_snapshot", "proof_of_read": False,
                    **views.sanitize_observation(obs, actor)}
    return _action_observation(entry, account, actor, None)


def _own_result_metrics(entry, actor):
    session, room = entry["session"], entry["room"]
    ledger = [row["accounts"][actor] for row in session.ledger if actor in row["accounts"]]
    cash = round(sum(row["cash_yuan"] for row in ledger), 6)
    # Settlement rows use the east node as the common contract reference.
    contract_effect = round(sum(row["accounts"][actor]["contract_cash_yuan"] -
                                row["accounts"][actor]["contract_mwh"] * row["reference_price_yuan_per_mwh"]
                                for row in session.ledger if actor in row["accounts"]), 6)
    meter = round(sum(row["meter_mwh"] for row in ledger), 6)
    contracts = round(sum(row["contract_mwh"] for row in ledger), 6)
    result = {"cash_yuan": cash, "contract_effect_yuan": contract_effect,
              "meter_mwh": meter, "realized_spot_mwh": round(meter - contracts, 6),
              "plan": deepcopy(entry["plans"].get(actor, {}))}
    if actor == "factory":
        produced, remaining = session.world.state.produced, session.world.state.production_remaining
        penalty = remaining * 800
        result.update(produced=produced, remaining=remaining,
                      undelivered_penalty_yuan=penalty,
                      contribution_yuan=produced * 650 - cash - penalty)
    return result


def _contract_impacts(entry, actor, actual_cash):
    session = entry["session"]
    impacts = []
    for trade in session.market.trades:
        if actor not in (trade.buyer_id, trade.seller_id) or trade.delivery_day != session.delivery_day:
            continue
        sign = 1 if trade.buyer_id == actor else -1
        hour = trade.period
        rows = [session.ledger[i] for i, physical in enumerate(session.world.rows)
                if physical["step"] // 4 == hour]
        if not rows:
            continue
        reference = sum(row["reference_price_yuan_per_mwh"] for row in rows) / len(rows)
        effect = sign * trade.quantity_mwh * (trade.price * 1000 - reference)
        impacts.append({"trade_id": trade.id, "order_id": trade.buy_order_id if sign > 0 else trade.sell_order_id,
                        "hour": hour, "side": "buy" if sign > 0 else "sell",
                        "quantity_mwh": trade.quantity_mwh, "price_yuan_per_mwh": trade.price * 1000,
                        "reference_price_yuan_per_mwh": round(reference, 6),
                        "effect_yuan": round(effect, 6),
                        "cash_without_this_contract_yuan": round(actual_cash - effect, 6),
                        "interpretation": "Fixed actual physical path; not a whole-market counterfactual or optimal strategy."})
    return impacts


def _snapshot(entry, account, store=None, view=None, *, issue_observation=True):
    room, s = entry["room"], entry["session"]
    actor, admin = _actor(account, entry), account.get("role") in {"admin", "super_admin"}
    if view is not None and view not in views.VIEWS:
        raise ApiError(400, "unknown world view")
    if view == "organizer":
        _admin(account)
    if not admin and actor is None and (room["started"] or room.get("practice")):
        raise ApiError(403, "not a participant in this room")
    claimed = {v: k for k, v in entry["claims"].items()}
    public = s.world.observe()
    public = views.public_world(public, room["steps"])
    if room["scenario"] in {"outage", "tight"} and room["steps"] >= 41:
        notices = public.setdefault("public_notices", [])
        event = {"id": "teacher-thermal-outage", "kind": "thermal_outage", "effective_step": 40,
                 "published_step": 41, "expected_return_step": 64, "source": "teacher_scenario"}
        if not any(n.get("id") == event["id"] for n in notices): notices.append(event)
    book = []
    for o in s.market.orders.values():
        if o.status == "open":
            book.append({"id": o.id, "actor": o.agent_id, "actor_name": _actor_name(o.agent_id, room),
                         "source": "participant" if o.agent_id in claimed else "script", "side": o.side, "hour": o.period,
                         "price_yuan_per_mwh": o.price * 1000, "quantity_mwh": o.quantity_mwh,
                         "remaining_mwh": o.remaining_mwh, "status": o.status})
    orders = [{"id": o.id, "actor": o.agent_id, "side": o.side, "hour": o.period,
               "price_yuan_per_mwh": o.price * 1000, "quantity_mwh": o.quantity_mwh,
               "remaining_mwh": o.remaining_mwh, "status": o.status}
              for o in s.market.orders.values() if actor is not None and o.agent_id == actor]
    trades = [{"id": t.id, "hour": t.period, "side": "buy" if t.buyer_id == actor else "sell",
               "quantity_mwh": t.quantity_mwh, "price_yuan_per_mwh": t.price * 1000,
               "counterparty": _actor_name(t.seller_id if t.buyer_id == actor else t.buyer_id, room),
               "delivery_day": t.delivery_day.isoformat()}
              for t in s.market.trades if actor is not None and actor in (t.buyer_id, t.seller_id)]
    ledger = []
    for i, x in enumerate(s.ledger):
        a = x["accounts"].get(actor) if actor else None
        if a: ledger.append({"step": s.world.rows[i]["step"], "meter_mwh": a["meter_mwh"], "contract_mwh": a["contract_mwh"],
                             "contract_cash_yuan": a["contract_cash_yuan"], "spot_cash_yuan": a["spot_cash_yuan"],
                             "cash_yuan": a["cash_yuan"], "reference_price_yuan_per_mwh": x["reference_price_yuan_per_mwh"], "price_yuan_per_mwh": s.world.rows[i]["prices_yuan_per_mwh"][ASSET_NODES[actor]]})
    hourly = []
    if actor:
        for h in range(24):
            net = sum(t.quantity_mwh * (1 if t.buyer_id == actor else -1) for t in s.market.trades
                      if t.period == h and actor in (t.buyer_id, t.seller_id))
            reserved = sum(o.remaining_mwh for o in s.market.orders.values()
                           if o.agent_id == actor and o.period == h and o.status == "open")
            q = net
            # Signed planned/forecast meter, not realized future supply. Open
            # quotes reserve capacity but are not accepted financial hedges.
            planned = (entry["plans"].get("factory", {}).get("factory_mw", s.factory_task_units / 24)
                       if actor == "factory" else entry["plans"].get("battery", {}).get("battery_mw", 0.)
                       if actor == "battery" else -_forecast(s, actor, h))
            hourly.append({"hour": h, "forecast_mwh": _forecast(s, actor, h), "contract_mwh": q,
                           "planned_meter_mwh": planned, "uncovered_mwh": planned - q,
                           "open_quantity_mwh": reserved,
                           "available_mwh": math.floor(max(0., _forecast(s, actor, h) * 1.5 - abs(net) - reserved) * 1000) / 1000})
    totals = {"cash_yuan": sum(x["cash_yuan"] for x in ledger), "contract_mwh": sum(x["contract_mwh"] for x in ledger),
              "meter_mwh": sum(x["meter_mwh"] for x in ledger),
              "contract_cash_yuan": sum(x["contract_cash_yuan"] for x in ledger),
              "spot_cash_yuan": sum(x["spot_cash_yuan"] for x in ledger)}
    physical_cash = sum(x["meter_mwh"] * x["price_yuan_per_mwh"] for x in ledger)
    totals.update(physical_cash_yuan=physical_cash,
                  contract_effect_yuan=sum(x["contract_cash_yuan"] - x["contract_mwh"] * x["reference_price_yuan_per_mwh"] for x in ledger))
    own = {"actor": actor, "name": _actor_name(actor, room) if actor else None, "side": _side(actor),
           "plan": entry["plans"].get(actor, {}), "actions_used": s.market.actions_used(actor) if actor else 0,
           "actions_remaining": max(0, s.rules.max_monthly_actions - s.market.actions_used(actor)) if actor else 0,
           "orders": orders, "trades": trades, "hourly": hourly, "ledger": ledger, "totals": totals}
    if actor == "factory": own["production"] = {"produced": s.world.state.produced, "remaining": s.world.state.production_remaining, "task_units": s.factory_task_units}
    if actor == "battery":
        own["resources"] = {"stored_mwh": s.world.state.battery_mwh,
                            "capacity_mwh": s.world.battery_limit_mwh,
                            "efficiency": s.world.battery_efficiency}
    if actor == "hydro":
        own["resources"] = {"reservoir_m3": s.world.state.reservoir_m3,
                            "capacity_m3": s.world.reservoir_limit_m3}
    exposure = _exposure(actor, hourly, s.ledger) if actor else None
    history = views.aggregate_history(s.world.rows, room["steps"], s.world.dt)
    claimable = [a for a in ACTORS if a not in {"residents", "external"} and not (a == "thermal" and room["scripted_opponent"])]
    actors = [{"id": a, "name": _actor_name(a, room),
               "side": _side(a), "node": ASSET_NODES[a],
               "claimable": a in claimable, "claimed": a in claimed, "scripted": a == "thermal" and room["scripted_opponent"],
               "description": _actor_description(a)} for a in ACTORS]
    out = {"account": _public_account(account),
           "room": {**views._pick(room, views.ROOM_FIELDS), "clock": entry["clock"].snapshot(), "completed": room["steps"] == 96, "rules_version": s.rules.version}, "actors": actors, "public_world": public,
           "forecast": {**views.forecast(s.initial_forecast), "delivery_day": room["delivery_day"],
                        "issued_time": f"{room['delivery_day']}T00:00:00+08:00"}, "book": book, "own": own, "history": history,
           "disclaimer": "Synthetic teaching CfD; not V6 settlement. Cost dispatch is not strategic bidding."}
    out["viewer"] = {"actor": actor, "name": own["name"], "side": own["side"], "organizer": admin}
    if room["steps"] == 96:
        own_result = {"cash_yuan": totals["cash_yuan"], "meter_mwh": totals["meter_mwh"]}
        if actor == "factory":
            produced = s.world.state.produced
            remaining = s.world.state.production_remaining
            penalty = remaining * 800
            own_result.update(produced=produced, remaining=remaining, undelivered_penalty_yuan=penalty,
                              contribution_yuan=produced * 650 - totals["cash_yuan"] - penalty)
        out["result"] = {"own": own_result,
                         "public_balance_yuan": s.report()["cash_balance_yuan"],
                         "counterfactual": (entry.get("counterfactual") or {}).get(actor) if actor else None}
    if actor is not None or admin:
        claimed_members = set(entry["claims"])
        matching_child = next((candidate for candidate in (store.rooms.values() if store else [])
                               if candidate["room"].get("parent_room_id") == room["id"]), None)
        retry_eligible = bool(room["steps"] == 96 and not room.get("practice") and entry["claims"] and
                              "battery" not in entry["claims"].values())
        retry = {"allowed": bool(admin and retry_eligible),
                 "state": "created" if matching_child else
                         "available" if retry_eligible else "not_available",
                 "room_id": matching_child["room"]["id"] if matching_child and account.get("username") in claimed_members or matching_child and admin else None,
                 "parent_room_id": room.get("parent_room_id")}
        own_events = [views.sanitize_event(event, actor) for event in entry.get("audit", [])
                      if actor is not None and event.get("username") == account.get("username") and event.get("actor") == actor]
        impacts = _contract_impacts(entry, actor, totals["cash_yuan"]) if actor is not None and room["steps"] == 96 else []
        comparison = None
        if room.get("practice") and room["steps"] == 96 and store:
            parent = store.rooms.get(room.get("parent_room_id"))
            if parent and actor in parent["claims"].values() and account.get("username") in parent["claims"]:
                previous = _own_result_metrics(parent, actor)
                current = _own_result_metrics(entry, actor)
                comparison = {"parent_room_id": room["parent_room_id"], "previous": previous, "current": current,
                              "difference_cash_yuan": round(current["cash_yuan"] - previous["cash_yuan"], 6),
                              "interpretation": "Same seed and exogenous scenario; strategy replay comparison, not a fair competition score."}
        review = {"schema_version": 1, "events": own_events, "contract_impacts": impacts,
                  "exposure": {"realized_spot_mwh": exposure["realized_spot_mwh"],
                               "planned_uncovered_mwh": exposure["planned_uncovered_mwh"],
                               "hourly": exposure["hourly"]} if exposure else None,
                  "retry": retry, "comparison": comparison}
        out["review"] = review
    # Privileged values are constructed only for an explicitly authorized view.
    if view == "organizer":
        out["organizer"] = {"config": {**deepcopy(room), "factory_task_units": s.factory_task_units,
                                        "rules_version": s.rules.version},
                            "state": asdict(s.world.state), "claims": deepcopy(entry["claims"]),
                            "plans": deepcopy(entry["plans"]), "rows": deepcopy(s.world.rows),
                            "ledger": deepcopy(s.ledger), "audit": deepcopy(entry.get("audit", [])),
                            "result": s.report(), "retry": deepcopy(out.get("review", {}).get("retry"))}
    else:
        out = views.scrub_hidden(out)
    out = views.project(out, view)
    out["observation_version"] = _observation_ref(entry, account, actor, out) if issue_observation else None
    return out


def _side(actor):
    if actor in {"factory", "residents"}: return "buy"
    if actor in {"solar", "wind", "hydro", "thermal", "external"}: return "sell"
    return "both" if actor == "battery" else None


def _actor_name(actor, room):
    if actor == "thermal" and room["scripted_opponent"]: return "脚本火电"
    return {"factory": "工厂", "thermal": "火电", "hydro": "水电", "solar": "光伏", "wind": "风电",
            "battery": "储能", "residents": "居民负荷", "external": "外部电源"}.get(actor, "合成资产")


def _actor_description(actor):
    return {"factory": "合成工厂负荷；任务与生产计划仅向本企业公开。",
            "thermal": "东部合成火电，最大100 MW，可能故障；固定成本调度，不是战略现货报价。",
            "hydro": "中部合成水电，最大30 MW；发电消耗水库库存，入流与固定水头影响可供电量。",
            "solar": "西部100 MW合成光伏，发电随日照和云量变化，夜间无光伏发电。",
            "wind": "西部35 MW合成风电，实际可用功率随风力系数变化。",
            "battery": "中部40 MWh储能，初始20 MWh，充放功率±10 MW；双向效率各90%。",
            "residents": "中部合成居民背景负荷，不开放认领，计量与工厂分开。",
            "external": "东部有限外部供电，最大50 MW，不开放认领。"}[actor]


def handle_request(method, parts, query, body, account, directory):
    """Dispatch one authenticated request and return (HTTP status, JSON payload)."""
    try:
        if not isinstance(account, dict): raise ApiError(401, "authentication required")
        requested_view = (query or {}).get("view")
        if isinstance(requested_view, list):
            requested_view = requested_view[0] if len(requested_view) == 1 else "invalid"
        if requested_view is not None and (not isinstance(requested_view, str) or requested_view not in views.VIEWS):
            raise ApiError(400, "unknown world view")
        if requested_view == "organizer": _admin(account)
        store = _store(directory)
        with store.lock:
            for clock_rid in list(store.rooms):
                _drain_clock(store, clock_rid)
            if method == "GET" and parts == ["api", "world"]:
                rid = (query or {}).get("room_id")
                if isinstance(rid, list): rid = rid[0] if rid else None
                if rid:
                    e = store.rooms.get(rid)
                    if not e:
                        if rid in store.unavailable: raise ApiError(503, "该房间记录无法在当前代码下恢复；原记录已保留，请使用原版本查看。")
                        raise ApiError(404, "room not found")
                    return 200, _snapshot(e, account, store, requested_view)
                candidates = list(reversed(store.rooms))
                if account.get("role") in {"admin", "super_admin"}:
                    rid = next(iter(candidates), None)
                else:
                    rid = next((candidate for candidate in candidates
                                if _actor(account, store.rooms[candidate]) is not None), None)
                    if rid is None:
                        rid = next((candidate for candidate in candidates
                                    if not store.rooms[candidate]["room"]["started"] and
                                    not store.rooms[candidate]["room"].get("practice")), None)
                    if rid is None and store.rooms:
                        raise ApiError(403, "no accessible world room")
                if rid is None:
                    return 200, {"account": _public_account(account), "room": None, "unavailable_rooms": sorted(store.unavailable) if account.get("role") in {"admin", "super_admin"} else []}
                return 200, {**_snapshot(store.rooms[rid], account, store, requested_view), "unavailable_rooms": sorted(store.unavailable) if account.get("role") in {"admin", "super_admin"} else []}
            if method == "POST" and parts == ["api", "world", "rooms"]:
                _admin(account); _fields(body, {"delivery_day", "seed", "scenario", "scripted_opponent", "clock"})
                if any(e["room"]["steps"] < 96 for e in store.rooms.values()): raise ApiError(409, "finish the current world room first")
                day_value = body.get("delivery_day", "2026-10-03")
                if not isinstance(day_value, str): raise ApiError(400, "invalid delivery day")
                day = date.fromisoformat(day_value); seed = body.get("seed", 42)
                scenario, scripted = body.get("scenario", "normal"), body.get("scripted_opponent", True)
                if type(seed) is not int or not 0 <= seed < 2**32 or not isinstance(scenario, str) or scenario not in SCENARIOS or type(scripted) is not bool: raise ApiError(400, "invalid room options")
                rid = token_hex(6); created_order = store.next_order
                task = 480. if scenario == "light_load" else 1680.
                e = {"room": {"id": rid, "created_order": created_order, "delivery_day": day.isoformat(), "seed": seed, "scenario": scenario,
                    "revision": 0, "started": False, "closed": False, "steps": 0, "scripted_opponent": scripted,
                    "practice": False, "parent_room_id": None},
                    "session": WorldTrainingSession(seed, day, task), "claims": {},
                    "plans": {"factory": {"factory_mw": task / 24}}, "counterfactual": None,
                    "clock": TrainingClock.from_options(body.get("clock")), "audit": [], "_observation_cache": {}}
                store.save(rid, e); store.rooms[rid] = e; store.next_order += 1
                return 201, _snapshot(e, account, store, requested_view)
            if len(parts) not in (4, 5) or parts[:2] != ["api", "world"] or parts[2] != "rooms": raise ApiError(404, "not found")
            rid, action = parts[3], parts[4] if len(parts) == 5 else None
            e = store.rooms.get(rid)
            if not e:
                if rid in store.unavailable: raise ApiError(503, "该房间记录无法在当前代码下恢复；原记录已保留，请使用原版本查看。")
                raise ApiError(404, "room not found")
            if method == "GET" and action is None: return 200, _snapshot(e, account, store, requested_view)
            if method == "POST" and action == "retry":
                _admin(account)
                _fields(body, {"revision"})
                if type(body.get("revision")) is not int or body["revision"] != e["room"]["revision"]:
                    raise ApiError(409, "stale revision")
                child = next((candidate for candidate in store.rooms.values()
                              if candidate["room"].get("parent_room_id") == rid), None)
                if child:
                    return 200, _snapshot(child, account, store, requested_view)
                if (e["room"].get("practice") or e["room"]["steps"] != 96 or not e["claims"] or
                        "battery" in e["claims"].values()):
                    raise ApiError(409, "completed source room with claimed participants required")
                if any(candidate["room"]["steps"] < 96 for candidate in store.rooms.values()):
                    raise ApiError(409, "finish the current world room first")
                source_room = e["room"]
                child_id = token_hex(6)
                task = e["session"].factory_task_units
                options = {"mode": e["clock"].mode, "trading_seconds": e["clock"].trading_seconds,
                           "delivery_seconds_per_step": e["clock"].delivery_seconds_per_step}
                child = {"room": {"id": child_id, "created_order": store.next_order,
                                   "delivery_day": source_room["delivery_day"], "seed": source_room["seed"],
                                   "scenario": source_room["scenario"], "revision": 0, "started": False,
                                   "closed": False, "steps": 0,
                                   "scripted_opponent": source_room["scripted_opponent"],
                                   "practice": True, "parent_room_id": rid},
                         "session": WorldTrainingSession(source_room["seed"],
                                                          date.fromisoformat(source_room["delivery_day"]), task),
                         "claims": deepcopy(e["claims"]),
                         "plans": {"factory": {"factory_mw": task / 24}},
                         "counterfactual": None, "clock": TrainingClock.from_options(options),
                         "audit": [], "_observation_cache": {}}
                store.save(child_id, child)
                store.rooms[child_id] = child
                store.next_order += 1
                return 201, _snapshot(child, account, store, requested_view)
            if method != "POST" or action not in {"claim", "start", "orders", "cancel", "plan", "advance", "clock-pause", "clock-resume", "clock-step", "clock-end-trading"}: raise ApiError(404, "not found")
            if e["clock"].error and action != "clock-pause":
                raise ApiError(503, "clock stopped after a processing error; inspect the saved room")
            if e["room"]["steps"] == 96: raise ApiError(409, "room is complete")
            allowed = {"claim": {"revision", "actor"}, "start": {"revision"},
                       "orders": {"revision", "side", "hour", "quantity_mwh", "price_yuan_per_mwh", "observation_version"},
                       "cancel": {"revision", "order_id", "observation_version"}, "plan": {"revision", "factory_mw", "battery_mw", "observation_version"},
                       "advance": {"revision", "steps"},
                       **{name: {"revision"} for name in ("clock-pause", "clock-resume", "clock-step", "clock-end-trading")}}
            if action not in allowed: raise ApiError(404, "not found")
            _fields(body, allowed[action])
            if type(body.get("revision")) is not int or body["revision"] != e["room"]["revision"]: raise ApiError(409, "stale revision")
            actor, admin = _actor(account, e), account.get("role") in {"admin", "super_admin"}
            c = deepcopy(e); room, s = c["room"], c["session"]
            previous_phase = c["clock"].phase
            previous_physical_step = room["steps"]
            revision_before = room["revision"]
            audit_enabled = action in {"orders", "cancel", "plan"} and actor is not None
            audit_observation = (_action_observation(c, account, actor, body.get("observation_version"))
                                 if audit_enabled else None)
            trades_before = len(s.market.trades)
            audit_detail = None
            if action == "claim":
                if account.get("role") not in {"member", "admin", "super_admin"}: raise ApiError(403, "participant access required")
                if room.get("practice"): raise ApiError(403, "practice room keeps its source participants")
                if room["started"] or account["username"] in c["claims"]: raise ApiError(409, "claim unavailable")
                a = body.get("actor"); available = [x for x in ACTORS if x not in {"residents", "external"} and not (x == "thermal" and room["scripted_opponent"])]
                if a not in available or a in c["claims"].values(): raise ApiError(409, "actor unavailable")
                c["claims"][account["username"]] = a
            elif action == "start":
                _admin(account)
                if room["started"]: raise ApiError(409, "already started")
                if not c["claims"]: raise ApiError(409, "claim a participant before starting")
                room["started"] = True
                c["clock"].begin()
                if room["scripted_opponent"]:
                    for h in range(24): s.order("thermal", "sell", h, .284, 70.)
            elif action == "orders":
                if not room["started"] or c["clock"].phase != "trading" or s.closed: raise ApiError(409, "trading is closed")
                if actor is None: raise ApiError(403, "participant required")
                h, q, p, side = body.get("hour"), body.get("quantity_mwh"), body.get("price_yuan_per_mwh"), body.get("side")
                if type(h) is not int or not 0 <= h < 24 or type(q) not in (int, float) or not math.isfinite(q) or q <= 0 or type(p) not in (int, float) or not math.isfinite(p): raise ApiError(400, "invalid order")
                if not isinstance(side, str) or (actor in {"factory", "residents"} and side != "buy") or (actor in {"solar", "wind", "hydro", "thermal", "external"} and side != "sell") or side not in {"buy", "sell"}: raise ApiError(403, "order side is not allowed for this actor")
                net = sum(t.quantity_mwh * (1 if t.buyer_id == actor else -1) for t in s.market.trades
                          if t.period == h and actor in (t.buyer_id, t.seller_id))
                reserved = sum(o.remaining_mwh for o in s.market.orders.values()
                               if o.agent_id == actor and o.period == h and o.status == "open")
                if abs(net) + reserved + q > _forecast(s, actor, h) * 1.5 + 1e-9:
                    raise ApiError(400, "quantity exceeds remaining actor forecast bound")
                order = s.order(actor, side, h, p / 1000., q)
                audit_detail = {"order_id": order.id, "side": side, "hour": h,
                                "quantity_mwh": q, "price_yuan_per_mwh": p}
            elif action == "cancel":
                if c["clock"].phase != "trading" or s.closed: raise ApiError(409, "contract window is closed")
                if actor is None: raise ApiError(403, "participant required")
                order_id = body.get("order_id")
                old_order = s.market.orders.get(order_id)
                s.cancel(actor, order_id)
                audit_detail = {"order_id": order_id,
                                "hour": old_order.period if old_order else None,
                                "side": old_order.side if old_order else None,
                                "quantity_mwh": old_order.quantity_mwh if old_order else None,
                                "price_yuan_per_mwh": old_order.price * 1000 if old_order else None}
            elif action == "plan":
                if not room["started"] or actor not in {"factory", "battery"}: raise ApiError(403, "factory or battery participant required")
                keys = {"factory": {"factory_mw"}, "battery": {"battery_mw"}}[actor]
                if set(body) - {"revision", "observation_version"} - keys: raise ApiError(400, "plan may only set own control")
                plan = c["plans"].setdefault(actor, {})
                plan_before = deepcopy(plan)
                for k in keys & set(body):
                    v = body[k]; lo, hi = (0, 84) if k == "factory_mw" else (-10, 10)
                    if type(v) not in (int, float) or not math.isfinite(v) or not lo <= v <= hi: raise ApiError(400, "invalid plan")
                    plan[k] = v
                audit_detail = {"plan_before": plan_before, "plan_after": deepcopy(plan)}
            elif action == "advance":
                _admin(account)
                if c["clock"].error:
                    raise ApiError(409, "clock stopped after a processing error; inspect the saved room")
                n = body.get("steps")
                remaining = 96 - room["steps"]
                if not room["started"] or type(n) is not int or n not in {1, 4, 96} or (n != 96 and n > remaining): raise ApiError(400, "invalid advance size")
                n = remaining if n == 96 else n
                if c["clock"].running: raise ApiError(409, "pause the clock before manual advance")
                if c["clock"].phase == "trading":
                    _end_trading(c)
                for _ in range(n):
                    _delivery_step(c)
            elif action.startswith("clock-"):
                _admin(account)
                clock = c["clock"]
                if action == "clock-pause": clock.pause()
                elif action == "clock-resume": clock.resume()
                else:
                    if clock.running: raise ApiError(409, "pause the clock before manual advance")
                    if clock.error: raise ApiError(409, "clock stopped after a processing error; inspect the saved room")
                    if action == "clock-end-trading": _end_trading(c)
                    else: _clock_step(c)
            if (not action.startswith("clock-") or
                    c["clock"].phase != previous_phase or
                    room["steps"] != previous_physical_step):
                room["revision"] += 1
            if audit_enabled and audit_detail is not None:
                post_view = _snapshot(c, account, store, issue_observation=False)
                post_exposure = (post_view.get("review") or {}).get("exposure")
                trade_delta = s.market.trades[trades_before:]
                timestamp = _utc_now()
                action_event = {"event_type": action[:-1] if action == "orders" else action,
                                "id": token_hex(8), "occurred_at_utc": timestamp,
                                "username": account.get("username"), "actor": actor,
                                "revision_before": revision_before, "revision_after": room["revision"],
                                **audit_detail,
                                "trade_ids": [trade.id for trade in trade_delta],
                                "observation_ref": {"version": audit_observation.get("version"),
                                                    "source": audit_observation.get("source")},
                                "observation": {k: deepcopy(v) for k, v in audit_observation.items()
                                                if k not in {"version", "source", "proof_of_read"}},
                                "proof_of_read": False,
                                "exposure_before": deepcopy(audit_observation.get("own_exposure")),
                                "exposure_after": deepcopy(post_exposure)}
                c.setdefault("audit", []).append(action_event)
                for trade in trade_delta:
                    own_side = "buy" if trade.buyer_id == actor else "sell"
                    c["audit"].append({"event_type": "trade", "id": token_hex(8),
                                       "occurred_at_utc": _utc_now(),
                                       "username": account.get("username"), "actor": actor,
                                       "trade_id": trade.id,
                                       "order_id": trade.buy_order_id if own_side == "buy" else trade.sell_order_id,
                                       "hour": trade.period, "side": own_side,
                                       "quantity_mwh": trade.quantity_mwh,
                                       "price_yuan_per_mwh": trade.price * 1000,
                                       "counterparty_actor": trade.seller_id if own_side == "buy" else trade.buyer_id,
                                       "revision_before": revision_before,
                                       "revision_after": room["revision"],
                                       "observation_ref": {"version": audit_observation.get("version"),
                                                           "source": audit_observation.get("source")},
                                       "proof_of_read": False})
                    claimed_by = {claimed_actor: username for username, claimed_actor in e["claims"].items()}
                    for passive_actor in (trade.buyer_id, trade.seller_id):
                        if passive_actor == actor or passive_actor not in claimed_by:
                            continue
                        passive_user = claimed_by[passive_actor]
                        passive_obs = _passive_observation(e, passive_user, passive_actor, store)
                        passive_account = {"username": passive_user, "role": "member"}
                        passive_after = _snapshot(c, passive_account, store, issue_observation=False).get("review", {}).get("exposure")
                        passive_side = "buy" if trade.buyer_id == passive_actor else "sell"
                        c["audit"].append({"event_type": "trade", "id": token_hex(8),
                                           "occurred_at_utc": _utc_now(), "username": passive_user,
                                           "actor": passive_actor, "action_context": "passive_fill",
                                           "trade_id": trade.id,
                                           "order_id": trade.buy_order_id if passive_side == "buy" else trade.sell_order_id,
                                           "hour": trade.period, "side": passive_side,
                                           "quantity_mwh": trade.quantity_mwh,
                                           "price_yuan_per_mwh": trade.price * 1000,
                                           "counterparty_actor": actor,
                                           "initiated_by_actor": actor,
                                           "revision_before": revision_before,
                                           "revision_after": room["revision"],
                                           "observation_ref": {"version": passive_obs.get("version"),
                                                               "source": passive_obs.get("source")},
                                           "observation": {k: deepcopy(v) for k, v in passive_obs.items()
                                                           if k not in {"version", "source", "proof_of_read"}},
                                           "proof_of_read": False,
                                           "exposure_before": deepcopy(passive_obs.get("own_exposure")),
                                           "exposure_after": deepcopy(passive_after)})
            store.save(rid, c)
            # Economic requests do not extend an already running deadline.
            if action in {"start", "clock-resume", "clock-step"}:
                c["clock"].published()
            store.rooms[rid] = c
            return 200, _snapshot(c, account, store, requested_view)
    except ApiError as err: return err.status, {"error": err.message}
    except (ValueError, MarketError) as err: return 400, {"error": str(err)}
    except (RuntimeError, OSError) as err: return 503, {"error": type(err).__name__}
    except Exception as err: return 500, {"error": type(err).__name__}


def _counterfactual(entry, actor):
    """Replay the same accepted contracts and physical plans without teacher shocks."""
    original = entry["session"].export()
    cf = WorldTrainingSession(original["seed"], date.fromisoformat(original["delivery_day"]), original["factory_task_units"])
    try:
        for command in original["commands"]:
            if command["type"] == "order":
                cf.order(command["actor"], command["side"], command["hour"], command["price"], command["quantity"])
            elif command["type"] == "cancel":
                cf.cancel(command["actor"], command["order_id"])
            elif command["type"] == "advance":
                controls = dict(command["controls"])
                controls.pop("solar_multiplier", None); controls.pop("thermal_available", None)
                controls.pop("line_capacity_multiplier", None)
                cf.advance(**controls)
        report = cf.report()
        normal_cash = round(report["account_payments_yuan"].get(actor, 0.), 6)
        actual_cash = round(entry["session"].report()["account_payments_yuan"].get(actor, 0.), 6)
        result = {"scenario": "normal", "available": True,
                  "normal_cash_yuan": normal_cash,
                  "actual_cash_yuan": actual_cash,
                  "difference_cash_yuan": round(actual_cash - normal_cash, 6),
                  "interpretation": "Same accepted actions under normal exogenous conditions; difference is a replay comparison, not a guaranteed price increase."}
        if actor == "factory":
            result.update(normal_produced=report["state"]["produced"],
                          actual_produced=entry["session"].world.state.produced,
                          normal_contribution_yuan=report["factory_result_yuan"],
                          actual_contribution_yuan=entry["session"].report()["factory_result_yuan"])
        return result
    except Exception:
        return {"scenario": "normal", "available": False, "reason": "counterfactual replay failed"}
