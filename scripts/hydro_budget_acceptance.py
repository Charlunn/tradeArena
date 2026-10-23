"""Fixed synthetic hydro budgets; existing conversion/dispatch, no water valuation."""
from dataclasses import asdict,replace
from datetime import date
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:sys.path.insert(0,str(ROOT))
from arena.config import load_rules_for_date
from arena.generation import fleet_config
from arena.roster import make_roster
from arena.room import TrainingRoom,token_hash

HYDRO='gen_hydro_001';RETAILER='retailer_001';RID='hydrobudg001'
START=date(2026,10,28);END=date(2026,10,31)


def make_room(budget,mode='cost_plus',native=False):
    original={p.id:p for p in make_roster()}
    clients=('load_data_center_010','load_food_processing_010')
    roster=[original['gen_'+k+'_001'] for k in ('solar','wind','hydro','thermal')]
    roster += [replace(original[c],kind='retail_customer',side='none',claimable=False,retailer_id=RETAILER) for c in clients]
    roster += [replace(original[RETAILER],client_ids=clients)]
    fleet=fleet_config();fleet['hydro']['daily_water_mwh']=budget
    r=TrainingRoom(replace(load_rules_for_date(START),initial_user_contract_ratio=0.),START,73,token_hash('virtual-host'),token_hash('virtual-invite'),
        generation_snapshot=fleet,roster_saved=[asdict(p) for p in roster],roster_settings={'generation_scale':1,'industry_base_load_factor':.07},
        training_end_day=END,clock_options={'mode':'manual'},
        physical_options={'npc_enabled':native,'npc_arrivals':native,'npc_policy':'enterprise-reconstruction-v1','npc_production_plans':True,
         'retail_contract':{'mode':mode,'rate_yuan_per_mwh':5. if mode=='cost_plus' else 260.}})
    r.room_id=RID;r.record_decisions=True
    return r


def capture(r,directory):
    from tests.test_retail_http_boundary import snapshot
    from scripts.check_long_enterprise import digest
    from datetime import timedelta
    base=snapshot(r,directory)
    extra={'npc':digest([{k:s.export() for k,s in r.npc_states.items()}]),
        'arrival':digest([r.npc_arrival_queue.export(),r.npc_arrival_cursor,r.npc_arrival_budgets,r.last_ai_point,r.ai_rounds_today]),
        'configuration':digest([r.scenario_controls,r.roster_settings,r.spot_rules,r.generation_snapshot]),
        'weather':digest([r.physical.cloud,r.physical.wind_factor,r.physical.events,r.physical._daily_tasks]),
        'positions':digest([actor,(START+timedelta(days=d)),h,r._position(actor,START+timedelta(days=d),h)] for actor in sorted(r.participants) for d in range(4) for h in range(24))}
    return {'base':base,'extra':extra}


def water_check(r):
    from math import fsum
    from arena.physical_world import WATER_MWH_PER_M3
    rows=list(r.physical.rows);waters=[x['water'][HYDRO] for x in rows]
    for i,(row,w) in enumerate(zip(rows,waters)):
        assert abs(w['before_m3']+w['inflow_m3']-w['spill_m3']-w['release_m3']-w['after_m3'])<1e-6
        assert 0<=w['after_m3']<=r.physical.assets[HYDRO]['reservoir_capacity_m3']+1e-6
        assert abs(w['release_m3']*WATER_MWH_PER_M3-row['asset_generation_mw'][HYDRO]*.25)<1e-10
        if i:assert w['before_m3']==waters[i-1]['after_m3']
    totals={key:fsum(w[key] for w in waters) for key in ('inflow_m3','spill_m3','release_m3')}
    residual=waters[0]['before_m3']+totals['inflow_m3']-totals['spill_m3']-totals['release_m3']-waters[-1]['after_m3']
    assert abs(residual)<1e-6
    return {'initial_m3':waters[0]['before_m3'],'final_m3':waters[-1]['after_m3'],**totals,
        'generated_mwh':totals['release_m3']*WATER_MWH_PER_M3,'cumulative_residual_m3':residual,
        'midnight_steps':[i for i in (96,192,288) if waters[i]['before_m3']==waters[i-1]['after_m3']]}


