"""The shared room's sequential three-node physical authority.

Synthetic training assets, DC cost dispatch and explicit shortage. Forecasts use
only issued weather; contractual positions never enter physical dispatch.
"""
from copy import deepcopy
from datetime import timedelta
from hashlib import sha256
from math import exp, floor, fsum, isfinite, pi, sin
from random import Random
from .solar_geometry import solar_shape
from .compact_records import CompactSequence, RecordRange, physical_summary, immutable_record

NODES = ('west', 'central', 'east')
VERSION = 'shared-sequential-dc-v1'
WATER_MWH_PER_M3 = .00024525
MAX_FORECAST_POINTS = 3072


def dc_dispatch(generators, demand, injections, lines, shortage_cost=10000.):
    """Generalized version of the pilot's DC LP, with commitment lower bounds.

    A named dump sink permits physical minimum-output operation under surplus;
    battery injection spill is distinct and never drains unused stored energy.
    """
    import numpy as np
    from scipy.optimize import linprog
    from scipy.sparse import lil_matrix
    n = len(generators); f = n + 6; spill = f + len(lines); dump = spill + 3
    count = dump + 3
    objective = [g['cost'] for g in generators] + [shortage_cost] * 3 + [0.] * (count - n - 3)
    bounds = [(g['minimum'], g['maximum']) for g in generators]
    bounds += [(0., demand[node]) for node in NODES]
    bounds += [(0., 0.), (None, None), (None, None)]
    bounds += [(-line['capacity_mw'], line['capacity_mw']) for line in lines]
    bounds += [(0., injections[node]) for node in NODES]
    bounds += [(0., None)] * 3
    a = lil_matrix((3 + len(lines), count), dtype=float); b = []
    for i, node in enumerate(NODES):
        for j, g in enumerate(generators):
            if g['node'] == node: a[i, j] = 1.
        a[i, n + i] = 1.; a[i, spill + i] = -1.; a[i, dump + i] = -1.
        for j, line in enumerate(lines):
            a[i, f+j] = float(line['target'] == node) - float(line['source'] == node)
        b.append(demand[node] - injections[node])
    for j, line in enumerate(lines):
        a[3+j, f+j] = 1.
        a[3+j, n+3+NODES.index(line['source'])] = -line.get('base_mva',100.) / line['reactance_pu']
        a[3+j, n+3+NODES.index(line['target'])] = line.get('base_mva',100.) / line['reactance_pu']
        b.append(0.)
    result = linprog(objective, A_eq=a.tocsr(), b_eq=b, bounds=bounds, method='highs')
    if not result.success or not np.all(np.isfinite(result.x)) or not np.all(np.isfinite(result.eqlin.marginals)):
        raise RuntimeError('shared DC dispatch failed')
    x = result.x; residual = float(np.max(np.abs(a @ x - np.array(b))))
    if residual > 1e-6 or any((lo is not None and v < lo-1e-6) or (hi is not None and v > hi+1e-6)
                             for v, (lo, hi) in zip(x, bounds)):
        raise RuntimeError('shared DC dispatch violates constraints')
    return {'asset_generation_mw': {g['id']: float(x[i]) for i, g in enumerate(generators)},
            'unserved_mw': dict(zip(NODES, map(float, x[n:n+3]))),
            'angles_rad': dict(zip(NODES, map(float, x[n+3:n+6]))),
            'flows_mw': {line['id']: float(x[f+i]) for i,line in enumerate(lines)},
            'injection_spill_mw': dict(zip(NODES, map(float, x[spill:spill+3]))),
            'dump_mw': dict(zip(NODES, map(float, x[dump:dump+3]))),
            'prices_yuan_per_mwh': dict(zip(NODES, map(float, result.eqlin.marginals[:3]))),
            'max_residual_mw': residual}


