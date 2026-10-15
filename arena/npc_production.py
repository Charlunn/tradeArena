"""Bounded D+2 planning for an NPC's own flexible factory.

Only compares existing normal/avoid_peak candidates using published persistence
prices and own frozen contracts. It does not optimize arbitrary machine starts,
control retail customers, or consult future realized production/dispatch.
"""
from math import fsum, isfinite
from .npc_beliefs import public_beliefs, METHOD
from .npc_utility import upper_tail_mean
from .settlement import volume_difference_point


def prepare_factory_plan(room, actor_id, day, profile, state):
    if room.physical_options.get('npc_production_plans') is not True:
        return
    actor = room.participants[actor_id]
    if (actor.kind != 'industrial' or actor_id not in room.production
            or room.seats[actor_id].is_human or not room.npc_enabled
            or not room.started or room.finished or day != room.earliest_delivery):
        return
    model = room.production[actor_id]
    if day in model.plans:
        return  # An explicit plan, including normal or a human plan, owns this day.
    key = day.isoformat()
    observation = {'trading_day':room.trading_day.isoformat(), 'point':room.current_point,
                   'delivery_day':key, 'method':METHOD+'-own-contracts'}
    # Far-date orders may already exist when their day becomes D+2. Do not shift
    # physical exposure beneath a working order without coordinated cancellation.
    if any(o.agent_id == actor_id and o.status == 'open'
           for hour in range(24) for o in room.market.orders_for(day,hour)):
        state.production_assessments[key] = {**observation,'reason':'existing_working_orders','applied':False}
        return
    p = model.profile
    if not 0 < p['flex_hours'] < 24 or p['fixed_share'] >= 1:
        model.set_plan(day,'normal')
        state.production_assessments[key] = {**observation,'reason':'no_shiftable_block','mode':'normal','applied':True}
        return
    book = room.contract_book  # Freeze opening terms before changing any plan.
    beliefs = public_beliefs(room, day)
    references = tuple(b.reference for b in beliefs)
    if any(not isfinite(v) or v < 0 for v in references):
        raise ValueError('invalid published production-planning reference')
    # Local import avoids a controller import cycle; ledger reader is actor-scoped.
    from .npc_controller import _trade_cash
    contracts = tuple(room._position(actor_id,day,h) for h in range(24))
    cash = tuple(book.terms(actor_id,day,h)[1] + _trade_cash(room,actor_id,day,h) for h in range(24))
    cases = ((.2,.90,-1),(.6,1.,0),(.2,1.10,1))
    candidates = {}
    gross_energy = {}
    for mode in ('normal','avoid_peak'):
        fixed,flex = model.hourly_parts(day,mode)
        gross_energy[mode] = fsum(fixed)+fsum(flex)
        net = tuple(max(0.,fixed[h]+flex[h]-fsum(model.onsite_forecast_hourly(day,h,mode))) for h in range(24))
        daily_costs = []
        for probability,load,offset in cases:
            costs = []
            for hour in range(24):
                price = min(room.rules.spot_price_max,max(room.rules.spot_price_min,references[hour]+offset*beliefs[hour].uncertainty))
                fallback = {'price_yuan_per_kwh':min(room.rules.fusion_price_max,max(0.,beliefs[hour].persistence))}
                for _ in range(4):
                    result = volume_difference_point(net[hour]*load/4,contracts[hour]/4,cash[hour]/4,
                        price,room.spot_rules,'user',fallback_reference=fallback,
                        min_contract_price=0.,max_contract_price=room.rules.fusion_price_max)
                    if result['recovery_pending']:
                        state.production_assessments[key]={**observation,'reason':'missing_reference','applied':False}
                        return
                    costs.append(result['total_yuan'])
            daily_costs.append((fsum(costs),probability))
        mean = fsum(cost*probability for cost,probability in daily_costs)
        tail = upper_tail_mean(daily_costs,.2)
        score = mean + profile.risk_aversion*max(0.,tail-mean)
        if not all(isfinite(v) for v in (mean,tail,score)):
            raise ValueError('nonfinite production-planning score')
        candidates[mode]={'expected_yuan':mean,'tail_yuan':tail,'score_yuan':score,
                          'planned_net_mwh':fsum(net)}
    if abs(gross_energy['normal']-gross_energy['avoid_peak'])>1e-6:
        raise ValueError('candidate production plan changes scheduled gross output')
    saving = candidates['normal']['score_yuan']-candidates['avoid_peak']['score_yuan']
    # Explicit synthetic materiality threshold, not an empirical switching fee.
    threshold = max(1.,abs(candidates['normal']['score_yuan'])*.001)
    mode = 'avoid_peak' if saving>threshold else 'normal'
    model.set_plan(day,mode)
    state.production_assessments[key]={**observation,'applied':True,'mode':mode,
        'reason':'material_risk_adjusted_saving' if mode=='avoid_peak' else 'retain_normal',
        'candidates':candidates,'published_reference':list(references),
        'public_beliefs':[b.export() for b in beliefs],
        'risk_adjusted_saving_yuan':saving,'threshold_yuan':threshold,
        'planned_gross_mwh':gross_energy[mode]}
    # Parent arrival/tick command replays this deterministic internal decision.
    # No manual production_plan command is appended here.