def run_case(budget,mode,out,resume=False,expected=None):
    import json,time,hashlib,subprocess
    from collections import Counter
    from copy import deepcopy
    from contextlib import ExitStack
    from unittest.mock import patch
    from math import floor,fsum
    from arena import server,npc_controller
    from arena.management import Management
    from arena.retail_contracts import money
    from scripts.check_long_enterprise import audit_fixture,policy_boundary,check_intervals,plain,digest
    from scripts.check_retail_adjustments import verify_projection
    out=Path(out);out.mkdir(parents=True,exist_ok=False);data=out/'data';began=time.monotonic()
    checkpoints={};samples=[];counts=Counter();actual=npc_controller._declaration
    def observe(r,actor,*args,**kw):
        if actor!=HYDRO:return actual(r,actor,*args,**kw)
        assessment=kw.setdefault('assessment',{})
        with patch.object(r.physical,'_rng',side_effect=AssertionError('future actual draw')),patch.object(r.physical,'propose',side_effect=AssertionError('future dispatch')):
            proposal=actual(r,actor,*args,**kw)
        samples.append(plain({'step':r.physical.step,'day':args[0],'hour':args[1],
            'water':deepcopy(r.physical.generator_state[HYDRO]),'planned_mwh':r.planned_meter_hourly(HYDRO,args[0],args[1]),
            'proposal':proposal,'assessment':assessment}))
        return proposal
    with audit_fixture() as ids,policy_boundary(),patch.object(npc_controller,'_declaration',side_effect=observe):
        r=make_room(budget,mode,native=True);r.start();last=0
        # Exercise the real policy quote even when endogenous counterparty
        # demand fills cheaper sellers first. This is declared virtual test
        # liquidity, not a replacement for either side's native policy.
        from arena.npc_schedule import profile_for_room
        issued=r.earliest_delivery;assessment={}
        with patch.object(r.physical,'_rng',side_effect=AssertionError('future draw')),patch.object(r.physical,'propose',side_effect=AssertionError('future dispatch')):
            proposal=actual(r,HYDRO,issued,0,profile_for_room(r,HYDRO),100,assessment=assessment)
        assert proposal and proposal['side']=='sell'
        quantity=min(proposal['quantity_mwh'],floor(r._forecast(RETAILER,issued,0)*1000)/1000)
        assert quantity>=.001
        history=digest(r.physical.rows);inventory=deepcopy(r.physical.generator_state)
        r.submit(HYDRO,'sell',issued,0,proposal['price'],proposal['quantity_mwh'])
        r.submit(RETAILER,'buy',issued,0,proposal['price'],quantity)
        assert len(r.market.trades)==1 and r.market.trades[0].seller_id==HYDRO
        assert digest(r.physical.rows)==history and r.physical.generator_state==inventory
        policy_fill=plain({'proposal':proposal,'assessment':assessment,'synthetic_counterparty_quantity_mwh':quantity,
            'trade':r.market.trades[0],'basis':'real policy quote executed against explicit isolated test liquidity;not two spontaneous native decisions'})
        while True:
            check_intervals(r,last,counts);last=r.physical.step
            if r.physical.step in (95,136,191,232) or r.finished:
                server.save_room(RID,r,directory=data);key=str(r.physical.step);before=capture(r,data)
                checkpoints[key]=before
                if expected:assert before==expected['checkpoints'][key],f'live mismatch at{key}'
                if resume and not r.finished:
                    archive=data/(RID+'.json');original_bytes=archive.read_bytes();original_ids=ids[0]
                    r=server.load_room(RID,directory=data,management=Management(data/'management.json'))
                    assert original_ids==ids[0],'restore created original audit IDs'
                    assert archive.read_bytes()==original_bytes,'restore rewrote archive'
                    assert capture(r,data)==before,f'restore mismatch at{key}'
            if r.finished:break
            r.advance_tick()
        assert r.physical.step==384 and r.npc_enabled and r.uses_enterprise_arrivals
        assert set(checkpoints)=={'95','136','191','232','384'},'all reachable before/after-midnight restore points required'
        hydro_trades=[t for t in r.market.trades if t.seller_id==HYDRO or t.buyer_id==HYDRO]
        assert samples and hydro_trades,'native hydro observations and actual policy-quote fill required'
        water=water_check(r);retail=verify_projection(r)
        day_rows={}
        for d in sorted({x['day'] for x in r.physical.rows}):
            from datetime import date
            day=date.fromisoformat(d);physical=list(r.physical.day_rows(day))
            original=[r._interval_account(HYDRO,row,final=False) for row in physical]
            bill=next(b for b in r.settlements[HYDRO] if b.delivery_day==day)
            assert money(fsum(b['cash_yuan'] for b in original))==money(bill.total_yuan)
            day_rows[d]={'actual_generation_mwh':-fsum(row['meters_mwh'][HYDRO] for row in physical),
                'original_cash_yuan':fsum(x['cash_yuan'] for x in original),'original_daily_bill':plain(bill),
                'interval_accounts':original}
        result={'budget_mwh_per_day':budget,'mode':mode,'seed':73,'subjects':7,'points':384,
            'checkpoints':checkpoints,'water':water,'retail':retail,'hydro_daily':day_rows,
            'policy_quote_fill':policy_fill,'hydro_trades':plain(hydro_trades),
            'native_hydro_trades_excluding_fixture':sum(t.id!=r.market.trades[0].id for t in hydro_trades),
            'orders':len(r.market.orders),'trades':len(r.market.trades),
            'policy_samples':samples,'seconds':time.monotonic()-began,'final':capture(r,data)}
    (out/'report.json').write_text(json.dumps(result,ensure_ascii=False,indent=2,default=str))
    replay=out/'fresh-replay.json'
    subprocess.run([sys.executable,__file__,'--replay',str(data),'--report',str(replay)],cwd=ROOT,check=True)
    assert json.loads(replay.read_text())==result['final'],'independent complete replay mismatch'
    result['independent_replay_equal']=True
    (out/'report.json').write_text(json.dumps(result,ensure_ascii=False,indent=2,default=str))
    return result


if __name__=='__main__':
    import argparse,json
    from arena import server
    from arena.management import Management
    p=argparse.ArgumentParser();p.add_argument('--replay',type=Path,required=True);p.add_argument('--report',type=Path,required=True);a=p.parse_args()
    r=server.load_room(RID,directory=a.replay,management=Management(a.replay/'management.json'))
    a.report.write_text(json.dumps(capture(r,a.replay),indent=2))
