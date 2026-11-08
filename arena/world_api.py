"""Permission views and commands on the sole TrainingRoom repository."""
from copy import deepcopy
from dataclasses import asdict
from datetime import date, timedelta
from decimal import Decimal
from hmac import compare_digest
from secrets import token_urlsafe
from uuid import uuid4
from .management import Management
from .room import TrainingRoom, token_hash
from .config import load_rules_for_date

VIEWS = {"public", "trade", "enterprise", "organizer"}
SCENARIOS = {"normal", "cloudy", "outage", "congested", "tight", "light_load"}


def admin(account):
    if account["role"] not in {"admin", "super_admin"}:
        raise PermissionError("本账号没有组织者权限")


def identity(room, rid, account, data):
    token = Management.room_token(data, rid, account["username"])
    if account["role"] in {"admin", "super_admin"}: return token, None
    from .enterprise_identity import owned_units, select_unit
    units = owned_units(room, rid, account, token)
    if len(units) > 1 and account.get("_require_unit") and account.get("_active_unit") is None:
        raise PermissionError("请明确选择本次操作的交易单元")
    seat = select_unit(units, account.get('_active_unit'))
    if seat is None and (account.get("room_id") != rid or room.started):
        raise PermissionError("本账号未加入指定房间")
    return token, seat


def resolve(server, rid, account, data):
    if not isinstance(rid, str) or len(rid) != 12 or not rid.isalnum(): raise FileNotFoundError("房间不存在")
    if rid not in server.ROOMS:
        path = server.ROOM_DATA / (rid + ".json")
        if not path.exists(): raise FileNotFoundError("房间不存在")
        if account["role"] == "member" and account.get("room_id") != rid and rid not in account.get("room_assignments", {}):
            import json
            raw = json.loads(path.read_text(encoding="utf-8"))
            digest = token_hash(Management.room_token(data, rid, account["username"]))
            if not any(c.get("type") == "join" and c.get("token_digest") == digest for c in raw.get("commands", [])):
                raise PermissionError("本账号未加入指定房间")
        raise server.RoomRestoring(server.request_room_restore(rid))
    room = server.ROOMS[rid]; token, seat = identity(room, rid, account, data)
    if seat and room.seats[seat].token_digest != token_hash(token):
        from .enterprise_identity import owned_units, rotate_units
        units = owned_units(room, rid, account, token)
        def rotate(candidate):
            rotate_units(candidate, units, token)
        server._clock_candidate(room, rid, rotate, freeze_on_operation_error=False)
    room.room_id, room.record_decisions = rid, True
    return room


def revision(room): return len(room.commands) + len(room.market.events)


def metrics(room, seat):
    w = room.world_snapshot(seat); result = dict(w.get("own_totals", {}))
    result["statement_total_yuan"] = w.get("own_statement_totals", {}).get("cumulative_known_yuan", 0)
    result["realized_spot_mwh"] = sum(r["meter_mwh"] - r["contract_mwh"] for r in w.get("own_ledger", []))
    result.update(w.get("production") or {})
    return result


def market_state(room):
    """Contract-market availability; pausing time does not close a valid window."""
    if room.finished:
        return "completed"
    if not room.started:
        return "waiting"
    if room.clock.phase != "trading":
        return room.clock.phase
    if room.rules.trading_weekdays_only and room.trading_day.weekday() >= 5:
        return "non_trading_day"
    if room.earliest_delivery is None:
        return "no_delivery_window"
    return "open"


