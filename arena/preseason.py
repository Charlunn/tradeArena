"""Private pre-start auction state and compact paired settlement allocations.

No live platform I/O. All prices/forecasts are synthetic training inputs.
"""
from collections import defaultdict
from copy import deepcopy
from datetime import timedelta
from decimal import Decimal, InvalidOperation
from fractions import Fraction
from hashlib import sha256
import json
import math

from .contract_book import SyntheticContractBook
from .preseason_clearing import clear_product, split_units, QUANTITY_SCALE, ALGORITHM


def initialize(room):
    enabled = room.physical_options.get('preseason_auction', False)
    if type(enabled) is not bool: raise ValueError('preseason_auction must be boolean')
    if enabled and room.physical_options.get('finished_checkpoint'):
        raise ValueError('preseason rooms require authoritative command replay')
    room.preseason = {'enabled':enabled,'phase':'preparation' if enabled else 'disabled',
                     'algorithm':ALGORITHM,'bids':{},'revision':{},'receipts':{},'results':{},'limits':{},'limit_basis':{}}


def products(room):
    groups=defaultdict(list);day=room.start_day
    while day<=room.training_end_day:
        groups[day.strftime('%Y-%m')].append(day.isoformat());day+=timedelta(days=1)
    return [{'id':f'{month}:{hour:02d}','month':month,'hour':hour,'dates':days,
             'product_type':'calendar_month' if days[0].endswith('-01') and (__import__('datetime').date.fromisoformat(days[-1])+timedelta(days=1)).day==1 else 'restricted_dates_training',
             'label':f'{days[0]}至{days[-1]} {hour:02d}:00-{hour+1:02d}:00'}
            for month,days in sorted(groups.items()) for hour in range(24)]


def _require(room, phase):
    if not room.preseason['enabled'] or room.preseason['phase'] != phase or room.started:
        raise ValueError('集中竞价阶段不允许此操作')


def side_for(room, actor):
    p=room.participants[actor]
    if not p.claimable: raise ValueError('主体通过其售电公司参与')
    return 'sell' if p.kind=='generator' else 'buy'


def _limits(room):
    """Freeze per-product conservative daily limits from own issued forecasts."""
    from datetime import date
    ps=products(room); actors=[r.id for r in room.roster if r.claimable]
    minima={actor:{p['id']:float('inf') for p in ps} for actor in actors}
    room._opening_baseline_cache={}
    try:
        day=room.start_day
        while day<=room.training_end_day:
            month=day.strftime('%Y-%m')
            for actor in actors:
                for hour in range(24):
                    value=room._initial_contract_forecast(actor,day,hour)
                    if not math.isfinite(value) or value<0:raise ValueError('invalid participant auction forecast')
                    pid=f'{month}:{hour:02d}';minima[actor][pid]=min(minima[actor][pid],value)
            day+=timedelta(days=1)
    finally:
        del room._opening_baseline_cache
    limits={actor:{p['id']:max(0,int(Decimal(str(minima[actor][p['id']]))*Decimal(str(room.rules.max_user_contract_to_forecast_ratio))*len(p['dates'])))
                   for p in ps} for actor in actors}
    return limits,minima


def _npc_bids(room, limits):
    """One independent sealed plan per actor; never reads any bids."""
    from .npc_beliefs import public_beliefs
    from .npc_schedule import profile_for_room, policy_identity
    from .npc_utility import HedgeObservation,PriceLoadScenario,choose_hedge
    from datetime import date
    ps=products(room); beliefs={p['month']:public_beliefs(room,date.fromisoformat(p['dates'][0])) for p in ps if p['hour']==0}
    plans={}
    for actor in sorted(limits):
        if room.seats[actor].is_human or not room.npc_enabled:continue
        participant=room.participants[actor];profile=profile_for_room(room,actor)
        retail=None
        if participant.kind=='retailer':
            from .retail_contracts import terms
            retail=terms(room.physical_options.get('retail_contract'))
        side=side_for(room,actor);sign=1 if side=='buy' else -1
        rows={}
        for p in ps:
            cap=limits[actor][p['id']]
            if not cap:continue
            n=len(p['dates']);belief=beliefs[p['month']][p['hour']]
            digest=int.from_bytes(sha256(f'{room.seed}:{policy_identity(room,actor)}:{p["id"]}:sealed-belief'.encode()).digest()[:8],'big')/(2**64-1)
            reference=min(room.rules.spot_price_max,max(room.rules.spot_price_min,belief.reference+(digest*2-1)*belief.uncertainty*.6))
            premium=0. if retail and retail['mode']=='cost_plus' else profile.risk_aversion*belief.uncertainty*.5
            quote=min(room.rules.fusion_price_max,max(room.rules.fusion_price_min,reference+sign*premium))
            ticks=round(quote*1_000_000);quote=ticks/1_000_000
            # Score a representative hour, then scale the chosen cover to the
            # announced dates. This is a declared approximation, not monthly RL.
            forecast=cap/n/room.rules.max_user_contract_to_forecast_ratio
            scenarios=tuple(PriceLoadScenario(prob,(sign*forecast*factor/4,)*4,
                (min(room.rules.spot_price_max,max(room.rules.spot_price_min,reference+delta*belief.uncertainty)),)*4)
                for prob,factor,delta in ((.2,.9,-1),(.6,1.,0),(.2,1.1,1)))
            subject='exempt_generator' if participant.kind=='generator' and participant.archetype=='hydro' else 'generator' if side=='sell' else 'user'
            obs=HedgeObservation(side,subject,(0.,)*4,(0.,)*4,scenarios,quote,cap/n,
                risk_aversion=profile.risk_aversion,minimum_quantity_mwh=1/n,
                fallback_reference_price=min(room.rules.fusion_price_max,max(room.rules.fusion_price_min,reference)),
                min_contract_price=room.rules.fusion_price_min,max_contract_price=room.rules.fusion_price_max,
                retail_mode=retail['mode'] if retail else None,
                retail_rate_yuan_per_mwh=retail['rate_yuan_per_mwh'] if retail else 0.)
            choice=choose_hedge(obs,room.spot_rules,actions_remaining=1)
            quantity=min(cap,math.floor(choice.quantity_mwh*n+1e-9))
            if quantity>0:rows[p['id']]={'quantity_mwh':quantity,'price_ticks':ticks}
        plans[actor]=rows
    return plans


