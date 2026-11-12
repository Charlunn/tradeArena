"""Read-only physical diagnosis on an isolated synthetic trajectory.

No market policy/default is changed. Point counterfactuals never commit their
state and are deliberately not a feasible multi-day operating strategy.
"""
import argparse
from collections import defaultdict
from copy import deepcopy
from datetime import date, timedelta
import json
from math import fsum
from pathlib import Path
import sys
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from arena.physical_world import NODES, WATER_MWH_PER_M3, dc_dispatch
from scripts.check_full_market import build_full_case
from scripts.check_multiday_market import digest, plain, source_manifest

DT = .25


def shortage(result):
    return fsum(result['unserved_mw'].values())


def audit_row(row, specs, demand, injections, before_production, after_production):
    """Independent signed meter, nodal, storage, water and task balances."""
    residuals = {'meters_mwh': abs(fsum(row['meters_mwh'].values()))}
    for node in NODES:
        net = fsum(row['asset_generation_mw'][g['id']] for g in specs if g['node'] == node)
        net += injections[node] - row['injection_spill_mw'][node]
        net += fsum(row['flows_mw'][line['id']] *
                    (int(line['target'] == node)-int(line['source'] == node)) for line in row['lines'])
        residuals['node_'+node+'_mw'] = abs(net + row['unserved_mw'][node] - demand[node] - row['dump_mw'][node])
    residuals['storage_mwh'] = max((abs(s['before_mwh']+s['charge_mwh']*s['efficiency']-
        s['discharge_mwh']/s['efficiency']-s['after_mwh']) for s in row['storage'].values()), default=0.)
    residuals['water_mwh'] = max((abs(s['before_m3']+s['inflow_m3']-s['spill_m3']-
        s['release_m3']-s['after_m3'])*WATER_MWH_PER_M3 for s in row['water'].values()), default=0.)
    residuals['tasks_units'] = max((max(abs(s['task_units']-s['produced_units']-s['remaining_units']),
        abs(s['remaining_units']-before_production[k]['remaining_units']-
            row['tasks_added_units'].get(k,0)+row['produced_units'][k]))
        for k,s in after_production.items()), default=0.)
    if max(residuals.values()) > 1e-6:
        raise AssertionError(('physical conservation', residuals))
    return residuals


def counterfactuals(specs, demand, injections, lines, assets, batteries, charge,
                    flexible_reduction):
    """One-at-a-time bounds, not additive causes or implementable remedies."""
    results = {}
    def solve(name, gs=None, ds=None, ins=None, ls=None):
        result = dc_dispatch(gs if gs is not None else deepcopy(specs),
            ds if ds is not None else dict(demand), ins if ins is not None else dict(injections),
            ls if ls is not None else deepcopy(lines))
        results[name] = shortage(result)
    solve('baseline_replay')
    gs = deepcopy(specs)
    for g in gs:
        if assets[g['id']]['kind'] == 'thermal':
            g['maximum'] = max(g['maximum'], assets[g['id']]['capacity_mw'])
    solve('thermal_nameplate_without_outage_commitment_or_ramp', gs=gs)
    gs = deepcopy(specs)
    for g in gs:
        if assets[g['id']]['kind'] == 'hydro':
            g['maximum'] = max(g['maximum'], assets[g['id']]['capacity_mw'])
    solve('hydro_nameplate_without_water_or_ramp', gs=gs)
    gs = deepcopy(specs)
    for g in gs:
        if g['id'] == 'physical_import': g['maximum'] += fsum(demand.values())
    solve('central_import_capacity_relaxed', gs=gs)
    ls = deepcopy(lines)
    for line in ls: line['capacity_mw'] += fsum(demand.values()) + fsum(g['maximum'] for g in specs)
    solve('line_limits_relaxed_same_topology', ls=ls)
    ds = dict(demand); ins = dict.fromkeys(NODES,0.)
    for owner,b in batteries.items():
        node = assets['battery:'+owner]['node']
        ds[node] -= charge[owner]
        ins[node] += min(b['power_mw'], b['stored_mwh']*b['efficiency']/DT)
    solve('storage_max_discharge_from_actual_start_inventory', ds=ds, ins=ins)
    ds = {node:max(0., demand[node]-flexible_reduction[node]) for node in NODES}
    solve('drop_current_flexible_production_without_recovery', ds=ds)
    return results