def snapshot(server, rid, room, account, data, view, query, *, issue_observation=True, include_review_events=True):
    token, seat = identity(room, rid, account, data)
    value = query.get("delivery_day", [None]); value = value[0] if isinstance(value, list) else value
    target = date.fromisoformat(value) if value else room.earliest_delivery or room.month_end
    if not room.start_day <= target <= room.training_end_day: raise ValueError("交割日超出本场范围")
    # The organizer view needs only the teacher-safe book manifest and adjustment
    # counts. Member and public views must never receive those room-wide fields.
    world = room.world_snapshot(seat if view == "enterprise" else None,
                                organizer=(view == "organizer"),
                                history_limit=96 if view == "organizer" else None)
    world["last_prices"] = dict(room.physical.rows[-1]["prices_yuan_per_mwh"]) if room.physical.rows else None
    # Issue the requested delivery-day weather projection from current knowledge,
    # never from a simulated future trajectory or from another participant's plan.
    from .public_forecast import delivery_forecast
    world['forecast'] = delivery_forecast(room, target)
    out = {"account": Management.public_account(account), "viewer": {"actor": seat, "name": room.seats[seat].name if seat else None},
           "room": {"id": rid, "delivery_day": target.isoformat(), "start_day": room.start_day.isoformat(),
                    "trading_day": room.trading_day.isoformat(), "training_end_day": room.training_end_day.isoformat(),
                    "month_end": room.month_end.isoformat(), "current_month_end": room.month_end.isoformat(),
                    "earliest_delivery": room.earliest_delivery.isoformat() if room.earliest_delivery else None,
                    "revision": revision(room), "started": room.started, "completed": room.finished,
                    "is_trading_day": not room.rules.trading_weekdays_only or room.trading_day.weekday() < 5,
                    "market_state": market_state(room), "closed": market_state(room) != "open", "steps": room.current_point,
                    "total_physical_steps": ((room.training_end_day - room.start_day).days + 1) * 96,
                    "committed_physical_steps": len(room.physical.rows), "clock": room.clock.snapshot(),
                    "clock_cursor": room.clock_cursor(),
                    "rules_version": room.rules.version, "scripted_opponent": room.npc_enabled,
                    "practice": getattr(room, "practice", False), "parent_room_id": getattr(room, "parent_room_id", None)},
           "public_world": {k: deepcopy(world.get(k)) for k in ("step", "time", "weather", "public_notices", "last_prices")},
           "forecast": deepcopy(world.get("forecast", {})),
           "history": deepcopy(world.get("history", []))}
    if view == "organizer":
        out.update(history_total=len(room.physical.rows), history_limit=96,
                   history_omitted=max(0, len(room.physical.rows)-len(out["history"])))
    if view != "public":
        from .subject_selection import catalog
        out["actors"] = [{**row, "node": room.seats[row["unit_ids"][0]].zone,
                          "claimed": not row["available"],
                          "claimable": row["available"] and not room.started and account.get("mode") == "self"}
                         for row in catalog(room)]
    if seat:
        from .enterprise_identity import owned_units
        from .subject_selection import describe
        out["units"] = [{"id": u, "name": room.seats[u].name, **describe(room.seats[u])}
                        for u in owned_units(room, rid, account, token)]
    if view in {"trade", "enterprise"} and seat:
        terminal = room.snapshot(token, target, unit_id=seat,
                                 issue_observation=False)
        own = terminal["own"]
        out["own"] = {"actor": seat, "name": room.seats[seat].name, "side": room.seats[seat].side,
                      "kind": room.seats[seat].kind, "archetype": room.seats[seat].archetype,
                      "actions_used": own["actions_used"], "actions_remaining": own["actions_remaining"],
                      "orders": deepcopy(own["orders"]), "trades": deepcopy(terminal["query_data"]["trades"])}
        if view == "enterprise":
            hourly = []
            for h in range(24):
                f = room._forecast(seat, target, h); position = room._position(seat, target, h)
                planned = room.planned_meter_hourly(seat, target, h)
                opens = [o for o in room.market.orders_for(target, h) if o.agent_id == seat and o.status == "open"]
                hourly.append({"hour": h, "forecast_mwh": f, "planned_meter_mwh": planned, "contract_mwh": position,
                               "uncovered_mwh": planned - position, "open_quantity_mwh": sum(o.remaining_mwh for o in opens),
                               "available_buy_mwh": (own.get("available_buy_mwh") or [0.] * 24)[h],
                               "available_sell_mwh": (own.get("available_sell_mwh") or [0.] * 24)[h]})
            out["own"].update(hourly=hourly, ledger=deepcopy(world.get("own_ledger", [])),
                              totals=deepcopy(world.get("own_totals", {})), resources=deepcopy(world.get("resources", {})),
                              statement_totals=deepcopy(world.get("own_statement_totals", {})),
                              settlement_adjustments=deepcopy(world.get("own_settlement_adjustments", [])),
                              initial_contracts=deepcopy(world.get("own_initial_contracts", [])),
                              financial_status=deepcopy(world.get("financial_status", {})),
                              portfolio_clients=deepcopy(own.get("portfolio_clients", [])),
                              production=deepcopy(world.get("production")), production_summary=deepcopy(own.get("production")),
                              telemetry=deepcopy(own.get('telemetry')),
                              plan={"mode": room.production[seat].plans.get(target, "normal") if seat in room.production else None,
                                    "can_shift_load": (0 < room.production[seat].profile["flex_hours"] < 24 and room.production[seat].profile["fixed_share"] < 1 and room.production[seat].load_factor > 0) if seat in room.production else None,
                                    "recovery_capacity_mwh": room.production[seat].recovery_capacity_mwh() if seat in room.production else None,
                                    "available_fraction": room.generation_plans.get((seat, target), 1.), "battery_mw": room.battery_plans.get(seat, 0)})
            from .enterprise_identity import owned_units
            company_units = owned_units(room, rid, account, token)
            if len(company_units) > 1:
                from .generation_portfolio import company_statement, describe_portfolio
                portfolio = next(p for p in room.generation_portfolios.values() if set(p.unit_ids) == set(company_units))
                out["own"]["generation_company"] = {**describe_portfolio(portfolio, room.participants, room.physical.assets),
                    "statement": company_statement(room, company_units, seat, world.get("own_ledger", []))}
            if room.participants[seat].kind == "retailer":
                from .retail_contracts import statement
                out["own"]["retail_statement"] = statement(room, seat, world.get("own_ledger", []))
            out["review"] = (server.decision_store().member_review(rid, seat, room.pending_decisions)
                             if include_review_events else {"events": [], "evidence_scope": "complete_original_records"})
            out["review"].update(contract_impacts=room.contract_impacts(seat) if room.finished else [],
                             retry={"state": "created" if getattr(room, "practice_room_id", None) else "available" if room.finished else "unavailable",
                                       "room_id": getattr(room, "practice_room_id", None)})
            parent = getattr(room, "parent_room_id", None)
            if room.finished and parent in server.ROOMS:
                previous, current = metrics(server.ROOMS[parent], seat), metrics(room, seat)
                out["review"]["comparison"] = {"parent_room_id": parent, "previous": previous, "current": current,
                    "difference_cash_yuan": current.get("cash_yuan", 0) - previous.get("cash_yuan", 0),
                    "difference_statement_yuan": float(Decimal(str(current["statement_total_yuan"])) -
                                                       Decimal(str(previous["statement_total_yuan"])))}
    if view == "organizer":
        store = server.decision_store()
        audit = store.recent_summaries(rid, limit=30)
        audit_total = store.summary(rid)["total"]
        claims = {}
        for a in data["accounts"].values():
            if a["role"] != "member": continue
            try: _, s = identity(room, rid, a, data)
            except PermissionError: continue
            if s: claims[a["username"]] = s
        from .data_center_cooling import public_options
        out["organizer"] = {"config": {"seed": room.seed, "scenario": public_options(room.physical_options,room.physical.step),
                                       "start_day": room.start_day.isoformat(), "end_day": room.training_end_day.isoformat()},
                            "state": {"step": room.physical.step, "generation": deepcopy(room.physical.generator_state),
                                      "production": deepcopy(room.physical.production_state), "batteries": deepcopy(room.physical.batteries)},
                            "assets": world.get("assets"), "claims": claims,
                            "rows": room.physical.rows[-4:], "ledger": room.interval_ledger[-4:],
                            "row_count": len(room.physical.rows), "ledger_count": len(room.interval_ledger),
                            "opening_contract_counterparty": room.opening_contract_counterparty,
                            "initial_contracts": deepcopy(world.get("initial_contracts", [])),
                            "settlement_adjustments": deepcopy(world.get("settlement_adjustments", [])),
                            "financial_status": deepcopy(world.get("financial_status", {})),
                            "finalized_months": deepcopy(room.finalized_months),
                            "audit": audit, "audit_total": audit_total,
                            "audit_shown": len(audit), "audit_limit": 30,
                            "audit_omitted": max(0, audit_total-len(audit)),
                            "audit_pending_index": len(room.pending_decisions),
                            "audit_scope": "recent_summaries_full_evidence_in_teacher_zip",
                            "retry": {"state": "created" if getattr(room, "practice_room_id", None) else "available" if room.finished else "unavailable",
                                      "room_id": getattr(room, "practice_room_id", None)}}
    if seat and issue_observation:
        from hashlib import sha256
        import json, zlib
        raw = json.dumps(out, sort_keys=True, ensure_ascii=False, allow_nan=False).encode()
        version = sha256(raw).hexdigest()
        room.observed_snapshots[version] = (seat, zlib.compress(raw))
        room.observed_snapshots.move_to_end(version)
        while len(room.observed_snapshots) > 128: room.observed_snapshots.popitem(last=False)
        out["observation_version"] = version
    return out