def open_bidding(room):
    if room.preseason['phase']=='bidding':return
    _require(room,'preparation')
    limits,basis=_limits(room); plans=_npc_bids(room,limits)
    room.preseason.update(phase='bidding',limits=limits,limit_basis=basis,bids=plans)
    room.commands.append({'type':'preseason_open','algorithm':ALGORITHM,'npc_bids':deepcopy(plans),'limits':deepcopy(limits)})


def replay_open(room, command):
    if command.get('algorithm') != ALGORITHM:raise ValueError('unknown preseason algorithm')
    open_bidding(room)
    if room.commands[-1] != command:raise ValueError('saved preseason inputs differ from deterministic replay')


def submit(room, actor, rows, request_id, expected_revision):
    if actor not in room.preseason['limits']:raise ValueError('主体不可参与集中竞价')
    if not isinstance(request_id,str) or not 8<=len(request_id)<=128:raise ValueError('申报请求标识无效')
    if not isinstance(rows,list) or len(rows)>len(products(room)):raise ValueError('申报行数无效')
    digest=sha256(json.dumps(rows,sort_keys=True,allow_nan=False).encode()).hexdigest()
    receipt=room.preseason['receipts'].get(actor,{}).get(request_id)
    if receipt:
        if receipt['digest']!=digest:raise ValueError('请求标识已用于另一份申报')
        return receipt
    _require(room,'bidding')
    revision=room.preseason['revision'].get(actor,0)
    if type(expected_revision) is not int or expected_revision!=revision:raise ValueError('申报已更新，请刷新后核对最新版本')
    fresh={};known=room.preseason['limits'][actor]
    for row in rows:
        if not isinstance(row,dict) or set(row)!={'product_id','quantity_mwh','price_yuan_per_mwh'}:raise ValueError('申报列不符合模板')
        product=row['product_id'];q=row['quantity_mwh']
        if product not in known or product in fresh:raise ValueError('产品无效或重复')
        if type(q) is not int or not 0<=q<=known[product]:raise ValueError('电量须为范围内的整数MWh')
        try:p=Decimal(str(row['price_yuan_per_mwh']));ticks=p*1000
        except InvalidOperation:raise ValueError('电价无效')
        if not p.is_finite() or ticks!=ticks.to_integral_value() or not Decimal(str(room.rules.fusion_price_min*1000))<=p<=Decimal(str(room.rules.fusion_price_max*1000)):raise ValueError('电价超范围或超过三位小数')
        fresh[product]={'quantity_mwh':q,'price_ticks':int(ticks)}
    room.preseason['bids'][actor]=fresh
    room.preseason['revision'][actor]=revision+1
    receipt={'digest':digest,'revision':revision+1,'request_id':request_id}
    room.preseason['receipts'].setdefault(actor,{})[request_id]=receipt
    room.commands.append({'type':'preseason_submit','actor':actor,'rows':deepcopy(rows),'request_id':request_id,'expected_revision':expected_revision})
    return receipt


def close_bidding(room):
    if room.preseason['phase']=='cleared':return
    _require(room,'bidding')
    results={}
    for product in products(room):
        pid=product['id'];declarations=[]
        for actor, bids in room.preseason['bids'].items():
            row=bids.get(pid)
            if row and row['quantity_mwh']:
                declarations.append({'actor':actor,'side':side_for(room,actor),'price_ticks':row['price_ticks'],
                                     'quantity_units':row['quantity_mwh']*QUANTITY_SCALE})
        results[pid]=clear_product(declarations)
    room.preseason.update(phase='cleared',results=results)
    room._contract_book=opening_book(room)
    room._opening_contract_cache.clear()
    room.commands.append({'type':'preseason_clear','algorithm':ALGORITHM})


