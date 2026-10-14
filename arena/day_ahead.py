"""Frozen teaching day-ahead DC clearing, using only boundary-known forecasts.

This is a cost-based static DC dispatch, not a full unit-commitment auction.
It does not call actual trajectories, draw future faults, or mutate the world.
"""
from collections import defaultdict
from copy import deepcopy
from math import pi, sin
from .physical_world import NODES, WATER_MWH_PER_M3, dc_dispatch

METHOD = 'forecast-static-dc-v1'


def clear_day(room, day):
    world = room.physical
    boundary = (day - room.start_day).days * 96
    if world.step != boundary:
        raise ValueError('day-ahead must be frozen at the day boundary')
    vintage = world.forecast(96)
    load = [{n: 0. for n in NODES} for _ in range(24)]
    # Each physical factory appears exactly once, including retail customers.
    for model in room.production.values():
        for hour in range(24):
            load[hour][model.profile['zone']] += model.forecast_hourly(day, hour)
    capacities = defaultdict(float)
    hydro_budget = defaultdict(float)
    repairs = []
    for key, asset in world.assets.items():
        kind = asset['kind']
        if kind not in {'solar','wind','hydro','thermal'}:
            continue
        cap = asset['capacity_mw'] * room.generation_plans.get((key, day), 1.)
        capacities[(kind, asset['node'])] += cap
        state = world.generator_state[key]
        if kind == 'hydro':
            hydro_budget[asset['node']] += state['reservoir_m3'] * WATER_MWH_PER_M3 + world.fleet[kind]['daily_water_mwh'] * asset['share'] * world.controls['hydro_inflow']
        if kind == 'thermal' and state.get('repair_step',0) > boundary:
            repairs.append((asset['node'], cap, state['repair_step']))
    lines = deepcopy(world.lines)
    # Only a line limitation already announced at this boundary is known.
    if any(e['kind']=='line_capacity_reduction' and e['published_step']<=boundary for e in world.events):
        for line in lines:
            line['capacity_mw'] *= .3
    prices=[]; quantities=[]; shortages=[]; max_residual=0.; max_line_excess=0.
    for point, weather in enumerate(vintage['points']):
        hour=(point+.5)/4
        demand=dict(load[point//4])
        background={'west':1.6,'central':2.+max(0.,sin(pi*(hour-16)/8))*1.2,'east':1.5}
        for node in NODES:
            demand[node] += background[node]*world.scale*world.controls['load_factor']
        specs=[]
        for (kind,node), cap in sorted(capacities.items()):
            if kind=='solar': maximum=cap*min(1.,weather['solar_factor']); cost=0.
            elif kind=='wind': maximum=cap*min(1.,weather['wind_factor']); cost=10.
            elif kind=='hydro': maximum=min(cap,hydro_budget[node]/24); cost=80.
            else:
                maximum=max(0.,cap-sum(q for n,q,end in repairs if n==node and boundary+point<end))
                cost=world.controls['coal_cost_yuan_per_mwh']
            specs.append({'id':kind+':'+node,'node':node,'minimum':0.,'maximum':maximum,'cost':cost})
        specs.append({'id':'external','node':'central','minimum':0.,'maximum':world.assets['physical_import']['capacity_mw'],'cost':450.})
        result=dc_dispatch(specs,demand,dict.fromkeys(NODES,0.),lines)
        low,high=world.price_bounds
        nodal={n:min(high,max(low,result['prices_yuan_per_mwh'][n])) for n in NODES}
        served={n:max(0.,demand[n]-result['unserved_mw'][n]) for n in NODES}
        volume=sum(served.values())
        price=sum(served[n]*nodal[n] for n in NODES)/volume if volume else sum(nodal.values())/3
        prices.append(round(price/1000,8))
        quantities.append(round(sum(result['asset_generation_mw'].values()),6))
        shortages.append(round(sum(result['unserved_mw'].values()),6))
        max_residual=max(max_residual,result['max_residual_mw'])
        max_line_excess=max(max_line_excess,max(abs(result['flows_mw'][line['id']])-line['capacity_mw'] for line in lines))
    return {'day':day.isoformat(),'prices':prices,'generation_mw':quantities,
            'shortage_mw':shortages,'price_unit':'yuan/kWh','forecast':False,
            'source':METHOD,'published_day':day.isoformat(),'published_step':boundary,
            'issued_step':vintage['issued_step'],'weather_reference':deepcopy(vintage),
            'max_balance_residual_mw':max_residual,
            'max_line_excess_mw':max_line_excess,
            'model_note':'教学日前预测供需静态DC出清；水电按日预算平均限额；未含机组启停、跨点爬坡及储能优化。不等于官方日前市场。'}