def create(server, data, account, body):
    admin(account)
    allowed = {"delivery_day", "seed", "scenario", "scripted_opponent", "horizon_days", "training_end_day", "clock"}
    if not isinstance(body, dict) or set(body) - allowed: raise ValueError("invalid or unknown fields")
    if data.get("room_id") and not resolve(server, data["room_id"], account, data).finished: raise ValueError("当前房间尚未完成")
    delivery = date.fromisoformat(body["delivery_day"]); rules = load_rules_for_date(delivery)
    start = delivery - timedelta(days=rules.earliest_delivery_offset_days); scenario = body.get("scenario", "normal")
    if scenario not in SCENARIOS: raise ValueError("invalid scenario")
    rid = uuid4().hex[:12]; horizon = body.get("horizon_days", None if body.get("training_end_day") else 1)
    end = date.fromisoformat(body["training_end_day"]) if body.get("training_end_day") else None
    if end is not None and end < delivery: raise ValueError("训练结束日期不得早于首个交割日")
    if type(body.get("scripted_opponent", True)) is not bool: raise ValueError("NPC开关须为布尔值")
    if end is None and horizon == 1 and rules.trading_weekdays_only and start.weekday() >= 5:
        raise ValueError("单交割日训练的起始交易日不能是休市日，请选择工作日交易日的D+2交割日期")
    physical_options = {"scenario": scenario, "npc_enabled": body.get("scripted_opponent", True),
                        "synthetic_mixed_generation": True}
    if physical_options["npc_enabled"]:
        physical_options["npc_attention_protocol"] = "staggered-baseline-v1"
    room = TrainingRoom(rules, start, server.strict_int(body.get("seed", 42)),
                        token_hash(Management.room_token(data, rid, account["username"])), token_hash(token_urlsafe(24)),
                        clock_options=body.get("clock", {"mode":"timed", "preparation_seconds":60, "auto_continue":True}), horizon_days=server.strict_int(horizon) if horizon is not None else None,
                        training_end_day=end,
                        physical_options=physical_options)
    room.managed, room.room_id, room.record_decisions = True, rid, True
    server.save_room(rid, room); server.ROOMS[rid] = room; data["room_id"] = rid
    for a in data["accounts"].values():
        if a["role"] == "member":
            if a.get("room_id") and a.get("seat_id"):
                from .enterprise_identity import record_assignment
                record_assignment(a, a["room_id"])
            a["room_id"], a["seat_id"] = rid, None
            a.pop("portfolio_id", None)
    server.MANAGEMENT.save(data)
    return rid, room