def diagnose(world, day, point, plans):
    captured = {}
    def capture(specs, demand, injections, lines):
        captured.update(specs=deepcopy(specs), demand=dict(demand), injections=dict(injections), lines=deepcopy(lines))
        return dc_dispatch(specs, demand, injections, lines)
    before_production = deepcopy(world.production_state)
    with patch('arena.physical_world.dc_dispatch', side_effect=capture):
        row, state = world.propose(day, point, plans)
    audit = audit_row(row, **{k:captured[k] for k in ('specs','demand','injections')},
                      before_production=before_production, after_production=state['production'])
    charge = {}; flexible = dict.fromkeys(NODES,0.)
    for owner,b in world.batteries.items():
        charge[owner] = min(max(world.battery_plans.get(owner,0.),0.),
            (b['capacity_mwh']-b['stored_mwh'])/(DT*b['efficiency']))
    for key,m in world.production.items():
        actual = world._breakdown(key,day)
        available_task = before_production[key]['remaining_units']+row['tasks_added_units'].get(key,0.)
        gross = min(actual['gross_mwh'][point], available_task)
        fixed = actual['fixed_mw'][point//4]*DT
        reduced = min(gross,fixed)
        def grid(g):
            own=m.onsite_supply(g, actual['fixed_mw'][point//4],row['solar_factor'],DT)
            return max(0.,g-own['pv_mwh']-own['waste_heat_mwh'])
        flexible[m.profile['zone']] += max(0.,grid(gross)-grid(reduced))/DT
    if world.cooling:
        raise ValueError('flexible production counterfactual does not support cooling extension')
    by_kind = defaultdict(lambda: {'generated_mw':0.,'bounded_max_mw':0.,'nameplate_mw':0.})
    for g in captured['specs']:
        entry = by_kind[world.assets[g['id']]['kind']]
        entry['generated_mw'] += row['asset_generation_mw'][g['id']]
        entry['bounded_max_mw'] += g['maximum']
        entry['nameplate_mw'] += world.assets[g['id']]['capacity_mw']
    total_demand = fsum(captured['demand'].values())
    lower_bound = max(0.,total_demand-fsum(g['maximum'] for g in captured['specs'])-fsum(captured['injections'].values()))
    unmet=shortage(row)
    if lower_bound > unmet+1e-6: raise AssertionError('aggregate shortage lower bound exceeds actual')
    cfs = counterfactuals(**captured, assets=world.assets, batteries=world.batteries,
                         charge=charge, flexible_reduction=flexible) if unmet > 1e-7 else {}
    if cfs and abs(cfs['baseline_replay']-unmet)>1e-6: raise AssertionError('dispatch replay mismatch')
    result = {'day':str(day),'point':point,'requested_mwh':total_demand*DT,
        'unserved_mwh':unmet*DT,'aggregate_capacity_shortfall_lower_bound_mwh':lower_bound*DT,
        'above_aggregate_lower_bound_mwh':max(0.,unmet-lower_bound)*DT,
        'supply_by_kind':dict(by_kind),'counterfactual_unserved_mwh':{k:v*DT for k,v in cfs.items()},
        'flexible_grid_request_mwh':fsum(flexible.values())*DT,
        'storage_available_start_mwh':fsum(min(b['power_mw']*DT,b['stored_mwh']*b['efficiency']) for b in world.batteries.values()),
        'storage_dispatched_mwh':fsum(s['discharge_mwh'] for s in row['storage'].values()),
        'binding_lines':[line['id'] for line in row['lines'] if abs(row['flows_mw'][line['id']])>=line['capacity_mw']-1e-6],
        'conservation_residuals':audit}
    world.commit(row,state)
    return result, {'row':row,'dispatch_inputs':captured}


def run(seed=73, days=7, scenario='outage', output=None, reference=None):
    room=build_full_case(seed=seed,days=max(3,days),scenario=scenario)
    world=room.physical
    output=Path(output); output.parent.mkdir(parents=True,exist_ok=True)
    raw_path=output.with_suffix('.raw.jsonl')
    if output.exists() or raw_path.exists(): raise FileExistsError('use fresh evidence paths')
    rows=[]
    with raw_path.open('x',encoding='utf-8') as raw:
        for step in range(days*96):
            day=room.start_day+timedelta(days=step//96)
            result, evidence=diagnose(world,day,step%96,room.generation_plans)
            rows.append(result); raw.write(json.dumps(plain(evidence),allow_nan=False)+'\n')
    summary={k:fsum(r[k] for r in rows) for k in ('requested_mwh','unserved_mwh',
        'aggregate_capacity_shortfall_lower_bound_mwh','above_aggregate_lower_bound_mwh','storage_dispatched_mwh')}
    summary['shortage_intervals']=sum(r['unserved_mwh']>1e-7 for r in rows)
    summary['counterfactual_unserved_mwh_on_original_shortage_intervals']={k:fsum(r['counterfactual_unserved_mwh'].get(k,0.) for r in rows)
        for k in next((r['counterfactual_unserved_mwh'] for r in rows if r['counterfactual_unserved_mwh']),{})}
    summary['max_conservation_residual']=max(max(r['conservation_residuals'].values()) for r in rows)
    summary['remaining_production_task_units']=fsum(s['remaining_units'] for s in world.production_state.values())
    summary['during_teacher_outage_unserved_mwh']=fsum(r['unserved_mwh'] for r in rows if 40<=r['point']<64)
    physical_digest=digest(world.rows)
    result={'seed':seed,'days':days,'scenario':scenario,'scope':'Physical-only trajectory; no market, AI, settlement or recovery run.',
        'counterfactual_boundary':'Independent one-point relaxations on actual pre-state, not additive causal shares. Thermal restores nameplate and ignores ramp/commitment/faults; hydro ignores water/ramp. Storage inventory is reused only for independent bounds, not a sustainable multi-point schedule. Dropping flexible production loses output and does not repay task backlog. Import remains central and network constrained. Line limits retain DC topology. No default parameter changed.',
        'source':source_manifest(ROOT),'physical_digest':physical_digest,'raw_path':str(raw_path),
        'summary':summary,'points':rows}
    if reference:
        old=json.loads(Path(reference).read_text())
        result['historical_reference']={'path':str(reference),'physical_digest_match':physical_digest==old['snapshot']['components']['physical_dispatch'],
            'unserved_mwh_difference':summary['unserved_mwh']-old['summary']['unserved_mwh'],
            'requested_mwh_difference':summary['requested_mwh']-old['summary']['requested_mwh']}
    output.write_text(json.dumps(result,indent=2,allow_nan=False)+'\n')
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--seed',type=int,default=73)
    parser.add_argument('--days',type=int,default=7)
    parser.add_argument('--scenario',choices=['normal','outage','cloudy'],default='outage')
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--reference',type=Path)
    args=parser.parse_args()
    if args.days<1: parser.error('--days must be positive')
    result=run(**vars(args)); print(json.dumps({k:v for k,v in result.items() if k not in ('points','source')},indent=2))


if __name__=='__main__': main()
