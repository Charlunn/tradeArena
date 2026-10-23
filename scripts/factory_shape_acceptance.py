"""Local acceptance oracle for factory planning's hourly approximation.

No policy is replaced. Quarter is a15minute interval. Shape scores are a
counterfactual under the same published beliefs, not future realized bills.
"""
from collections import Counter
from copy import deepcopy
from dataclasses import asdict, replace
from datetime import date
from math import fsum
from pathlib import Path
import json, subprocess, sys, time
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path: sys.path.insert(0,str(ROOT))
from arena import server
from arena.config import load_rules_for_date
from arena.room import TrainingRoom,token_hash
from arena.roster import make_roster
from arena.production import profiles
from arena.npc_beliefs import public_beliefs
from arena.npc_schedule import profile_for,EnterpriseState
from arena.npc_production import prepare_factory_plan
from arena.npc_controller import _trade_cash
from arena.npc_utility import upper_tail_mean
from arena.settlement import volume_difference_point
from arena.retail_contracts import money
from arena.management import Management
from arena import npc_arrival_adapter
from scripts.check_long_enterprise import digest,audit_fixture,policy_boundary,check_intervals
from scripts.check_retail_adjustments import verify_projection
from tests.test_retail_http_boundary import snapshot

ACTOR='load_cement_002';RID='factoryshp01';START=date(2026,10,28);END=date(2026,10,31)


def make_room(mode='cost_plus',*,seed=7,solar=1.5,coverage=.7,native=False,zero_pv=False,load_factor=.07):
    original={p.id:p for p in make_roster()};catalog=profiles();industrial={}
    for p in original.values():
        if p.kind=='industrial' and p.profile_id and 0<catalog[p.profile_id]['flex_hours']<24:
            industrial.setdefault(p.profile_id,p)
    rows=[original['gen_'+k+'_001'] for k in ('solar','wind','hydro','thermal')]+list(industrial.values())
    clients=('load_data_center_010','load_oil_gas_010')
    rows += [replace(original[c],kind='retail_customer',side='none',claimable=False,retailer_id='retailer_001') for c in clients]
    rows += [replace(original['load_food_processing_010'],kind='retail_customer',side='none',claimable=False,retailer_id='vpp_001'),
             replace(original['vpp_001'],client_ids=('load_food_processing_010',)),replace(original['retailer_001'],client_ids=clients)]
    overrides={ACTOR:{**catalog[original[ACTOR].profile_id],'onsite_pv_mw':0.}} if zero_pv else None
    r=TrainingRoom(replace(load_rules_for_date(START),initial_user_contract_ratio=coverage),START,seed,
        token_hash('virtual-host'),token_hash('virtual-invite'),training_end_day=END,horizon_days=1,
        roster_saved=[asdict(p) for p in rows],roster_settings={'generation_scale':1,'industry_base_load_factor':load_factor},
        profile_snapshots=overrides,scenario_controls={'solar_resource':solar},clock_options={'mode':'manual'},
        physical_options={'npc_enabled':native,'npc_policy':'enterprise-reconstruction-v1','npc_arrivals':native,
            'npc_production_plans':True,'retail_contract':{'mode':mode,'rate_yuan_per_mwh':5. if mode=='cost_plus' else 260.}})
    r.room_id=RID;r.record_decisions=True
    return r