def opening_book(room):
    """Paired allocation records, one compact actor/day with24 hourly values."""
    from datetime import date
    first=room.start_day.replace(day=1);end=room.training_end_day
    last=date(end.year+(end.month==12),end.month%12+1,1)-timedelta(days=1)
    quantities=defaultdict(int);prices={}
    for p in products(room):
        result=room.preseason['results'].get(p['id'])
        if not result or not result['quantity_units']:continue
        price=Fraction(*result['price_ticks_fraction'])/1_000_000
        for pair in result['pairs']:
            for d,units in split_units(pair['quantity_units'],p['dates']).items():
                quantities[(pair['buyer'],d,p['hour'])]+=units;quantities[(pair['seller'],d,p['hour'])]+=units
                prices[(d,p['hour'])]=float(price)
    records=[];check_quantity=defaultdict(int);check_cash=defaultdict(Fraction)
    for actor in sorted(room.participants):
        participant=room.participants[actor]
        if not participant.claimable:continue
        side=side_for(room,actor);sign=1 if side=='buy' else -1;day=first
        while day<=last:
            ds=day.isoformat();q=[];p=[]
            for hour in range(24):
                units=quantities.get((actor,ds,hour),0);price=prices.get((ds,hour),room.rules.fusion_price_min)
                if units and not room.start_day<=day<=room.training_end_day:raise ValueError('auction outside training range')
                q.append(units/QUANTITY_SCALE);p.append(price)
                check_quantity[(ds,hour)]+=sign*units;check_cash[(ds,hour)]+=sign*units*Fraction(str(price))
            records.append({'id':f'opening:{actor}:{ds}','actor_id':actor,'calendar_month':ds[:7],
                'buyer_id':actor if side=='buy' else room.opening_contract_counterparty,
                'seller_id':room.opening_contract_counterparty if side=='buy' else actor,
                'delivery_day':ds,'quantity_mwh':q,'price_yuan_per_kwh':p,'state':'confirmed_synthetic',
                'registered_as_of':'preseason_close','source':'preseason_uniform_marginal',
                'origin':'paired_preseason_allocations','trade_method':'uniform_marginal',
                'synthetic_input':True,'coverage_fraction':None,'coverage_cap':0.})
            day+=timedelta(days=1)
    if any(check_quantity.values()) or any(check_cash.values()):raise ValueError('unbalanced preseason allocations')
    metadata={'schema':1,'seed':room.seed,'month_start':first.isoformat(),'month_end':last.isoformat(),'coverage_cap':0.,
              'centre_price':room.rules.initial_user_contract_price,'min_price':room.rules.fusion_price_min,
              'max_price':room.rules.fusion_price_max,'counterparty':room.opening_contract_counterparty}
    book=SyntheticContractBook.from_opening_records(room.roster,metadata,records)
    for day in (first+timedelta(days=i) for i in range((last-first).days+1)):
        for hour in range(24):
            q,cash=book.terms(room.opening_contract_counterparty,day,hour)
            if abs(q)>1e-7 or abs(cash)>1e-5:raise ValueError('nonzero auction clearing account')
    return book


def snapshot(room, actor=None, organizer=False):
    s=room.preseason;ps=products(room) if s['enabled'] else []
    out={'room_id':room.room_id,'actor_id':actor,'actor_name':room.seats[actor].name if actor else None,'organizer':organizer,'enabled':s['enabled'],'phase':s['phase'],'algorithm':ALGORITHM,'products':ps,
         'price_min':room.rules.fusion_price_min*1000,'price_max':room.rules.fusion_price_max*1000,
         'own_receipts':list(s['receipts'].get(actor,{})), 'revision':s['revision'].get(actor,0),'side':side_for(room,actor) if actor else None,
         'own_bids':deepcopy(s['bids'].get(actor,{})), 'own_limits':deepcopy(s['limits'].get(actor,{})),
         'own_min_daily_forecast_mwh':deepcopy(s['limit_basis'].get(actor,{})), 'forecast_limit_ratio':room.rules.max_user_contract_to_forecast_ratio,
         'quantity_unit':'MWh per listed date-range and hour','price_unit':'yuan/MWh',
         'rules_note':'密封申报；截止前最后一次有效版本；边际同价按量比例；可不申报。VPP在本阶段按购电方参与。'}
    if organizer:out['readiness']={'human_subjects':sum(seat.is_human for seat in room.seats.values()),
        'submitted_humans':sum(room.seats[a].is_human for a in s['bids'])}
    if s['phase']=='cleared':
        out['results']=[{'product_id':pid,'price_yuan_per_mwh':float(Fraction(*r['price_ticks_fraction'])/1000) if r['price_ticks_fraction'] else None,
            'market_quantity_mwh':r['quantity_units']/QUANTITY_SCALE,'own_quantity_mwh':r['allocations'].get(actor,0)/QUANTITY_SCALE}
            for pid,r in s['results'].items()]
    return out
