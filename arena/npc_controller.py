"""Room adapter for explicit, participant-local enterprise plans.

Reconstruction candidate. Forecasts are synthetic beliefs derived from published
prices and own production plans, never unreleased physical outcomes.
"""
from datetime import timedelta
from hashlib import sha256
from math import floor

from .core import MarketError
from .npc_schedule import EnterpriseState, profile_for
from .npc_utility import HedgeObservation, PriceLoadScenario, choose_hedge


def _trade_cash(room, actor, day, hour):
    if not hasattr(room, "_npc_cash"):
        room._npc_cash, room._npc_cash_cursor = {}, 0
    if room._npc_cash_cursor > len(room.market.trades):
        raise ValueError("NPC trade ledger moved backwards")
    for trade in room.market.trades[room._npc_cash_cursor:]:
        for trader, sign in ((trade.buyer_id, 1), (trade.seller_id, -1)):
            key = (trader, trade.delivery_day, trade.period)
            room._npc_cash[key] = room._npc_cash.get(key, 0.) + sign * trade.quantity_mwh * trade.price * 1000
    room._npc_cash_cursor = len(room.market.trades)
    return room._npc_cash.get((actor, day, hour), 0.)


def _declaration(room, actor_id, day, hour, profile, remaining, *, replacing=False):
    actor = room.participants[actor_id]
    planned = room.planned_meter_hourly(actor_id, day, hour)
    position = room._position(actor_id, day, hour)
    side = actor.side if actor.side in {"buy", "sell"} else "buy" if planned >= position else "sell"
    gap = max(0., planned - position) if side == "buy" else max(0., position - planned)
    if gap < .001:
        return None
    own = [order for order in room.market.orders_for(day, hour)
           if order.agent_id == actor_id and order.status == "open" and order.side == side]
    working = 0. if replacing else sum(order.remaining_mwh for order in own)
    if gap - working < .001:
        return None
    reference = room._public_hour_price_reference(hour)
    uncertainty = min(.06, .006 + .002 * (day - room.trading_day).days)
    # Stable participant-local belief, never a future realized market value.
    digest = sha256(f"{room.seed}:{actor_id}:{day}:{hour}:belief".encode()).digest()
    belief = (int.from_bytes(digest[:8], "big") / (2**64 - 1) * 2 - 1) * uncertainty * .6
    reference = min(room.rules.spot_price_max, max(room.rules.spot_price_min, reference + belief))
    premium = profile.risk_aversion * uncertainty
    reservation = reference + (premium if side == "buy" else -premium)
    # A reservation is a walk-away bound, not the actual quote. Leave half the
    # risk budget as economic surplus; utility must still approve the whole plan.
    quote = reference + (premium * .5 if side == "buy" else -premium * .5)
    price = min(room.rules.fusion_price_max, max(room.rules.fusion_price_min, quote))
    price = round(price, 4)
    _base_q, base_cash = room.contract_book.terms(actor_id, day, hour)
    cash = base_cash + _trade_cash(room, actor_id, day, hour)
    scenarios = tuple(PriceLoadScenario(probability, (planned * load / 4,) * 4,
                        (min(room.rules.spot_price_max, max(room.rules.spot_price_min,
                             reference + offset * uncertainty)),) * 4)
                      for probability, load, offset in ((.2, .90, -1), (.6, 1., 0), (.2, 1.10, 1)))
    # Quoted volume is a meaningful fraction of the remaining enterprise gap.
    # The optional minimum never exceeds a genuine residual smaller than 1 MWh.
    limit = min(gap, working + room.rules.max_order_quantity_mwh)
    subject_type = ("exempt_generator" if actor.kind == "generator" and actor.archetype == "hydro"
                    else "generator" if actor.kind == "generator" else "user")
    observation = HedgeObservation(side, subject_type,
        (position / 4,) * 4, (cash / 4,) * 4, scenarios, price, limit,
        working_same_side_mwh=working, risk_aversion=profile.risk_aversion,
        minimum_quantity_mwh=min(1., max(.001, (gap - working) * .01)),
        min_contract_price=0.0,
        max_contract_price=room.rules.fusion_price_max)
    choice = choose_hedge(observation, room.spot_rules, actions_remaining=remaining)
    quantity = floor((choice.quantity_mwh + 1e-10) * 1000) / 1000
    if quantity < observation.minimum_quantity_mwh:
        return None
    if not replacing:
        try:
            room._validate_position(actor_id, side, day, hour, quantity)
        except MarketError:
            return None
    return {"delivery_day": day, "period": hour, "side": side,
            "price": price, "quantity_mwh": quantity}


def run_enterprise_round(room, round_number):
    earliest = room.earliest_delivery
    if (not room.npc_enabled or earliest is None or not room.started or room.finished or
            not room.market.is_trading_day or not 40 <= room.current_point < 60):
        return 0
    if not hasattr(room, "npc_states"):
        room.npc_states = {}
    eligible = tuple(earliest + timedelta(days=i) for i in range((room.month_end - earliest).days + 1))
    actors = sorted(room._active_ai(), key=lambda actor: sha256(
        f"{room.seed}:{room.trading_day}:{room.current_point}:{actor}".encode()).digest())
    placed = 0
    for actor_id in actors:
        actor = room.participants[actor_id]
        profile = profile_for(room.seed, actor_id, actor.kind)
        state = room.npc_states.setdefault(actor_id, EnterpriseState(actor_id))
        if not state.attend(profile, room.trading_day, room.current_point):
            continue
        remaining = room.rules.max_monthly_actions - room.market.actions_used(actor_id)
        if remaining <= 0:
            state.status = "quota_exhausted"
            continue
        declaration_budget = remaining - min(profile.reserve_actions, remaining // 4)
        for day in state.select_maturities(eligible, remaining, profile.reserve_actions):
            if declaration_budget <= 0:
                break
            orders = [order for hour in range(room.rules.periods_per_day)
                      if (order := _declaration(room, actor_id, day, hour, profile, remaining))]
            state.attempted_maturities.add(day.isoformat())
            if not orders:
                continue
            serializable = [{**order, "delivery_day": day.isoformat()} for order in orders]
            intent = state.intent_id(day, serializable)
            if intent in state.accepted_intents:
                continue
            try:
                results = room.market.submit_batch(actor_id, orders)
            except MarketError as error:
                room.trace(actor_id, "ai", "enterprise_batch", {},
                    {"delivery_day": day.isoformat(), "orders": serializable},
                    {"accepted": False, "reason_code": str(error)},
                    {"policy_id": "enterprise-reconstruction-v1"})
                continue
            state.accept(intent, [order.id for order in results])
            remaining -= int(room.rules.count_submit)
            declaration_budget -= int(room.rules.count_submit)
            placed += len(results)
            room.trace(actor_id, "ai", "enterprise_batch", {},
                {"delivery_day": day.isoformat(), "orders": serializable},
                {"accepted": True, "order_ids": [order.id for order in results]},
                {"policy_id": "enterprise-reconstruction-v1"})
    return placed