def practice(server, rid, room, data, account):
    admin(account)
    if not room.finished: raise ValueError("请先完成原局")
    if getattr(room, "practice_room_id", None): raise ValueError("本题练习已创建")
    new_id = uuid4().hex[:12]
    clone = TrainingRoom(room.rules, room.start_day, room.seed,
                         token_hash(Management.room_token(data, new_id, account["username"])), token_hash(token_urlsafe(24)),
                         room.scenario_controls, {s: m.profile for s, m in room.production.items()}, room.generation_snapshot,
                         [asdict(r) for r in room.roster], room.roster_settings, room.month_preset, room.spot_rules,
                         {k: room.clock.export()[k] for k in ("mode", "trading_seconds", "delivery_seconds_per_step")},
                         training_end_day=room.training_end_day, physical_options=room.physical_options)
    clone.practice, clone.parent_room_id = True, rid; clone.managed, clone.room_id, clone.record_decisions = True, new_id, True
    for a in data["accounts"].values():
        if a["role"] != "member": continue
        try: _, seat = identity(room, rid, a, data)
        except PermissionError: continue
        if seat:
            from .enterprise_identity import owned_units
            source_units = owned_units(room, rid, a, Management.room_token(data, rid, a["username"]))
            source_portfolio = next((p for p in room.generation_portfolios.values() if set(p.unit_ids) == set(source_units)), None)
            a.setdefault("room_assignments", {})[rid] = {"seat_id": source_units[0],
                "portfolio_id": source_portfolio.id if source_portfolio else None}
            if source_portfolio:
                a["portfolio_id"] = source_portfolio.id
                clone.assign_generation_portfolio(source_portfolio.id, a["name"], token_hash(Management.room_token(data, new_id, a["username"])), room.seats[seat].telemetry_mode)
            else:
                a.pop("portfolio_id", None)
                clone.assign_seat(seat, a["name"], token_hash(Management.room_token(data, new_id, a["username"])), room.seats[seat].telemetry_mode)
            a["room_id"], a["seat_id"] = new_id, seat
            from .enterprise_identity import record_assignment
            record_assignment(a, new_id)
    candidate = deepcopy(room); candidate.practice_room_id = new_id
    files = [server.ROOM_DATA / (new_id + ".json"), server.ROOM_DATA / (rid + ".json"), server.MANAGEMENT.path]
    backups = {p: p.read_bytes() if p.exists() else None for p in files}
    try:
        server.save_room(new_id, clone); server.save_room(rid, candidate)
        data["room_id"] = new_id; server.MANAGEMENT.save(data)
    except Exception:
        for p, old in backups.items():
            if old is None: p.unlink(missing_ok=True)
            else:
                tmp = p.with_suffix(".rollback.tmp"); tmp.write_bytes(old); tmp.replace(p)
        raise
    server.ROOMS[new_id] = clone
    room.practice_room_id = new_id
    return new_id, clone


