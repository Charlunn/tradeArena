"""Frozen sequential teaching day-ahead clearing from boundary-known forecasts.

This is a cost-based sequential dispatch, not an optimal unit-commitment auction.
It does not call actual trajectories, draw future faults, or mutate the world.
"""
from copy import deepcopy
from math import pi, sin
from .physical_world import NODES, WATER_MWH_PER_M3, dc_dispatch

METHOD = 'forecast-sequential-dc-v3'


def clear_day(room, day):
    world = room.physical
    boundary = (day - room.start_day).days * 96
    if world.step != boundary:
        raise ValueError('day-ahead must be frozen at the day boundary')
    from .weather_publication import bind_batch
    vintage = bind_batch(room,day,world.forecast(96))
    load = [{n: 0. for n in NODES} for _ in range(96)]
    # Each physical factory appears exactly once, including retail customers.
    for key,model in room.production.items():
        for hour in range(24):
            for quarter,point in enumerate(world.forecast_factory_points(key,day,hour)):
                load[hour*4+quarter][model.profile['zone']] += point['grid_mwh']/world.dt
    # Detached boundary states: never step the actual world or draw future faults.
    states = deepcopy(world.generator_state)
    batteries = deepcopy(world.batteries)
    assets = {k:a for k,a in world.assets.items()
              if a['kind'] in {'solar','wind','hydro','thermal'}}
    lines = deepcopy(world.lines)
    # Only a line limitation already announced at this boundary is known.
    if any(e['kind']=='line_capacity_reduction' and e['published_step']<=boundary for e in world.events):
        for line in lines:
            line['capacity_mw'] *= .3
    prices=[]; quantities=[]; shortages=[]; max_residual=0.; max_line_excess=0.
    for point, weather in enumerate(vintage['points']):
        hour=(point+.5)/4
        demand=dict(load[point])
        background={'west':1.6,'central':2.+max(0.,sin(pi*(hour-16)/8))*1.2,'east':1.5}
        for node in NODES:
            demand[node] += background[node]*world.scale*world.controls['load_factor']
        injections=dict.fromkeys(NODES,0.); charge={}; discharge={}
        for owner,b in batteries.items():
            plan=world.battery_plans.get(owner,0.)
            charge[owner]=min(max(plan,0.),(b['capacity_mwh']-b['stored_mwh'])/(world.dt*b['efficiency']))
            discharge[owner]=min(max(-plan,0.),b['stored_mwh']*b['efficiency']/world.dt)
            node=world.assets['battery:'+owner]['node']
            demand[node]+=charge[owner];injections[node]+=discharge[owner]
        specs=[]; water_available={}
        renewable=sum(a['capacity_mw']*(weather['solar_factor'] if a['kind']=='solar'
                       else weather['wind_factor']) for a in assets.values()
                       if a['kind'] in {'solar','wind'})
        thermal_total=sum(a['capacity_mw'] for a in assets.values() if a['kind']=='thermal')
        residual=max(0.,sum(demand.values())-sum(injections.values()))
        for key,a in assets.items():
            kind=a['kind']; state=states[key]; conf=world.fleet[kind]; share=a['share']
            cap=a['capacity_mw']*room.generation_plans.get((key,day),1.)
            minimum=0.
            if kind=='solar': maximum=cap*min(1.,weather['solar_factor']); cost=0.
            elif kind=='wind': maximum=cap*min(1.,weather['wind_factor']); cost=10.
            elif kind=='hydro':
                inflow=conf['daily_water_mwh']*share*world.controls['hydro_inflow']/96/WATER_MWH_PER_M3
                available=min(a['reservoir_capacity_m3'],state['reservoir_m3']+inflow)
                water_available[key]=available
                maximum=min(cap,available*WATER_MWH_PER_M3/world.dt,
                            state['previous_mw']+conf['ramp_mw_per_point']*share)
                minimum=min(maximum,max(0.,state['previous_mw']-conf['ramp_mw_per_point']*share))
                cost=80.
            else:
                # Only repairs already present in the boundary snapshot are known.
                available=boundary+point>=state['repair_step']
                target=max(0.,residual-renewable)*a['capacity_mw']/thermal_total if thermal_total else 0.
                if available and not state['on'] and target>conf['min_mw']*share and state['down_points']>=conf['min_down_points']:
                    state.update(on=True,shutting_down=False,run_points=0,starts=state['starts']+1)
                if state['on'] and target<conf['min_mw']*share*.5 and state['run_points']>=conf['min_up_points']:
                    state['shutting_down']=True
                ramp=conf['ramp_mw_per_point']*share
                if not available:
                    maximum=minimum=0.;state.update(on=False,shutting_down=False,run_points=0)
                elif not state['on']: maximum=0.
                elif state['shutting_down']:
                    maximum=minimum=max(0.,state['previous_mw']-ramp)
                else:
                    maximum=min(cap,state['previous_mw']+ramp)
                    minimum=min(maximum,max(conf['min_mw']*share,state['previous_mw']-ramp))
                cost=world.controls['coal_cost_yuan_per_mwh']
            specs.append({'id':key,'node':a['node'],'minimum':minimum,'maximum':max(minimum,maximum),'cost':cost})
        specs.append({'id':'external','node':'central','minimum':0.,'maximum':world.assets['physical_import']['capacity_mw'],'cost':450.})
        result=dc_dispatch(specs,demand,injections,lines)
        for owner,b in batteries.items():
            node=world.assets['battery:'+owner]['node']
            served_fraction=1-result['unserved_mw'][node]/demand[node] if demand[node] else 1.
            used_fraction=1-result['injection_spill_mw'][node]/injections[node] if injections[node] else 1.
            b['stored_mwh']+=charge[owner]*served_fraction*world.dt*b['efficiency']-discharge[owner]*used_fraction*world.dt/b['efficiency']
            if not -1e-8<=b['stored_mwh']<=b['capacity_mwh']+1e-8:
                raise RuntimeError('day-ahead battery inventory violation')
            b['stored_mwh']=min(b['capacity_mwh'],max(0.,b['stored_mwh']))
        for key,state in states.items():
            mw=result['asset_generation_mw'][key];state['previous_mw']=mw
            if key in water_available:
                state['reservoir_m3']=max(0.,water_available[key]-mw*world.dt/WATER_MWH_PER_M3)
            elif assets[key]['kind']=='thermal':
                if state['shutting_down'] and mw<=1e-9:
                    state.update(on=False,shutting_down=False,run_points=0,down_points=0)
                if state['on']: state['run_points']+=1;state['down_points']=0
                else: state['down_points']+=1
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
            'model_note':'教学日前预测供需逐点DC出清；沿用发行时机组状态、水量、启停和爬坡约束；不预知未来故障，沿用已知储能计划但不含最优机组组合与储能优化。不等于官方日前市场。'}