def analyze(r,actor=ACTOR,profile=None):
    day=r.earliest_delivery;model=r.production[actor];beliefs=public_beliefs(r,day)
    profile=profile or profile_for(r.seed,actor,'industrial');book=r.contract_book
    contract=[r._position(actor,day,h) for h in range(24)]
    cash=[book.terms(actor,day,h)[1]+_trade_cash(r,actor,day,h) for h in range(24)]
    curves={};gross={}
    for mode in ('normal','avoid_peak'):
        fixed,flex=model.hourly_parts(day,mode);gross[mode]=fsum(fixed)+fsum(flex);curves[mode]=[]
        for h in range(24):
            raw=[p['grid_mwh'] for p in r.physical.forecast_factory_points(actor,day,h,mode)]
            total=r.physical.forecast_factory_hourly(actor,day,h,mode)
            shape=[q*total/fsum(raw) for q in raw] if fsum(raw) else [0.]*4
            shape[-1]+=total-fsum(shape)
            assert abs(fsum(shape)-total)<1e-12
            curves[mode].append({'raw_published_mwh':raw,'flat_mwh':[total/4]*4,'shape_mwh':shape,'hour_total_mwh':total})
    assert abs(gross['normal']-gross['avoid_peak'])<1e-6
    result={}
    for kind in ('flat','shape'):
        candidates={}
        for mode in curves:
            daily=[]
            for probability,load,offset in ((.2,.9,-1),(.6,1.,0),(.2,1.1,1)):
                costs=[]
                for h,b in enumerate(beliefs):
                    price=min(r.rules.spot_price_max,max(r.rules.spot_price_min,b.reference+offset*b.uncertainty))
                    fallback={'price_yuan_per_kwh':min(r.rules.fusion_price_max,max(0.,b.persistence))}
                    for q in curves[mode][h][kind+'_mwh']:
                        value,pending=volume_difference_point(q*load,contract[h]/4,cash[h]/4,price,r.spot_rules,
                            'user',fallback_reference=fallback,min_contract_price=0.,max_contract_price=r.rules.fusion_price_max,_cost_only=True)
                        assert not pending;costs.append(value)
                daily.append((fsum(costs),probability))
            mean=fsum(v*p for v,p in daily);tail=upper_tail_mean(daily,.2)
            candidates[mode]={'expected_yuan':mean,'tail_yuan':tail,'score_yuan':mean+profile.risk_aversion*max(0,tail-mean),
                'planned_net_mwh':fsum(c['hour_total_mwh'] for c in curves[mode])}
        saving=candidates['normal']['score_yuan']-candidates['avoid_peak']['score_yuan']
        threshold=max(1.,abs(candidates['normal']['score_yuan'])*.001)
        result[kind]={'candidates':candidates,'saving_yuan':saving,'threshold_yuan':threshold,
                      'mode':'avoid_peak' if saving>threshold else 'normal'}
    return {'actor':actor,'day':str(day),'issued_step':r.physical.step,'point':r.current_point,
        'gross_mwh':gross,'contracts_mwh':contract,'contract_cash_yuan':cash,'beliefs':[b.export() for b in beliefs],
        'curves':curves,**result,'choice_changed':result['flat']['mode']!=result['shape']['mode']}


def choose_once(r,actor=ACTOR):
    r.npc_enabled=True;day=r.earliest_delivery;profile=profile_for(r.seed,actor,'industrial');state=EnterpriseState(actor)
    before={'contracts':digest(r.contract_book.records),'physics':digest(r.physical.rows),'inventory':digest([r.physical.batteries])}
    with patch.object(r.production[actor],'actual_breakdown',side_effect=AssertionError('future actual read')), \
         patch.object(r.physical,'_rng',side_effect=AssertionError('future physical draw')):
        comparison=analyze(r,actor,profile);prepare_factory_plan(r,actor,day,profile,state)
    assert comparison['flat']['mode']==comparison['shape']['mode']==r.production[actor].plans[day]
    assert before=={'contracts':digest(r.contract_book.records),'physics':digest(r.physical.rows),'inventory':digest([r.physical.batteries])}
    return comparison,state.production_assessments[str(day)]


def business(r,directory):
    return {'base':snapshot(r,directory),'npc':digest([{k:s.export() for k,s in r.npc_states.items()}]),
        'queue':digest([r.npc_arrival_queue.export()]),'authority':digest([r.market._actions,r.market._directions])}