def act(server, rid, room, account, data, action, body):
    fields = {"claim": {"actor"}, "orders": {"hour", "side", "quantity_mwh", "price_yuan_per_mwh", "delivery_day"},
              "cancel": {"order_id"}, "plan": {"mode", "available_fraction", "battery_mw", "delivery_day"},
              "advance": {"steps"}, "start": set(), "clock-pause": set(), "clock-resume": set(),
              "clock-step": set(), "clock-end-trading": set(), "ai-round": set()}
    extra = {"revision", "observation_version"}
    if action in {"orders", "cancel"}: extra.add("request_id")
    if action in {"start", "clock-step", "clock-end-trading", "advance"}:
        extra.add("expected_cursor")
    if action not in fields or set(body) - fields[action] - extra:
        raise ValueError("invalid or unknown fields")
    token, seat = identity(room, rid, account, data)
    if action == "claim":
        if account["role"] != "member" or account.get("mode") != "self" or seat: raise PermissionError("请由组织者分配主体，或使用已开放自选的成员账号")
        candidate, accounts = deepcopy(room), deepcopy(data)
        member = accounts["accounts"][account["username"]]
        target = server.assign_company(candidate, member, body["actor"], token_hash(token))
        member["room_id"], member["seat_id"] = rid, target
        from .enterprise_identity import record_assignment
        record_assignment(member, rid)
        from .assignment_commit import commit
        commit(server, rid, candidate, accounts)
        room.__dict__.clear(); room.__dict__.update(candidate.__dict__)
        server.ROOMS[rid] = room
        data.clear(); data.update(accounts)
        account.update(member)
        account["_active_unit"] = target
        return
    if action in {"start", "clock-pause", "clock-resume", "clock-step", "clock-end-trading", "advance", "ai-round"}:
        admin(account)
        if action in {"start", "clock-step", "clock-end-trading", "advance"} and "expected_cursor" in body:
            server.check_progress_cursor(room, body)
        if action == "start": server._start_room_clock(room, rid, room.clock_cursor())
        elif action in {"clock-pause", "clock-resume"}: server._change_room_clock(room, rid, action.split("-")[-1])
        elif action == "clock-end-trading": server._end_clock_trading(room, rid)
        elif action == "clock-step":
            if room.clock.running: raise ValueError("请先暂停时钟")
            server._advance_clock_once(room, rid)
        else:
            if room.clock.running: raise ValueError("请先暂停时钟")
            def progress(candidate):
                if action == "ai-round": candidate.ai_round()
                elif body.get("steps") == 1: candidate.advance_tick()
                elif body.get("steps") == 96: candidate.advance_day()
                else: raise ValueError("steps must be 1 or 96")
                candidate.clock.reset_interval()
            server._clock_candidate(room, rid, progress)
        return
    if not seat: raise PermissionError("请选择或分配本人主体")
    if room.clock.error:
        raise ValueError("clock stopped after a processing error; inspect the saved room")
    target = date.fromisoformat(body.get("delivery_day", (room.earliest_delivery or room.month_end).isoformat()))
    observation = room.client_observation(seat, body.get("observation_version"), room.decision_observation(seat, target, body.get("hour")))
    if server.arrival_metadata() is not None:
        observation["server_arrival"] = server.arrival_metadata()
    request_identity = server.request_receipts.identity("world", action, body)
    event_start = len(room.market.events)
    def mutate(candidate):
        if action == "orders": candidate.submit(seat, body["side"], target, server.strict_int(body["hour"]), server.strict_number(body["price_yuan_per_mwh"]) / 1000, server.strict_number(body["quantity_mwh"]))
        elif action == "cancel": candidate.cancel(seat, server.strict_int(body["order_id"]))
        elif action == "plan":
            if "mode" in body: candidate.set_production_plan(seat, target, body["mode"])
            elif "available_fraction" in body: candidate.set_generation_plan(seat, target, server.strict_number(body["available_fraction"]))
            elif "battery_mw" in body: candidate.set_battery_plan(seat, server.strict_number(body["battery_mw"]))
            else: raise ValueError("invalid plan")
        else: raise ValueError("unknown action")
        server.request_receipts.record(candidate, seat, request_identity, action,
                                       event_start, server.arrival_metadata())
        candidate.trace(seat, "human", action, observation, {k: v for k, v in body.items() if k not in {"revision", "observation_version"}}, {"accepted": True, "market_event_index_after": len(candidate.market.events)})
    server._clock_candidate(room, rid, mutate, freeze_on_operation_error=False)


