"""Room adapter for explicit, participant-local enterprise plans.

Reconstruction candidate. Forecasts are synthetic beliefs derived from published
prices and own production plans, never unreleased physical outcomes.
"""
from dataclasses import replace
from datetime import timedelta
from decimal import Decimal, ROUND_CEILING, ROUND_FLOOR
from hashlib import sha256
from math import floor

from .core import MarketError
from .npc_beliefs import public_beliefs
from .npc_schedule import EnterpriseState, profile_for_room, policy_identity
from .npc_utility import HedgeObservation, PriceLoadScenario, choose_hedge, score_hedge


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


def _declaration(room, actor_id, day, hour, profile, remaining, *, replacing=False, assessment=None):
    if assessment is not None:
        assessment.update(period=hour, reason="not_evaluated")
    actor = room.participants[actor_id]
    retail = None
    if actor.kind == "retailer":
        from .retail_contracts import terms
        retail = terms(getattr(room, "physical_options", {}).get("retail_contract"))
    planned = room.planned_meter_hourly(actor_id, day, hour)
    if assessment is not None:
        assessment["planned_meter_mwh"] = planned
    position = room._position(actor_id, day, hour)
    side = actor.side if actor.side in {"buy", "sell"} else "buy" if planned >= position else "sell"
    gap = max(0., planned - position) if side == "buy" else max(0., position - planned)
    if gap < .001:
        if assessment is not None:
            assessment["reason"] = "no_uncovered_exposure"
        return None
    own = [order for order in room.market.orders_for(day, hour)
           if order.agent_id == actor_id and order.status == "open" and order.side == side]
    working = 0. if replacing else sum(order.remaining_mwh for order in own)
    if gap - working < .001:
        if assessment is not None:
            assessment["reason"] = "covered_by_working_orders"
        return None
    published_reference = room._public_hour_price_reference(hour)
    public_belief = public_beliefs(room, day)[hour]
    reference = public_belief.reference
    uncertainty = public_belief.uncertainty
    # Stable participant-local belief, never a future realized market value.
    digest = sha256(f"{room.seed}:{policy_identity(room, actor_id)}:{day}:{hour}:belief".encode()).digest()
    belief = (int.from_bytes(digest[:8], "big") / (2**64 - 1) * 2 - 1) * uncertainty * .6
    reference = min(room.rules.spot_price_max, max(room.rules.spot_price_min, reference + belief))
    premium = profile.risk_aversion * uncertainty
    if retail and retail["mode"] == "cost_plus":
        premium = 0.  # No own procurement-price risk premium on passed costs.
    # A reservation is a walk-away bound, not the actual quote. Leave half the
    # risk budget as economic surplus; utility must still approve the whole plan.
    quote = reference + (premium * .5 if side == "buy" else -premium * .5)
    price = min(room.rules.fusion_price_max, max(room.rules.fusion_price_min, quote))
    price = round(price, 4)
    _base_q, base_cash = room.contract_book.terms(actor_id, day, hour)
    cash = base_cash + _trade_cash(room, actor_id, day, hour)
    # Final monthly recovery reference is not known during trading. The published
    # hourly curve, clipped to contract bounds, is only an explicit estimate.
    # Do not use the engine's complete fill ledger: humans only receive a recent
    # fill window, so its aggregate is not yet an equally available observation.
    estimated_contract_reference = min(room.rules.fusion_price_max, max(0., published_reference))
    # Lightweight external/test adapters may expose only an hourly plan. The
    # real room supplies its own issued shape, never future physical outcomes.
    meters = (room.planned_meter_points(actor_id,day,hour)
              if hasattr(room,'planned_meter_points') else (planned/4,)*4)
    scenarios = tuple(PriceLoadScenario(probability, tuple(meter*load for meter in meters),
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
        fallback_reference_price=estimated_contract_reference,
        min_contract_price=0.0,
        max_contract_price=room.rules.fusion_price_max,
        retail_mode=retail["mode"] if retail else None,
        retail_rate_yuan_per_mwh=retail["rate_yuan_per_mwh"] if retail else 0.)
    choice = choose_hedge(observation, room.spot_rules, actions_remaining=remaining)
    if assessment is not None:
        assessment.update(observation=observation, choice=choice,
                          reason=choice.reason, public_belief=public_belief.export())
    quantity = floor((choice.quantity_mwh + 1e-10) * 1000) / 1000
    if quantity < observation.minimum_quantity_mwh:
        if assessment is not None and choice.quantity_mwh > 0:
            assessment["reason"] = "below_quantity_precision"
        return None
    if not replacing:
        try:
            room._validate_position(actor_id, side, day, hour, quantity)
        except MarketError:
            if assessment is not None:
                assessment["reason"] = "position_limit_rejected"
            return None
    if assessment is not None:
        assessment["reason"] = "proposed_order"
    return {"delivery_day": day, "period": hour, "side": side,
            "price": price, "quantity_mwh": quantity}


def assess_delivery_plan(room, actor_id, day, profile, remaining):
    """One bounded diagnostic per assessed date, including deliberate no-order.

    Evidence describes hypothetical fills, never realized profits or confidence
    about future spot prices. Private numeric forecasts stay in the own-actor
    evidence boundary. Counts sum to the actual number of assessed periods.
    """
    orders, reasons = [], {}
    from .forecast_evidence import selected, capture
    recording = selected(room,actor_id) if hasattr(room,"physical_options") and hasattr(room,"record_decisions") else False
    evidence_assessments = []
    expected_gain = 0.
    for hour in range(room.rules.periods_per_day):
        assessment = {}
        order = _declaration(room, actor_id, day, hour, profile, remaining,
                             assessment=assessment)
        if recording:evidence_assessments.append(assessment)
        reason = assessment["reason"]
        reasons[reason] = reasons.get(reason, 0) + 1
        if order:
            orders.append(order)
            obs = assessment["observation"]
            if getattr(room, "record_decisions", False):
                baseline = score_hedge(obs, 0., room.spot_rules)
                choice = assessment["choice"]
                if baseline.objective_yuan is not None and choice.objective_yuan is not None:
                    expected_gain += baseline.objective_yuan - choice.objective_yuan
    actor = room.participants[actor_id]
    retail = None
    if actor.kind == "retailer":
        from .retail_contracts import terms
        retail = terms(getattr(room, "physical_options", {}).get("retail_contract"))
    from .weather_publication import enabled as publication_enabled
    publication_refs = ({"weather_publications": {k:v for k,v in public_beliefs(room,day)[0].export().items()
                         if "publication" in k}} if publication_enabled(room) else {})
    cooling=getattr(getattr(room,'physical',None),'cooling',None)
    cooling_refs=cooling.for_actor(actor,day) if cooling else None
    room.trace(actor_id, "ai", "enterprise_assessment",
        {"trading_day": room.trading_day.isoformat(), "point": room.current_point,
         "actions_remaining": remaining,
         **({"forecast_evidence":capture(room,actor_id,day,evidence_assessments)} if recording else {})},
        {"delivery_day": day.isoformat(), "proposed_periods": len(orders)},
        {"reason_counts": reasons,
         "reason_code": ("proposed_order" if orders else
                         next(iter(reasons)) if len(reasons) == 1 else "mixed_no_order_reasons"),
         "proposed_quantity_mwh": sum(order["quantity_mwh"] for order in orders),
         "hypothetical_objective_improvement_yuan": round(expected_gain, 4),
         "execution_confirmed": False},
        {**publication_refs,**({'temperature_cooling':cooling_refs} if cooling_refs else {}),
         "policy_id": "enterprise-decisions-v2", "company_id": policy_identity(room, actor_id),
         "attention": profile.attention, "risk_aversion": profile.risk_aversion,
         "retail_contract": retail,
         "objective": "expected_procurement_cost_plus_own_loss_tail" if retail
                      else "expected_settlement_cost_plus_loss_tail"})
    return orders


def trace_plan_block(room, actor_id, profile, remaining, reason, day=None):
    """Budget failure is a planning skip, never a fabricated 24-period review."""
    room.trace(actor_id, "ai", "enterprise_plan_blocked",
        {"trading_day": room.trading_day.isoformat(), "point": room.current_point,
         "actions_remaining": remaining},
        {"delivery_day": day.isoformat() if day else None},
        {"reason_code": reason, "assessed_periods": 0, "execution_confirmed": False},
        {"policy_id": "enterprise-decisions-v2",
         "company_id": policy_identity(room, actor_id), "attention": profile.attention})


def _visible_execution(room, actor_id, day, hour, own, observation, remaining):
    """A bounded fill at one participant-visible, external best-price level.

    This is a fresh opt-in execution policy, not a probability assigned to an
    old quote. The baseline is confirmed contracts and cash with no NEW fill.
    Only same-side continuous orders supplied by the caller may be cancelled.
    """
    if observation is None:
        return None
    side = observation.side
    opposite = [order for order in room.market.orders_for(day, hour)
                if order.status == "open" and order.market_type == "continuous"
                and order.agent_id != actor_id and order.side != side
                and order.remaining_mwh > 0.]
    if not opposite:
        return None
    best = (min if side == "buy" else max)(order.price for order in opposite)
    # Existing marketable orders already have priority. Do not cancel them to
    # recreate the same opportunity at the back of the queue.
    if any(order.price >= best if side == "buy" else order.price <= best for order in own):
        return "retain_marketable"
    charge = int(bool(own) and room.rules.count_cancel) + int(room.rules.count_submit)
    if remaining < charge:
        return None
    tick = Decimal("0.0001")
    rounding = ROUND_CEILING if side == "buy" else ROUND_FLOOR
    crossing = Decimal(str(best)).quantize(tick, rounding=rounding)
    if not Decimal(str(room.rules.fusion_price_min)) <= crossing <= Decimal(str(room.rules.fusion_price_max)):
        return None
    price = float(crossing)
    crossed = [order for order in opposite
               if (order.price <= price if side == "buy" else order.price >= price)]
    # Off-grid quotes can make one tick cross several levels. Price priority
    # still proves a best-level fill; time priority cannot do so without its
    # private queue sequence, which is not a participant-visible observation.
    if room.rules.matching_priority == "time_price" and any(order.price != best for order in crossed):
        return None
    depth = sum(order.remaining_mwh for order in opposite if order.price == best)
    cancelled = sum(order.remaining_mwh for order in own)
    # Auction orders and opposite-side orders survive this amendment and still
    # reserve their genuine gross/position capacity.
    cancelled_ids = {order.id for order in own}
    actor_orders = [order for order in room.market.orders_for(day, hour)
                    if order.agent_id == actor_id]
    working = sum(order.remaining_mwh for order in actor_orders
                  if order.status == "open" and order.side == side
                  and order.id not in cancelled_ids)
    gross = sum(order.quantity_mwh - order.remaining_mwh +
                (order.remaining_mwh if order.status == "open" and order.id not in cancelled_ids else 0.)
                for order in actor_orders)
    limit = min(observation.quantity_limit_mwh - working, depth,
                room.rules.max_order_quantity_mwh, room.rules.max_hourly_gross_mwh - gross)
    # Real rooms expose the same own forecast and position bounds as the manual
    # entry validator. Lightweight adapters still receive the final atomic check.
    if hasattr(room, "_forecast"):
        actor_side = room.participants[actor_id].side
        position = sum(observation.contracts_mwh)
        forecast = room._forecast(actor_id, day, hour)
        if side == "buy":
            ceiling = forecast * room.rules.max_user_contract_to_forecast_ratio
            limit = min(limit, ceiling - position - working)
        elif actor_side == "sell":
            floor_position = -forecast * room.rules.max_user_contract_to_forecast_ratio
            limit = min(limit, position - floor_position - working)
        elif hasattr(room, "_baseline"):
            floor_position = room._baseline(actor_id, day, hour) - forecast * .25
            limit = min(limit, position - floor_position - working)
    limit = floor((max(0., limit) + 1e-10) * 1000) / 1000
    if limit < max(.001, cancelled - 1e-9):
        return None
    # Mirror the engine's actual configured price and six-decimal trade ledger.
    # Scoring the crossing quote instead would misprice midpoint/resting fills.
    execution = (best if room.rules.execution_price == "resting" else
                 price if room.rules.execution_price == "incoming" else (best + price) / 2)
    execution = round(execution, 6)
    if not observation.min_contract_price <= execution <= observation.max_contract_price:
        return None
    observation = replace(observation, quote_price=execution,
                          quantity_limit_mwh=limit, working_same_side_mwh=0.,
                          minimum_quantity_mwh=min(observation.minimum_quantity_mwh, limit))
    baseline = score_hedge(observation, 0., room.spot_rules)
    choice = choose_hedge(observation, room.spot_rules, actions_remaining=remaining)
    quantity = floor((choice.quantity_mwh + 1e-10) * 1000) / 1000
    if quantity < max(observation.minimum_quantity_mwh, cancelled - 1e-9):
        return None  # Never trade a tiny fill for a larger useful pending plan.
    actual = score_hedge(observation, quantity, room.spot_rules)
    if baseline.objective_yuan is None or actual.objective_yuan is None:
        return None
    improvement = baseline.objective_yuan - actual.objective_yuan
    if improvement <= 1e-6:
        return None
    return improvement / 1000, {"delivery_day": day, "period": hour, "side": side,
                                "price": price, "quantity_mwh": quantity}


def _revise_plan(room, actor_id, eligible, profile, state, remaining):
    """One material amendment per attended round; retain queue position otherwise.

    This is a bounded execution policy, not continuous automated repricing.
    Opening-only firms never enter it; periodic firms allow one daily amendment,
    active firms two. Every cancelled period and replacement is charged normally.
    """
    cap = 2 if profile.attention == "active" else 1
    if profile.attention == "opening" or sum(state.revisions.values()) >= cap:
        return 0
    candidates = []
    visible = getattr(room, "physical_options", {}).get("npc_execution_protocol") == "visible-book-v1"
    for day in eligible:
        if day.isoformat() not in state.attempted_maturities:
            continue
        for hour in range(room.rules.periods_per_day):
            own = [order for order in room.market.orders_for(day, hour)
                   if order.agent_id == actor_id and order.status == "open"
                   and order.market_type == "continuous"]
            planned = room.planned_meter_hourly(actor_id, day, hour)
            position = room._position(actor_id, day, hour)
            side = room.participants[actor_id].side
            if visible:
                # Two-way actors amend only their current exposure direction;
                # own opposite-side liquidity is neither a target nor a fill.
                effective_side = side if side in {"buy", "sell"} else "buy" if planned >= position else "sell"
                own = [order for order in own if order.side == effective_side]
            no_exposure = ((side == "buy" and planned <= position + .001) or
                           (side == "sell" and planned >= position - .001) or
                           (side == "both" and abs(planned - position) < .001))
            cancel_cost = int(bool(own) and room.rules.count_cancel)
            if remaining < cancel_cost:
                continue
            previous = sum(order.remaining_mwh for order in own)
            if own and no_exposure:
                # Own forecast and confirmed position establish this directly;
                # no settlement-reference assumption is needed to cancel risk.
                priority = sum(order.price * order.remaining_mwh for order in own)
                candidates.append((priority, day, hour, own, None))
                continue
            assessment = {}
            proposal = _declaration(room, actor_id, day, hour, profile, remaining,
                                    replacing=bool(own), assessment=assessment)
            adverse_pending = 0.
            old_score = None
            observation = assessment.get("observation")
            if visible:
                execution = _visible_execution(room, actor_id, day, hour, own, observation, remaining)
                if execution == "retain_marketable":
                    continue
                if execution is not None:
                    priority, visible_proposal = execution
                    candidates.append((priority, day, hour, own, visible_proposal))
                    continue
            if own and observation is not None:
                # Revalue the ACTUAL remaining old orders, not a newly rejected
                # quote. Include signed cash as well as quantity, even if both
                # sides are permitted in the same period by a different rule set.
                signed_q = sum((1 if order.side == "buy" else -1) * order.remaining_mwh for order in own)
                signed_cash = sum((1 if order.side == "buy" else -1) * order.remaining_mwh * order.price * 1000 for order in own)
                pending = replace(observation,
                    contracts_mwh=tuple(q + signed_q / 4 for q in observation.contracts_mwh),
                    contract_values_yuan=tuple(c + signed_cash / 4 for c in observation.contract_values_yuan))
                base_score = score_hedge(observation, 0., room.spot_rules)
                old_score = score_hedge(pending, 0., room.spot_rules)
                if base_score.objective_yuan is not None and old_score.objective_yuan is not None:
                    adverse_pending = old_score.objective_yuan - base_score.objective_yuan
            if proposal is None or remaining < cancel_cost + int(room.rules.count_submit):
                if own and adverse_pending > 1e-6:
                    candidates.append((adverse_pending / 1000, day, hour, own, None))
                continue  # Unknown scores alone never instruct cancellation.
            improvement = None
            if own:
                # Both alternatives use the same hypothetical-fill assumptions.
                # A changed reference alone is not evidence that paying more or
                # losing queue priority improves execution. Until an explicit
                # fill model supplies such evidence, retain the better old hedge.
                if (observation is None or old_score is None or
                        old_score.objective_yuan is None):
                    continue
                replacement_score = score_hedge(observation, proposal["quantity_mwh"], room.spot_rules)
                if replacement_score.objective_yuan is None:
                    continue
                improvement = old_score.objective_yuan - replacement_score.objective_yuan
                if improvement <= max(1., abs(old_score.objective_yuan) * .001):
                    if adverse_pending > 1e-6:
                        candidates.append((adverse_pending / 1000, day, hour, own, None))
                    continue
            average = (sum(order.price * order.remaining_mwh for order in own) / previous
                       if previous else proposal["price"])
            size_change = abs(proposal["quantity_mwh"] - previous)
            price_change = abs(proposal["price"] - average)
            if own and size_change < max(.001, previous * .05) and price_change < .003:
                continue
            # Materiality is measured in approximate cash exposure, not order count.
            priority = (improvement / 1000 if improvement is not None else
                        size_change * max(proposal["price"], .001) + price_change * previous)
            candidates.append((priority, day, hour, own, proposal))
    if not candidates:
        return 0
    for _, day, hour, own, proposal in sorted(candidates,
            key=lambda row: (-row[0], row[1], row[2])):
        market = room.market
        event_start = len(market.events)
        action_key = (actor_id, market.trading_day.year, market.trading_day.month)
        previous_action = market._actions.get(action_key)
        statuses = [(order, order.status) for order in own]
        try:
            for index, order in enumerate(own):
                market.cancel(actor_id, order.id, _charge=index == 0)
            if proposal is not None:
                room._validate_position(actor_id, proposal["side"], day, hour, proposal["quantity_mwh"])
                result = market.submit_batch(actor_id, [proposal])
            else:
                result = []
        except BaseException as error:
            # submit_batch rolls back its own side effects; restore the cancelled
            # predecessor and its action count so rejection cannot destroy a plan.
            for order, status in statuses:
                order.status = status
            del market.events[event_start:]
            if previous_action is None:
                market._actions.pop(action_key, None)
            else:
                market._actions[action_key] = previous_action
            if not isinstance(error, MarketError):
                raise
            room.trace(actor_id, "ai", "enterprise_amendment", {},
                       {"delivery_day": day.isoformat(), "period": hour},
                       {"accepted": False, "reason_code": str(error)},
                       {"policy_id": "enterprise-reconstruction-v1"})
            continue
        key = day.isoformat()
        state.revisions[key] = state.revisions.get(key, 0) + 1
        serializable = ({**proposal, "delivery_day": key} if proposal is not None else
                        {"delivery_day": key, "period": hour, "action": "cancel_unwanted_exposure"})
        intent = state.intent_id(day, [{**serializable, "revision": sum(state.revisions.values())}])
        state.accept(intent, [order.id for order in result])
        room.trace(actor_id, "ai", "enterprise_amendment",
                   {"public_belief": public_beliefs(room, day)[hour].export()}, serializable,
                   {"accepted": True, "cancelled_order_ids": [order.id for order in own],
                    "order_ids": [order.id for order in result]},
                   {"policy_id": "enterprise-reconstruction-v1"})
        return len(result)
    return 0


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
    return sum(run_enterprise_actor(room, actor_id, eligible) for actor_id in actors)


def run_enterprise_actor(room, actor_id, eligible):
    """Execute one actor's existing attended plan, without changing round order.

    This extraction is preparatory. The room still uses synchronous rounds until
    a journaled arrival gate replaces that call path. Actor state remains local.
    """
    placed = 0
    actor = room.participants[actor_id]
    profile = profile_for_room(room, actor_id)
    state = room.npc_states.setdefault(actor_id, EnterpriseState(actor_id))
    if not state.attend(profile, room.trading_day, room.current_point):
        return 0
    remaining = room.rules.max_monthly_actions - room.market.actions_used(actor_id)
    if remaining <= 0:
        state.status = "quota_exhausted"
        trace_plan_block(room, actor_id, profile, remaining, "quota_exhausted")
        return 0
    placed += _revise_plan(room, actor_id, eligible, profile, state, remaining)
    remaining = room.rules.max_monthly_actions - room.market.actions_used(actor_id)
    declaration_budget = remaining - min(profile.reserve_actions, remaining // 4)
    for day in state.select_maturities(eligible, remaining, profile.reserve_actions):
        if declaration_budget <= 0:
            trace_plan_block(room, actor_id, profile, remaining,
                             "quota_exhausted" if remaining <= 0 else "reserved_action_budget", day)
            break
        orders = assess_delivery_plan(room, actor_id, day, profile, remaining)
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
            room.trace(actor_id, "ai", "enterprise_batch",
                {"public_beliefs": [b.export() for b in public_beliefs(room, day)]},
                {"delivery_day": day.isoformat(), "orders": serializable},
                {"accepted": False, "reason_code": str(error)},
                {"policy_id": "enterprise-reconstruction-v1"})
            continue
        state.accept(intent, [order.id for order in results])
        remaining -= int(room.rules.count_submit)
        declaration_budget -= int(room.rules.count_submit)
        placed += len(results)
        room.trace(actor_id, "ai", "enterprise_batch",
                {"public_beliefs": [b.export() for b in public_beliefs(room, day)]},
            {"delivery_day": day.isoformat(), "orders": serializable},
            {"accepted": True, "order_ids": [order.id for order in results]},
            {"policy_id": "enterprise-reconstruction-v1"})
    return placed