class PhysicalWorld:
    def __init__(self, seed, start_day, roster, production, fleet, controls, scale, options=None, price_bounds=(80.,650.), quantity_multiplier=1., training_points=None):
        self.seed, self.start_day = seed, start_day
        self.roster, self.production, self.fleet = roster, production, deepcopy(fleet)
        if (type(quantity_multiplier) not in (int,float) or not isfinite(quantity_multiplier)
                or not 1 <= quantity_multiplier <= 100):
            raise ValueError('invalid physical quantity multiplier')
        self.controls, self.scale, self.options = controls, scale * quantity_multiplier, dict(options or {})
        self.price_bounds = price_bounds
        scenario = self.options.get('scenario', 'normal')
        if scenario not in {'normal','cloudy','outage','congested','tight','light_load'}:
            raise ValueError('unknown physical scenario')
        self.dt = .25; self.step = 0; self.cloud = .35; self.wind_factor = .4
        from .data_center_cooling import build
        self.cooling = build(self,self.options.get('data_center_cooling'),training_points)
        self.rows = CompactSequence(cache_size=96); self.events = []; self._forecast_vintages = {}; self._production_cache = {}
        self._hydro_projection_cache = {}
        self._day_rows = {}; self._daily_tasks = set()
        self._meter_totals = {}
        weights = {k: sum(p.size_weight for p in roster if p.kind == 'generator' and p.archetype == k)
                   for k in ('hydro','thermal','solar','wind')}
        self.assets = {}
        self.generator_state = {}
        self.production_state = {key: {'task_units': 0., 'produced_units': 0., 'remaining_units': 0.}
                                 for key in production}
        self.batteries = {}; self.battery_plans = {}
        for p in roster:
            if p.kind == 'generator':
                share = p.size_weight / weights[p.archetype]
                conf = fleet[p.archetype]
                asset = {'id':p.id, 'owner':p.id, 'node':p.zone, 'kind':p.archetype,
                         'capacity_mw':conf['max_mw'] * share, 'share':share}
                if p.archetype == 'hydro':
                    daily = conf['daily_water_mwh'] * share
                    asset.update(reservoir_capacity_m3=4*daily/WATER_MWH_PER_M3)
                    state = {'reservoir_m3':2*daily/WATER_MWH_PER_M3,
                             'previous_mw':asset['capacity_mw']*min(1.,.55*controls['hydro_inflow'])}
                else:
                    state = {'previous_mw':0., 'on':False, 'shutting_down':False, 'run_points':0,
                             'down_points':conf.get('min_down_points', 0), 'starts':0, 'repair_step':0}
                # A training month begins in an operating grid, not a province-wide black start.
                if p.archetype == 'thermal':
                    state.update(previous_mw=asset['capacity_mw']*.75, on=True,
                                 run_points=conf['min_up_points'], down_points=0)
                self.generator_state[p.id] = state
                self.assets[p.id] = asset
            elif p.profile_id:
                self.assets[p.id] = {'id':p.id, 'owner':p.retailer_id or p.id, 'node':production[p.id].profile['zone'],
                                     'kind':'factory', 'profile_id':p.profile_id,
                                     'capacity_mw':production[p.id].profile['rated_mw'] * production[p.id].load_factor}
            elif p.kind == 'vpp':
                # Explicit storage assets, not a second copy of the VPP's clients.
                cap = 4*p.size_weight*max(1.,scale/20.)*quantity_multiplier; power = p.size_weight*max(1.,scale/20.)*quantity_multiplier
                self.batteries[p.id] = {'stored_mwh':cap/2, 'capacity_mwh':cap,
                                        'power_mw':power, 'efficiency':.9}
                key = 'battery:' + p.id
                self.assets[key] = {'id':key,'owner':p.id,'node':p.zone,'kind':'battery',
                                     'capacity_mw':power, 'capacity_mwh':cap}
        self.lines = [
            {'id':'west-central','source':'west','target':'central','capacity_mw':controls['west_central_capacity_mw'],'reactance_pu':.1},
            {'id':'central-east','source':'central','target':'east','capacity_mw':controls['east_central_capacity_mw'],'reactance_pu':.12},
            {'id':'west-east','source':'west','target':'east','capacity_mw':self.options.get('west_east_capacity_mw', 2.*self.scale),'reactance_pu':.2}]
        for line in self.lines:
            if quantity_multiplier != 1:
                line['base_mva'] = 100. * quantity_multiplier
            if type(line['capacity_mw']) not in (int,float) or not isfinite(line['capacity_mw']) or not 0<=line['capacity_mw']<=1000*quantity_multiplier:
                raise ValueError('invalid three-node line capacity')
        if any(a['node'] not in NODES for a in self.assets.values()):raise ValueError('asset must map to one of the three physical nodes')
        self.assets['physical_import'] = {'id':'physical_import','owner':'physical_import','node':'central',
                                         'kind':'external','capacity_mw':controls['import_capacity_factor']*self.scale}
        for node in NODES:
            self.assets['background:'+node] = {'id':'background:'+node,'owner':'background:'+node,'node':node,'kind':'residents'}
            self.assets['dump:'+node] = {'id':'dump:'+node,'owner':'dump:'+node,'node':node,'kind':'dump'}

    def _rng(self, event, step=None):
        key = f'{VERSION}:{self.seed}:{self.step if step is None else step}:{event}'
        return Random(int.from_bytes(sha256(key.encode()).digest()[:8], 'big'))

    def _weather_projection(self, points):
        """Cached no-innovation drift, not a clipped stochastic expectation.

        Extra day covers own-asset planning at the supported cross-month boundary;
        public forecast limits remain unchanged. No future random values are used.
        """
        if type(points) is not int or not 1 <= points <= MAX_FORECAST_POINTS + 96:
            raise ValueError('invalid weather projection horizon')
        key=(self.step,self.cloud,self.wind_factor)
        if getattr(self,'_weather_projection_key',None)!=key:
            self._weather_projection_key=key;self._weather_projection_rows=[]
        rows=self._weather_projection_rows
        cloud,wind=rows[-1] if rows else (self.cloud,self.wind_factor)
        while len(rows)<points:
            following=max(0.,min(.95,.35+.96*(cloud-.35)))
            wind=max(.02,min(.95,.4+.97*(wind-.4)+.3*(following-cloud)))
            cloud=following;rows.append((cloud,wind))
        return rows

    def forecast(self, points=96):
        if type(points) is not int or not 1 <= points <= MAX_FORECAST_POINTS: raise ValueError('invalid forecast horizon')
        key = (self.step, points)
        # Only current-issuance forecasts are useful to a new request. Published
        # snapshots already own detached copies; retaining old long horizons
        # multiplies transaction copies without adding information.
        self._forecast_vintages = {k:v for k,v in self._forecast_vintages.items() if k[0] == self.step}
        for previous_key, previous in self._forecast_vintages.items():
            if previous_key[1] >= points:
                return deepcopy({**previous, 'points': previous['points'][:points]})
        if key not in self._forecast_vintages:
            rows = []
            drift=self._weather_projection(points)
            for lead in range(1,points+1):
                hour = ((self.step+lead-1)%96+.5)/4
                cloud,wind = drift[lead-1]
                rows.append({'step':self.step+lead-1,
                             'solar_factor':solar_shape(self.start_day+timedelta(days=(self.step+lead-1)//96),hour)*(1-cloud)*self.controls['solar_resource'],
                             'wind_factor':wind*self.controls['wind_resource']})
            self._forecast_vintages = {key: {'issued_step':self.step,'kind':'uncalibrated_noiseless_weather_drift','points':rows}}
            # Vintages referenced by published decision snapshots remain in those
            # immutable snapshots. Bound the working cache for long training.
            if len(self._forecast_vintages)>32: del self._forecast_vintages[next(iter(self._forecast_vintages))]
        return deepcopy(self._forecast_vintages[key])

    def _forecast_solar_factors(self, day, hour):
        absolute = (day-self.start_day).days*96+hour*4
        lead = max(0, absolute-self.step)
        drift = (self._weather_projection(lead+4)[lead:lead+4]
                 if lead+4 <= MAX_FORECAST_POINTS+96 else [(.35,.4)]*4)
        return tuple(min(1.,max(0.,solar_shape(day,hour+(i+.5)/4)*
                     (1-weather[0])*self.controls['solar_resource']))
                     for i,weather in enumerate(drift))

    def forecast_factory_points(self, key, day, hour, mode=None):
        """Four quarter-hour forecasts from own plans and current issuance only."""
        model = self.production[key]
        fixed, flex = model.hourly_parts(day, mode)
        gross = (fixed[hour]+flex[hour])*self.dt
        rows = []
        for index,factor in enumerate(self._forecast_solar_factors(day,hour)):
            value=gross;extra={}
            if self.cooling and key==self.cooling.client_id:
                target=(day-self.start_day).days*96+hour*4+index
                forecast=self.cooling.forecast(target);it=gross*self.cooling.it_fraction
                cooling=self.cooling.power(forecast['temperature_celsius'])*self.dt;value=it+cooling
                extra={'it_mwh':it,'cooling_mwh':cooling,'temperature_forecast':forecast}
            own = model.onsite_supply(value,fixed[hour],factor,self.dt)
            rows.append({'gross_mwh':value,**own,**extra,
                         'grid_mwh':max(0.,value-own['pv_mwh']-own['waste_heat_mwh'])})
        return tuple(rows)

    def forecast_factory_hourly(self, key, day, hour, mode=None):
        points = self.forecast_factory_points(key,day,hour,mode)
        return round(sum(p['grid_mwh'] for p in points),4)

    def production_summary(self, key, day):
        model = self.production[key]
        result = model.summary(day)
        points = [p for h in range(24) for p in self.forecast_factory_points(key,day,h)]
        curve = [round(sum(p['grid_mwh'] for p in points[h*4:h*4+4]),4) for h in range(24)]
        result.update(hourly_forecast_mwh=curve,forecast_energy_mwh=round(sum(curve),3),
                      onsite_pv_mwh=round(sum(p['pv_mwh'] for p in points),3),
                      waste_heat_mwh=round(sum(p['waste_heat_mwh'] for p in points),3),
                      onsite_pv_capacity_mw=model.profile['onsite_pv_mw']*model.load_factor,
                      waste_heat_capacity_mw=model.profile['waste_heat_mw']*model.load_factor,
                      forecast_issued_step=self.step,forecast_method='issued-room-weather-own-onsite-v1')
        end=(day-self.start_day).days*96+96
        result['forecast_basis']=('past_day_current_info_estimate' if end<=self.step else
            'issued_weather_projection' if end-self.step<=MAX_FORECAST_POINTS else
            'extended_or_climatological_plan_estimate')
        if self.cooling and key==self.cooling.client_id:
            result['temperature_cooling']=self.cooling.references(day)
            result['hourly_gross_mwh']=[sum(p['gross_mwh'] for p in points[h*4:h*4+4]) for h in range(24)]
            result['it_forecast_mwh']=sum(p['it_mwh'] for p in points)
            result['cooling_forecast_mwh']=sum(p['cooling_mwh'] for p in points)
            result.update(gross_energy_mwh=round(sum(p['gross_mwh'] for p in points),3),
                fixed_energy_mwh=self.cooling.it_reference_mw*24,shiftable_energy_mwh=0.,
                process='continuous_it_plus_temperature_cooling_v1')
        return result

    def realized_factory_onsite(self, row, key):
        """Recover used own energy from committed output, never future rows.

        PV/heat have priority before served grid power, so the served production
        total has exactly the same used PV/heat bounds as the original demand.
        Capacity and fixed kiln load are frozen room/profile inputs.
        """
        model = self.production[key]
        day = self.start_day+timedelta(days=row['step']//96)
        fixed, _ = model.hourly_parts(day)
        used=row.get('data_center_cooling',{}).get(key,{}).get('served_total_mwh',row['produced_units'][key])
        return model.onsite_supply(used,fixed[row['point']//4],
                                   row['solar_factor'],self.dt)

    def planned_hydro_points(self, key, day, hour, generation_plans=None):
        """Finite own-water projection under the existing nominal output signal.

        Assume the grid accepts that signal, bounded by owned water, constant
        disclosed inflow, capacity/availability and ramp. Unknown future dispatch
        may save water or curtail delivery: this is not an optimal water policy
        or a delivery guarantee. Every earlier projected quarter consumes water.
        """
        start = (day-self.start_day).days*96+hour*4
        if start+4 <= self.step:
            return (0.,)*4
        asset = self.assets[key]; state = self.generator_state[key]
        conf = self.fleet['hydro']; plans = generation_plans or {}
        own_plans = tuple(sorted((d, value) for (owner,d),value in plans.items() if owner == key))
        signature = (self.step,state['reservoir_m3'],state['previous_mw'],
            asset['capacity_mw'],asset['reservoir_capacity_m3'],asset['share'],
            conf['daily_water_mwh'],conf['ramp_mw_per_point'],self.controls['hydro_inflow'],self.dt,own_plans)
        cached = self._hydro_projection_cache.get(key)
        if cached is None or cached['signature'] != signature:
            cached = {'signature':signature,'points':[],
                'water':state['reservoir_m3'],'previous':state['previous_mw']}
            self._hydro_projection_cache[key] = cached
        points = cached['points']; water = cached['water']; previous = cached['previous']
        inflow = conf['daily_water_mwh']*asset['share']*self.controls['hydro_inflow']/96/WATER_MWH_PER_M3
        ramp = conf['ramp_mw_per_point']*asset['share']
        nominal = min(1.,max(0.,.55*self.controls['hydro_inflow']))
        while self.step+len(points) < start+4:
            target_day = self.start_day+timedelta(days=(self.step+len(points))//96)
            capacity = asset['capacity_mw']*plans.get((key,target_day),1.)
            available = min(asset['reservoir_capacity_m3'],water+inflow)
            maximum = min(capacity,available*WATER_MWH_PER_M3/self.dt,previous+ramp)
            minimum = min(maximum,max(0.,previous-ramp))
            output = min(maximum,max(minimum,capacity*nominal))
            energy = output*self.dt
            water = max(0.,available-energy/WATER_MWH_PER_M3)
            previous = output; points.append(energy)
        cached.update(water=water,previous=previous)
        return tuple(points[step-self.step] if step >= self.step else 0. for step in range(start,start+4))

    def forecast_hourly(self, participant, day, hour):
        if participant.profile_id:
            return self.forecast_factory_hourly(participant.id,day,hour)
        if participant.kind in {'retailer','vpp'}:
            value = sum(self.forecast_factory_hourly(c,day,hour) for c in participant.client_ids)
            return value
        a = self.assets.get(participant.id)
        if not a: return 0.
        absolute = (day-self.start_day).days*96+hour*4
        lead = max(0,absolute-self.step)
        if participant.archetype in {'solar','wind'}:
            # Quarter-hour forecast and own hourly energy use the same issuance.
            if lead+4<=MAX_FORECAST_POINTS+96:
                drift=self._weather_projection(lead+4)[lead:lead+4]
            else:
                # Opening-contract calendars may extend beyond public forecasts.
                # Use an explicit climatological planning baseline, never allocate
                # an unbounded projection or imply a published weather forecast.
                drift=[(.35,.4)]*4
            if participant.archetype=='solar':
                fraction=sum(min(1.,max(0.,solar_shape(day,hour+(i+.5)/4)*
                    (1-drift[i][0])*self.controls['solar_resource'])) for i in range(4))/4
            else:
                fraction=sum(min(1.,max(0.,drift[i][1]*self.controls['wind_resource'])) for i in range(4))/4
        elif participant.archetype == 'hydro':
            # Round down so a displayed hourly ceiling never creates water.
            return floor(fsum(self.planned_hydro_points(participant.id,day,hour))*10000)/10000
        else: fraction = .75
        return a['capacity_mw'] * min(1.,max(0.,fraction))

    def forecast_meter_points(self, participant, day, hour):
        """Signed MWh for four 15-minute intervals from current own information.

        Flat dispatchable plans remain flat; no future dispatch or realization
        is guessed. Retail/VPP meters aggregate client grid demand exactly once.
        """
        if participant.profile_id:
            return tuple(p['grid_mwh'] for p in self.forecast_factory_points(participant.id,day,hour))
        if participant.kind in {'retailer','vpp'}:
            clients = [self.forecast_factory_points(c,day,hour) for c in participant.client_ids]
            return tuple(sum(points[i]['grid_mwh'] for points in clients) for i in range(4))
        if participant.kind == 'generator' and participant.archetype == 'hydro':
            return tuple(-value for value in self.planned_hydro_points(participant.id,day,hour))
        asset = self.assets.get(participant.id)
        if participant.kind == 'generator' and asset and participant.archetype in {'solar','wind'}:
            if participant.archetype == 'solar':
                factors = self._forecast_solar_factors(day,hour)
            else:
                absolute = (day-self.start_day).days*96+hour*4
                lead = max(0,absolute-self.step)
                drift = (self._weather_projection(lead+4)[lead:lead+4]
                         if lead+4<=MAX_FORECAST_POINTS+96 else [(.35,.4)]*4)
                factors = tuple(min(1.,max(0.,w[1]*self.controls['wind_resource'])) for w in drift)
            return tuple(-asset['capacity_mw']*factor*self.dt for factor in factors)
        value = self.forecast_hourly(participant,day,hour)
        return ((-value if participant.kind == 'generator' else value)/4,)*4

    def planned_battery_points(self, owner, day, hour):
        """Held setpoint, finite inventory and efficiency, interval by interval."""
        battery = self.batteries.get(owner)
        power = self.battery_plans.get(owner,0.)
        if battery is None or not power:
            return (0.,)*4
        start = (day-self.start_day).days*96+hour*4
        eta = battery['efficiency']
        available = ((battery['capacity_mwh']-battery['stored_mwh'])/eta
                     if power>0 else battery['stored_mwh']*eta)
        magnitude = abs(power)
        points = []
        for step in range(start,start+4):
            if step<self.step:
                points.append(0.)
                continue
            remaining = max(0.,available-magnitude*max(0,step-self.step)*self.dt)
            energy = min(magnitude*self.dt,remaining)
            points.append(energy if power>0 else -energy)
        return tuple(points)

    def set_battery_plan(self, owner, power):
        b = self.batteries.get(owner)
        if b is None or type(power) not in (int,float) or not isfinite(power) or abs(power)>b['power_mw']:
            raise ValueError('battery setpoint exceeds owned power capability')
        self.battery_plans[owner] = float(power)

    def planned_battery_hourly(self, owner, day, hour):
        """Signed grid MWh under the current held setpoint and own inventory.

        Project from the next uncommitted quarter, including energy used before
        the requested hour. Assume the grid accepts/supplies the setpoint; future
        shortages, spill and plan changes are unknown. No realized future path
        is sampled, and this is neither a delivery guarantee nor a market limit.
        """
        battery = self.batteries.get(owner)
        power = self.battery_plans.get(owner, 0.)
        if battery is None or not power:
            return 0.
        start = (day - self.start_day).days * 96 + hour * 4
        duration = max(0, start + 4 - max(start, self.step)) * self.dt
        if not duration:
            return 0.
        lead_hours = max(0, start - self.step) * self.dt
        stored = battery['stored_mwh']
        eta = battery['efficiency']
        if power > 0:
            remaining = max(0., battery['capacity_mwh'] - stored - power * lead_hours * eta)
            return min(power * duration, remaining / eta)
        remaining = max(0., stored + power * lead_hours / eta)
        return -min(-power * duration, remaining * eta)

    def _breakdown(self, key, day, curtail=True):
        m = self.production[key]
        signature = (key,day,curtail,m.plans.get(day),m.recovery_targets.get(day),len(m.curtailments))
        if signature not in self._production_cache:
            # Signature-specific derived arrays are read-only; sharing frozen values
            # avoids copying every factory's full-day profile on each order.
            # With no curtailment on this date, both views are exactly the same.
            # Keep both full signatures so a later event/plan invalidates them.
            equivalent = not any(event.day == day for event in m.curtailments)
            other = (key,day,not curtail,m.plans.get(day),m.recovery_targets.get(day),len(m.curtailments))
            if equivalent and other in self._production_cache:
                self._production_cache[signature] = self._production_cache[other]
            else:
                self._production_cache[signature] = immutable_record({
                    **m.actual_breakdown(day, apply_curtail=curtail),
                    'fixed_mw':m.hourly_parts(day)[0]})
        return self._production_cache[signature]

    def propose(self, day, point, generation_plans):
        """Calculate a candidate interval without committing physical state."""
        if (day-self.start_day).days*96+point != self.step: raise ValueError('physical interval must advance sequentially')
        cloud = max(0.,min(.95,.35+.96*(self.cloud-.35)+self._rng('weather').gauss(0,.06)))
        wind = max(.02,min(.95,.4+.97*(self.wind_factor-.4)+.3*(cloud-self.cloud)+self._rng('wind').gauss(0,.035)))
        hour = (point+.5)/4; scenario = self.options.get('scenario','normal')
        solar_factor = solar_shape(day,hour)*(1-cloud)*self.controls['solar_resource']
        if scenario == 'cloudy' and 10 <= hour < 16: solar_factor *= .25
        lines = deepcopy(self.lines)
        if scenario in {'congested','tight'}:
            for line in lines: line['capacity_mw'] *= .3
        candidate_production = deepcopy(self.production_state)
        added = {}
        if day not in self._daily_tasks:
            for key,m in self.production.items():
                fixed,flex = m.hourly_parts(day, 'normal')
                task = sum(fixed)+sum(flex)
                if self.cooling and key==self.cooling.client_id:task*=self.cooling.it_fraction
                candidate_production[key]['task_units'] += task
                candidate_production[key]['remaining_units'] += task
                added[key] = task
        requested = {}; gross = {}; onsite = {}; full_gross = {}; cooling_components={}
        demand = {node:0. for node in NODES}
        for key,m in self.production.items():
            actual = self._breakdown(key,day)
            g = min(actual['gross_mwh'][point], candidate_production[key]['remaining_units'])
            if self.cooling and key==self.cooling.client_id and self.cooling.energy_enabled:
                temperature=self.cooling.actual();it=actual['gross_mwh'][point]*self.cooling.it_fraction
                auxiliary=self.cooling.power(temperature)*self.dt;g=it+auxiliary
                cooling_components[key]={'source':'training_assumption','temperature_celsius':temperature,
                    'it_demand_mwh':it,'cooling_demand_mwh':auxiliary,'cooling_mw':auxiliary/self.dt,
                    'reference_it_mw':self.cooling.it_reference_mw,'max_cooling_mw':self.cooling.maximum}
            own = m.onsite_supply(g,actual['fixed_mw'][point//4],max(0.,solar_factor),self.dt)
            local = own['pv_mwh']+own['waste_heat_mwh']
            requested[key] = max(0.,g-local); gross[key]=g; onsite[key]=local
            full_gross[key] = self._breakdown(key,day,False)['gross_mwh'][point]
            if key in cooling_components:full_gross[key]*=self.cooling.it_fraction
            demand[m.profile['zone']] += requested[key]/self.dt
        peak=max(0.,sin(pi*(hour-16)/8))
        background={'west':1.6,'central':2.+peak*1.2,'east':1.5}
        for node in NODES:
            background[node] *= self.scale*self.controls['load_factor']; demand[node] += background[node]
        charge = {}; discharge = {}; injections = dict.fromkeys(NODES,0.)
        candidate_batteries = deepcopy(self.batteries)
        for owner,b in self.batteries.items():
            plan = self.battery_plans.get(owner,0.)
            charge[owner]=min(max(plan,0.),(b['capacity_mwh']-b['stored_mwh'])/(self.dt*b['efficiency']))
            discharge[owner]=min(max(-plan,0.),b['stored_mwh']*b['efficiency']/self.dt)
            node=self.assets['battery:'+owner]['node']; demand[node]+=charge[owner]; injections[node]+=discharge[owner]
        candidate_generation=deepcopy(self.generator_state); specs=[]; water_flows={}; new_events=[]
        if point == 40 and scenario in {'outage','tight','cloudy'}:
            new_events.append({'id':f'teacher:{day}:{scenario}',
                               'kind':'cloudy_supply' if scenario=='cloudy' else 'thermal_outage',
                               'source':'teacher_scenario','effective_step':self.step,
                               'published_step':self.step+1,'expected_return_step':self.step+24})
        if point == 0 and scenario in {'congested','tight'}:
            new_events.append({'id':f'teacher:lines:{day}','kind':'line_capacity_reduction',
                               'source':'teacher_scenario','effective_step':self.step,'published_step':self.step+1})
        residual=max(0.,sum(demand.values())-sum(injections.values()))
        renewable=sum(a['capacity_mw']*(solar_factor if a['kind']=='solar' else wind*self.controls['wind_resource'])
                      for a in self.assets.values() if a['kind'] in {'solar','wind'})
        thermal_total=sum(a['capacity_mw'] for a in self.assets.values() if a['kind']=='thermal')
        for key,a in self.assets.items():
            if a['kind'] not in {'solar','wind','hydro','thermal'}: continue
            kind=a['kind']; s=candidate_generation[key]; conf=self.fleet[kind]; share=a['share']
            fraction=generation_plans.get((key,day),1.)
            cap=a['capacity_mw']*fraction; minimum=0.
            if kind=='solar': maximum=cap*min(1.,solar_factor); cost=0.
            elif kind=='wind': maximum=cap*min(1.,wind*self.controls['wind_resource']); cost=10.
            elif kind=='hydro':
                inflow=conf['daily_water_mwh']*share*self.controls['hydro_inflow']/96/WATER_MWH_PER_M3
                available=s['reservoir_m3']+inflow; spill=max(0.,available-a['reservoir_capacity_m3']); available-=spill
                maximum=min(cap,available*WATER_MWH_PER_M3/self.dt,s['previous_mw']+conf['ramp_mw_per_point']*share)
                minimum=min(maximum,max(0.,s['previous_mw']-conf['ramp_mw_per_point']*share))
                water_flows[key]={'before_m3':s['reservoir_m3'],'inflow_m3':inflow,'spill_m3':spill,'available_m3':available}
                cost=80.
            else:
                available = not (scenario in {'outage','tight'} and 10<=hour<16)
                if self.step>=s['repair_step'] and self._rng('fault:'+key).random()<1-exp(-.002*self.dt):
                    s['repair_step']=self.step+8
                    new_events.append({'id':f'{key}:{self.step}','asset_id':key,'kind':'thermal_outage',
                                       'effective_step':self.step,'published_step':self.step+1,'expected_return_step':s['repair_step']})
                available = available and self.step>=s['repair_step']
                target=max(0.,residual-renewable)*a['capacity_mw']/thermal_total if thermal_total else 0.
                if available and not s['on'] and target>conf['min_mw']*share and s['down_points']>=conf['min_down_points']:
                    s.update(on=True,shutting_down=False,run_points=0,starts=s['starts']+1)
                if s['on'] and target<conf['min_mw']*share*.5 and s['run_points']>=conf['min_up_points']:
                    s['shutting_down']=True
                ramp=conf['ramp_mw_per_point']*share
                if not available:
                    # Forced outages override normal ramp and minimum-up requirements.
                    maximum=minimum=0.; s.update(on=False,shutting_down=False,run_points=0)
                elif not s['on']: maximum=0.
                elif s['shutting_down']:
                    maximum=minimum=max(0.,s['previous_mw']-ramp)
                else:
                    maximum=min(cap,s['previous_mw']+ramp)
                    minimum=min(maximum,max(conf['min_mw']*share,s['previous_mw']-ramp))
                cost=self.controls['coal_cost_yuan_per_mwh']
            specs.append({'id':key,'node':a['node'],'minimum':minimum,'maximum':max(minimum,maximum),'cost':cost})
        specs.append({'id':'physical_import','node':'central','minimum':0.,
                      'maximum':self.assets['physical_import']['capacity_mw'],'cost':450.})
        result=dc_dispatch(specs,demand,injections,lines)
        raw_prices = dict(result['prices_yuan_per_mwh'])
        result['raw_nodal_marginal_yuan_per_mwh'] = raw_prices
        low, high = self.price_bounds
        result['prices_yuan_per_mwh'] = {node:min(high,max(low,price)) for node,price in raw_prices.items()}
        result['settlement_price_policy'] = {'kind':'configured_training_floor_cap','floor_yuan_per_mwh':low,'cap_yuan_per_mwh':high}
        fractions={node:1-result['unserved_mw'][node]/demand[node] if demand[node] else 1. for node in NODES}
        meters={key:-mw*self.dt for key,mw in result['asset_generation_mw'].items()}
        produced={}; lost={}
        for key,m in self.production.items():
            delivered=requested[key]*fractions[m.profile['zone']]
            meters[key]=delivered
            produced[key]=onsite[key]+delivered
            remaining=candidate_production[key]['remaining_units']
            if key in cooling_components:
                c=cooling_components[key];served=produced[key]
                it_served=served*c['it_demand_mwh']/gross[key] if gross[key] else 0.
                c.update(served_total_mwh=served,it_served_mwh=it_served,cooling_served_mwh=served-it_served,
                         unserved_total_mwh=max(0.,gross[key]-served),
                         cooling_shed_mwh=max(0.,c['cooling_demand_mwh']-(served-it_served)))
                produced[key]=min(remaining,it_served)
            s=candidate_production[key]; s['remaining_units']=max(0.,s['remaining_units']-produced[key]); s['produced_units']+=produced[key]
            lost[key]=max(0.,full_gross[key]-produced[key])
            if key in cooling_components:lost[key]=max(0.,min(full_gross[key],remaining)-produced[key])
        storage_flows={}
        for owner,b in candidate_batteries.items():
            node=self.assets['battery:'+owner]['node']; ch=charge[owner]*fractions[node]
            injected=injections[node]; used_fraction=1-result['injection_spill_mw'][node]/injected if injected else 1.
            dis=discharge[owner]*used_fraction
            before=b['stored_mwh']; b['stored_mwh']=before+ch*self.dt*b['efficiency']-dis*self.dt/b['efficiency']
            if not -1e-8<=b['stored_mwh']<=b['capacity_mwh']+1e-8: raise RuntimeError('battery inventory violation')
            b['stored_mwh']=max(0.,min(b['capacity_mwh'],b['stored_mwh']))
            meters['battery:'+owner]=(ch-dis)*self.dt
            storage_flows[owner]={'before_mwh':before,'charge_mwh':ch*self.dt,'discharge_mwh':dis*self.dt,'after_mwh':b['stored_mwh'],'efficiency':b['efficiency']}
        for key,s in candidate_generation.items():
            mw=result['asset_generation_mw'][key]; s['previous_mw']=mw
            if key in water_flows:
                water=water_flows[key]; release=mw*self.dt/WATER_MWH_PER_M3
                s['reservoir_m3']=max(0.,water['available_m3']-release)
                water.update(release_m3=release,after_m3=s['reservoir_m3'])
            elif self.assets[key]['kind']=='thermal':
                if s['shutting_down'] and mw<=1e-9: s.update(on=False,shutting_down=False,run_points=0,down_points=0)
                if s['on']: s['run_points']+=1; s['down_points']=0
                else: s['down_points']+=1
        for node in NODES:
            meters['background:'+node]=background[node]*fractions[node]*self.dt
            meters['dump:'+node]=result['dump_mw'][node]*self.dt
        if abs(sum(meters.values()))>1e-6: raise RuntimeError('physical meters do not balance')
        load_q=sum(max(0.,q) for key,q in meters.items() if self.assets[key]['kind'] not in {'dump'})
        weighted=sum(max(0.,q)*result['prices_yuan_per_mwh'][self.assets[key]['node']]
                     for key,q in meters.items() if self.assets[key]['kind'] not in {'dump'})
        user_price=weighted/load_q if load_q else sum(result['prices_yuan_per_mwh'].values())/3
        user_price=min(high,max(low,user_price))  # floating-point residue of a bounded weighted mean
        rent=sum(result['flows_mw'][line['id']]*(raw_prices[line['target']]-raw_prices[line['source']])*self.dt for line in lines)
        row={**result,'step':self.step,'day':day.isoformat(),'point':point,'cloud':cloud,'wind_factor':wind,
             'solar_factor':max(0.,solar_factor),
             'meters_mwh':meters,'requested_mw':demand,'served_fraction_by_zone':fractions,'lines':lines,
             'user_price_yuan_per_mwh':user_price,'network_congestion_rent_yuan':rent,
             'water':water_flows,'storage':storage_flows,'produced_units':produced,'lost_output_mwh':lost,
             'tasks_added_units':added,'generation_bounds':{g['id']:[g['minimum'],g['maximum']] for g in specs},
             'thermal_state':{key:deepcopy(s) for key,s in candidate_generation.items() if self.assets[key]['kind']=='thermal'}}
        if cooling_components:row['data_center_cooling']=cooling_components
        return row, {'generation':candidate_generation,'production':candidate_production,'batteries':candidate_batteries,
                     'cloud':cloud,'wind_factor':wind,'events':new_events,'day':day}

    def commit(self,row,state):
        if row['step'] != self.step: raise ValueError('stale physical candidate')
        self.generator_state=state['generation']; self.production_state=state['production']; self.batteries=state['batteries']
        self.cloud=state['cloud']; self.wind_factor=state['wind_factor']; self.events.extend(state['events'])
        self._daily_tasks.add(state['day']); self.rows.append(row)
        if row['day'] not in self._day_rows:
            self._day_rows[row['day']] = RecordRange(self.rows, len(self.rows)-1, len(self.rows))
        else:
            self._day_rows[row['day']].stop = len(self.rows)
        self.step+=1
        # No obsolete issuance curve survives into transaction copies.
        self._hydro_projection_cache.clear()
        # Retain only the current day's immutable load preparation cache.
        self._production_cache={key:value for key,value in self._production_cache.items() if key[1]==state['day']}

    def day_rows(self, day): return self._day_rows.get(day.isoformat(),[])

    def public_history(self, limit=None):
        # Packed rows carry small published scalars. Polling never has to decode
        # every old asset meter/generator dictionary just to redraw this table.
        if limit is not None and (type(limit) is not int or limit < 1):
            raise ValueError('invalid public history limit')
        start = max(0, len(self.rows)-limit) if limit is not None else 0
        return [physical_summary(row) if 'meters_mwh' in row else dict(row)
                for row in self.rows.iter_summaries(start=start)]

    def settlement_rows(self, day=None):
        if day is None:
            return self.rows.iter_inputs()
        rows = self._day_rows.get(day.isoformat())
        if rows is None:
            return iter(())
        if isinstance(rows, RecordRange):
            return self.rows.iter_inputs(rows.start, rows.stop)
        # Preserve compatibility with existing hand-built in-memory fixtures.
        return iter(rows)

    def cache_meter_totals(self, day):
        key = day.isoformat()
        if key not in self._meter_totals and len(self.day_rows(day)) == 96:
            rows = list(self.settlement_rows(day))
            actors = rows[0]['meters_mwh']
            # Same point order and built-in sum as sum(TrainingRoom._actual).
            self._meter_totals[key] = immutable_record({
                actor: sum(row['meters_mwh'].get(actor, 0.) for row in rows) for actor in actors})

    def realized_meter_sum(self, actor, day):
        self.cache_meter_totals(day)
        cached = self._meter_totals.get(day.isoformat())
        if cached is not None:
            return cached.get(actor, 0.)
        return sum(row['meters_mwh'].get(actor, 0.) for row in self.settlement_rows(day))

    def compact_history(self, current_day, *, finished=False):
        # Older hand-built fixtures may still have day lists. Replace their
        # duplicate owners with views before packing the historical prefix.
        for day, rows in list(self._day_rows.items()):
            if not isinstance(rows, RecordRange) and rows:
                self._day_rows[day] = RecordRange(self.rows, rows[0]['step'], rows[-1]['step']+1)
        current = self._day_rows.get(current_day)
        stop = len(self.rows) if finished or current is None else current.start
        self.rows.pack_before(stop)

    def account_meter(self,row,participant):
        if participant.kind in {'retailer','vpp'}:
            return sum(row['meters_mwh'][c] for c in participant.client_ids)+row['meters_mwh'].get('battery:'+participant.id,0.)
        return row['meters_mwh'].get(participant.id,0.)

    def resources(self, owner):
        result={}
        if owner in self.batteries: result['battery']=deepcopy(self.batteries[owner]); result['battery']['planned_mw']=self.battery_plans.get(owner,0.)
        if owner in self.generator_state and 'reservoir_m3' in self.generator_state[owner]:
            result['hydro']={**deepcopy(self.generator_state[owner]),'capacity_m3':self.assets[owner]['reservoir_capacity_m3']}
        if owner in self.production_state: result['production']=deepcopy(self.production_state[owner])
        clients=next((p.client_ids for p in self.roster if p.id==owner),())
        if clients: result['portfolio_production']={key:deepcopy(self.production_state[key]) for key in clients}
        if self.cooling and (owner==self.cooling.client_id or self.cooling.client_id in clients):
            last=next((r.get('data_center_cooling',{}).get(self.cooling.client_id) for r in reversed(self.rows) if self.cooling.client_id in r.get('data_center_cooling',{})),None)
            result['temperature_cooling']={'client_id':self.cooling.client_id,'source':'training_assumption',
                'last_committed':deepcopy(last),'it_reference_mw':self.cooling.it_reference_mw,'max_cooling_mw':self.cooling.maximum}
        return result