def handle_request(method, parts, query, body, account, directory=None, *, server_module=None):
    if server_module is None:
        from . import server
    else:
        server = server_module
    view = query.get("view", ["enterprise"]); view = view[0] if isinstance(view, list) and len(view) == 1 else view
    if not isinstance(view, str) or view not in VIEWS: raise ValueError("unknown world view")
    if view == "organizer": admin(account)
    if method == "GET" and len(parts) == 5 and parts[:3] == ["api", "world", "rooms"] and parts[4] == "review-export":
        if view != "enterprise": raise ValueError("本人复盘导出须使用企业视图")
        with server.ROOM_LOCK, server.MANAGEMENT_LOCK:
            from .assignment_commit import recover
            recover(server)
            data = server.MANAGEMENT.read(); account = {**data["accounts"][account["username"]], "_active_unit": account.get("_active_unit"), "_require_unit": account.get("_require_unit", False)}
            rid = parts[3]; room = resolve(server, rid, account, data); server._drain_room_clock(rid, room)
            _, seat = identity(room, rid, account, data)
            if not seat: raise PermissionError("请选择或分配本人主体")
            exported = snapshot(server, rid, room, account, data, view, query,
                                issue_observation=False, include_review_events=False)
            store = server.decision_store(); boundary = store.capture_prefix(rid)
            pending = tuple(deepcopy(record) for record in room.pending_decisions
                            if record["room_id"] == rid and record["seat_id"] == seat)
        # The authoritative financial state and immutable evidence prefix are
        # captured together. Decode complete originals outside global room/login
        # locks; concurrent later actions cannot change this export's boundary.
        own = exported["own"]
        exported["review"]["events"] = store.member_decisions(rid, seat, pending,
            rowid_cutoff=boundary["decision_rowid"])
        return 200, {"room_id": rid, "actor": seat,
            "scope": "本人完整原始决策证据及结果；不证明阅读，不推断动机",
            "capture_boundary": {"decision_rowid": boundary["decision_rowid"], "revision": exported["room"]["revision"]},
            "review": exported["review"],
            "financial": {"status": own["financial_status"], "totals": own["totals"],
                "statement_totals": own["statement_totals"], "initial_contracts": own["initial_contracts"],
                "settlement_adjustments": own["settlement_adjustments"], "ledger": own["ledger"]}}
    with server.ROOM_LOCK, server.MANAGEMENT_LOCK:
        from .assignment_commit import recover
        recover(server)
        data = server.MANAGEMENT.read(); account = {**data["accounts"][account["username"]], "_active_unit": account.get("_active_unit"), "_require_unit": account.get("_require_unit", False)}
        if parts == ["api", "world", "rooms"] and method == "POST":
            rid, room = create(server, data, account, body); return 201, snapshot(server, rid, room, account, data, view, query)
        value = query.get("room_id", [account.get("room_id") if account["role"] == "member" else data.get("room_id")]); default = value[0] if isinstance(value, list) else value
        rid = parts[3] if len(parts) >= 4 and parts[:3] == ["api", "world", "rooms"] else default
        if not rid: return 200, {"account": Management.public_account(account), "room": None}
        room = resolve(server, rid, account, data)
        action = parts[4] if len(parts) == 5 else None; status = 200
        request_identity = None
        seat = None
        if method == "POST" and action == "receipt-status":
            _, seat = identity(room, rid, account, data)
            if not seat: raise PermissionError("请选择或分配本人主体")
            return 200, {"request_receipt": server.request_receipts.status(room, seat, body.get("request_id"))}
        if method == "POST" and isinstance(body, dict):
            request_identity = server.request_receipts.identity("world", action, body)
            if request_identity is not None:
                _, seat = identity(room, rid, account, data)
                if not seat: raise PermissionError("请选择或分配本人主体")
                receipt = server.request_receipts.lookup(room, seat, request_identity)
                if receipt is not None:
                    return 200, {**snapshot(server, rid, room, account, data, view, query),
                                 "request_receipt": receipt, "request_replayed": True}
        if method == "POST":
            server.validate_trade_admission(room, action)
        server._drain_room_clock(rid, room)
        if method == "POST":
            if not action or not isinstance(body, dict): raise ValueError("invalid room action")
            live_trade = action in {"orders", "cancel"}
            if not live_trade and body.get("revision") != revision(room):
                return 409, {"error": "stale revision"}
            if action == "retry":
                if set(body) - {"revision"}: raise ValueError("invalid or unknown fields")
                rid, room = practice(server, rid, room, data, account); status = 201
            else: act(server, rid, room, account, data, action, body)
        elif method != "GET" or action: raise ValueError("unknown request")
        payload = snapshot(server, rid, room, account, data, view, query)
        if request_identity is not None:
            payload["request_receipt"] = server.request_receipts.lookup(room, seat, request_identity)
            payload["request_replayed"] = False
        return status, payload