def run_native(mode,out):
    out=Path(out);out.mkdir(parents=True,exist_ok=True);data=out/'data';records=[];counts=Counter();begin=time.monotonic()
    actual_prepare=npc_arrival_adapter.prepare_factory_plan
    def observe(r,actor,day,profile,state):
        eligible=(actor==ACTOR and day==START.replace(day=30) and day not in r.production[actor].plans)
        comparison=analyze(r,actor,profile) if eligible else None
        actual_prepare(r,actor,day,profile,state)
        assessment=state.production_assessments.get(str(day))
        if comparison and assessment and assessment.get('applied'):
            assert comparison['flat']['mode']==comparison['shape']['mode']==assessment['mode']
            records.append({'comparison':comparison,'actual_assessment':deepcopy(assessment)})
    with audit_fixture(),policy_boundary(),patch.object(npc_arrival_adapter,'prepare_factory_plan',side_effect=observe):
        r=make_room(mode,native=True);r.start();opening=digest(r.contract_book.records);last=0
        while True:
            check_intervals(r,last,counts);last=r.physical.step
            server.save_room(RID,r,directory=data)
            if r.finished:break
            r.advance_day()
        assert len(records)==1
        assert digest(r.contract_book.records)==opening
        assert r.market.trades and r.npc_states
        live=business(r,data);report_retail=verify_projection(r)
    target=START.replace(day=30);model=r.production[ACTOR];rows=list(r.physical.day_rows(target));assert len(rows)==96
    daily=[]
    for row in rows:
        own=r.physical.realized_factory_onsite(row,ACTOR)
        assert abs(row['meters_mwh'][ACTOR]+own['pv_mwh']+own['waste_heat_mwh']-row['produced_units'][ACTOR])<1e-7
        assert row['produced_units'][ACTOR]>=0
        original=r._interval_account(ACTOR,row,final=False);final=r._interval_account(ACTOR,row)
        daily.append({'point':row['point'],'actual_grid_mwh':row['meters_mwh'][ACTOR],
            'served_gross_mwh':row['produced_units'][ACTOR],'used_onsite':own,'original':original,'final':final})
    bill=next(b for b in r.settlements[ACTOR] if b.delivery_day==target)
    assert money(fsum(x['original']['cash_yuan'] for x in daily))==money(bill.total_yuan)
    assert abs(fsum(x['actual_grid_mwh'] for x in daily)-bill.actual_load_mwh)<.00051
    result={'mode':mode,'subjects':len(r.roster),'seed':r.seed,'days':4,'points':r.physical.step,
        'records':records,'actual_plan':model.plans[target],'actual_execution_and_accounts':daily,
        'original_daily_bill_yuan':bill.total_yuan,'retail':report_retail,'business':live,
        'counts':dict(counts),'orders':len(r.market.orders),'trades':len(r.market.trades),
        'planned_gross_mwh':records[0]['comparison']['gross_mwh'],
        'actual_grid_mwh':fsum(x['actual_grid_mwh'] for x in daily),'actual_served_gross_mwh':fsum(x['served_gross_mwh'] for x in daily)}
    # A genuinely new interpreter verifies all originals and replayed plan/NPC state.
    replay=out/'fresh-replay.json'
    subprocess.run([sys.executable,str(Path(__file__)), '--replay',str(data),'--report',str(replay)],check=True,cwd=ROOT)
    assert json.loads(replay.read_text())==live
    result.update(fresh_process_exact_replay=True,seconds=time.monotonic()-begin,
        forecast_error_note='issued scenario expectation and realized noisy dispatch/bill are distinct,not required equal')
    (out/'report.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    return result


if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser();p.add_argument('--replay',type=Path,required=True);p.add_argument('--report',type=Path,required=True);a=p.parse_args()
    r=server.load_room(RID,directory=a.replay,management=Management(a.replay/'management.json'))
    a.report.write_text(json.dumps(business(r,a.replay),ensure_ascii=False,indent=2))
