"""Transaction-local arrival execution for opt-in rooms.

The caller owns a private room candidate and journals the top-level consumed
frontier. Internal events never append additional room commands. No actor task
or thread is created. This adapter alone is not a human HTTP admission gate.
"""
from datetime import date, timedelta

from .core import MarketError
from .npc_beliefs import public_beliefs
from .npc_arrivals import ArrivalQueue, attendance_times, preparation_delay, POINT, CLOSE
from .npc_controller import _declaration, _revise_plan, assess_delivery_plan, trace_plan_block
from .npc_schedule import EnterpriseState, profile_for_room
from .npc_production import prepare_factory_plan


def initialize_day(room):
    room.npc_arrival_queue = ArrivalQueue(room.seed, room.trading_day)
    room.npc_arrival_cursor = 0
    room.npc_arrival_budgets = {}
    if not hasattr(room, "npc_states"):
        room.npc_states = {}
    if not room.npc_enabled or not room.market.is_trading_day or room.earliest_delivery is None:
        return
    for actor_id in sorted(room._active_ai()):
        actor = room.participants[actor_id]
        profile = profile_for_room(room, actor_id)
        for index, at in enumerate(attendance_times(room.seed, room.trading_day, actor_id, profile)):
            event_id = f"{room.trading_day}:{actor_id}:attention:{index}"
            room.npc_arrival_queue.push(at, event_id, actor_id, "attention")


def _eligible(room):
    first = room.earliest_delivery
    return (() if first is None else tuple(first + timedelta(days=index)
            for index in range((room.month_end - first).days + 1)))


def _may_act(room, actor_id):
    actor = room.participants.get(actor_id)
    return (actor is not None and actor.claimable and
            not room.seats[actor_id].is_human and room.npc_enabled and
            room.started and not room.finished and room.market.is_trading_day and
            40 <= room.current_point < 60)


def drain(room, target, before_tie=None):
    """Consume within the current published physical interval only.

    Tick callers use the last microsecond BEFORE the next physical boundary.
    Timed callers use their captured authoritative ingress frontier. Public
    physical information is never advanced just to service an arrival.
    """
    queue = room.npc_arrival_queue
    if queue.day != room.trading_day.isoformat() or not 40 <= room.current_point < 60:
        raise ValueError("arrival day or physical interval is not active")
    if type(target) is not int or not queue.cursor <= target < (room.current_point - 39) * POINT:
        raise ValueError("arrival frontier exceeds published physical interval")
    placed = 0
    while (event := queue.pop_due(target, before_tie)) is not None:
        if not _may_act(room, event.actor_id):
            continue
        if event.kind == "attention":
            placed += _attention(room, event)
        elif event.kind == "plan_day":
            _plan_day(room, event)
        elif event.kind == "submit_batch":
            placed += _submit(room, event)
        else:
            raise ValueError("unsupported scheduled enterprise event")
    queue.seal(target, before_tie)
    room.npc_arrival_cursor = target
    return placed


def _attention(room, event):
    actor_id = event.actor_id
    profile = profile_for_room(room, actor_id)
    state = room.npc_states.setdefault(actor_id, EnterpriseState(actor_id))
    if not state.attend(profile, room.trading_day, room.current_point):
        return 0
    remaining = room.rules.max_monthly_actions - room.market.actions_used(actor_id)
    if remaining <= 0:
        state.status = "quota_exhausted"
        trace_plan_block(room, actor_id, profile, remaining, "quota_exhausted")
        return 0
    eligible = _eligible(room)
    placed = _revise_plan(room, actor_id, eligible, profile, state, remaining)
    remaining = room.rules.max_monthly_actions - room.market.actions_used(actor_id)
    room.npc_arrival_budgets[event.event_id] = remaining - min(profile.reserve_actions, remaining // 4)
    for day in state.select_maturities(eligible, remaining, profile.reserve_actions):
        # A skipped date has not been assessed. A later attendance may retry
        # it with a new budget; its queue identity must belong to that attendance.
        event_id = f"{event.event_id}:plan:{day}"
        at = event.at + preparation_delay(room.seed, room.trading_day, actor_id, event_id)
        if at < CLOSE:
            room.npc_arrival_queue.push(at, event_id, actor_id, "plan_day",
                                       {"day": day.isoformat(), "budget": event.event_id})
    return placed


def _plan_day(room, event):
    actor_id = event.actor_id
    payload = event.payload()
    day = date.fromisoformat(payload["day"])
    state = room.npc_states[actor_id]
    if day.isoformat() in state.attempted_maturities or day not in _eligible(room):
        return
    remaining = room.rules.max_monthly_actions - room.market.actions_used(actor_id)
    profile = profile_for_room(room, actor_id)
    if remaining <= 0 or room.npc_arrival_budgets[payload["budget"]] <= 0:
        trace_plan_block(room, actor_id, profile, remaining,
                         "quota_exhausted" if remaining <= 0 else "reserved_action_budget", day)
        return
    prepare_factory_plan(room, actor_id, day, profile, state)
    orders = assess_delivery_plan(room, actor_id, day, profile, remaining)
    state.attempted_maturities.add(day.isoformat())
    if not orders:
        return
    rows = [{**order, "delivery_day": day.isoformat()} for order in orders]
    intent = state.intent_id(day, rows)
    at = event.at + preparation_delay(room.seed, room.trading_day, actor_id, intent)
    if at < CLOSE:
        room.npc_arrival_budgets[payload["budget"]] -= int(room.rules.count_submit)
        room.npc_arrival_queue.push(at, f"submit:{intent}", actor_id, "submit_batch",
            {"day": day.isoformat(), "trading_day": room.trading_day.isoformat(),
             "budget": payload["budget"],
             "intent": intent, "orders": rows,
             "observation": {"trading_day": room.trading_day.isoformat(),
                             "point": room.current_point, "arrival_microseconds": event.at,
                             "public_beliefs": [b.export() for b in public_beliefs(room, day)]}})


def _submit(room, event):
    payload = event.payload()
    actor_id, state = event.actor_id, room.npc_states[event.actor_id]
    if payload["trading_day"] != room.trading_day.isoformat():
        raise ValueError("scheduled declaration crossed its trading day")
    day = date.fromisoformat(payload["day"])
    if day not in _eligible(room):
        return 0
    if payload["intent"] in state.accepted_intents:
        return 0
    orders = [{**row, "delivery_day": date.fromisoformat(row["delivery_day"])}
              for row in payload["orders"]]
    try:
        # Quotes retain their recorded observation; only current authority,
        # exposure and quota are revalidated. No silent fresh-price recompute.
        for order in orders:
            room._validate_position(actor_id, order["side"], day,
                                    order["period"], order["quantity_mwh"])
        results = room.market.submit_batch(actor_id, orders)
    except MarketError as error:
        room.npc_arrival_budgets[payload["budget"]] += int(room.rules.count_submit)
        room.trace(actor_id, "ai", "enterprise_batch", payload["observation"],
                   {"delivery_day": payload["day"], "orders": payload["orders"]},
                   {"accepted": False, "reason_code": str(error)},
                   {"policy_id": "enterprise-arrivals-v1", "arrival_microseconds": event.at})
        return 0
    state.accept(payload["intent"], [order.id for order in results])
    room.trace(actor_id, "ai", "enterprise_batch", payload["observation"],
               {"delivery_day": payload["day"], "orders": payload["orders"]},
               {"accepted": True, "order_ids": [order.id for order in results]},
               {"policy_id": "enterprise-arrivals-v1", "arrival_microseconds": event.at})
    return len(results)
