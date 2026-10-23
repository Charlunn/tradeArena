"""Seven synthetic subjects, real enterprise NPCs, 33 days/two calendar months.

Correctness acceptance, not 1350-subject month performance or office LAN.
Only audit UUID/time are fixed in the disposable fixture, never policy inputs.
"""
import argparse
from collections import Counter
from collections.abc import Mapping
from contextlib import contextmanager,ExitStack
from dataclasses import asdict,is_dataclass,replace
from datetime import date,datetime,timedelta
import hashlib,json,shutil,subprocess,sys,time,itertools
from pathlib import Path
from unittest.mock import patch
from uuid import UUID
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from arena import server
from arena.config import load_rules_for_date
from arena.room import TrainingRoom,token_hash
from arena.roster import make_roster
from arena.management import Management
from arena.decision_data import DecisionStore
from scripts.analyze_same_archive import evidence
RID='longnpc00001';START=date(2026,10,29);END=date(2026,11,30)
CHECKPOINTS={'2026-10-31','2026-11-01','2026-11-15'}


def plain(value):
    if is_dataclass(value):return plain(asdict(value))
    if isinstance(value,(date,datetime)):return value.isoformat()
    if isinstance(value,Mapping):
        if all(isinstance(k,str) for k in value):return {k:plain(v) for k,v in value.items()}
        return sorted([[plain(k),plain(v)] for k,v in value.items()],key=lambda x:json.dumps(x[0],sort_keys=True))
    if isinstance(value,(tuple,list,set,frozenset)):
        rows=[plain(v) for v in value]
        return sorted(rows,key=lambda x:json.dumps(x,sort_keys=True)) if isinstance(value,(set,frozenset)) else rows
    return value


def digest(rows):
    h=hashlib.sha256()
    for row in rows:h.update(json.dumps(plain(row),sort_keys=True,separators=(',',':'),allow_nan=False).encode());h.update(b'\n')
    return h.hexdigest()


def make_room():
    original={p.id:p for p in make_roster()}
    roster=[original['gen_'+kind+'_001'] for kind in ('solar','wind','hydro','thermal')]
    direct=replace(original['load_cement_002'],kind='industrial',side='buy',retailer_id=None,claimable=True)
    client=replace(original['load_food_processing_010'],kind='retail_customer',side='none',retailer_id='vpp_001',claimable=False)
    roster += [direct,client,replace(original['vpp_001'],client_ids=(client.id,))]
    # No opening energy/reference sample: actual NPC trades must supply later
    # monthly references and exercise append-only nonzero corrections.
    r=TrainingRoom(replace(load_rules_for_date(START),initial_user_contract_ratio=0.),START,73,token_hash('virtual-host'),token_hash('virtual-invite'),
        training_end_day=END,roster_saved=[asdict(p) for p in roster],
        roster_settings={'generation_scale':1,'industry_base_load_factor':.07},clock_options={'mode':'manual'},
        physical_options={'npc_enabled':True,'npc_arrivals':True,'npc_policy':'enterprise-reconstruction-v1','npc_production_plans':True})
    r.room_id=RID;r.record_decisions=True
    return r


@contextmanager
def audit_fixture():
    count=[0]
    def next_id():count[0]+=1;return UUID(int=730000000+count[0])
    with patch('arena.decision_data.uuid4',side_effect=next_id),patch('arena.decision_data.utc_now',return_value='2026-10-29T00:00:00.000+00:00'):
        yield count


@contextmanager
def policy_boundary():
    from arena import npc_arrival_adapter
    calls=Counter()
    def guarded(name,original):
        def call(room,*args,**kwargs):
            calls[name]+=1
            with ExitStack() as stack:
                for attribute in ('_rng','propose'):
                    stack.enter_context(patch.object(room.physical,attribute,side_effect=AssertionError('policy requested unrevealed physical outcome')))
                for model in room.production.values():
                    original_actual=model.actual_breakdown
                    def visible(day,*a,_actual=original_actual,**kw):
                        assert day<room.trading_day,'policy requested full current/future actual production'
                        return _actual(day,*a,**kw)
                    stack.enter_context(patch.object(model,'actual_breakdown',side_effect=visible))
                return original(room,*args,**kwargs)
        return call
    with ExitStack() as stack:
        for name in ('prepare_factory_plan','assess_delivery_plan'):
            stack.enter_context(patch.object(npc_arrival_adapter,name,guarded(name,getattr(npc_arrival_adapter,name))))
        yield calls


def original_prefix(r,directory,points,bills,audits,monthly):
    return {'physical':digest(r.physical.rows[:points]),'interval':digest(r.interval_ledger[:points]),
        'bills':digest([actor,bill] for actor,n in sorted(bills.items()) for bill in r.settlements[actor][:n]),
        'audit':digest(itertools.islice(DecisionStore(directory/'decisions.sqlite3').iter_decisions(getattr(r,'room_id',RID)),audits)),
        'monthly':digest(r.monthly_adjustment_ledger[:monthly])}


def snapshot(r,directory):
    # Explicit business components: no repr fallbacks, rounded totals, sampling
    # or cache normalization. Every original interval/bill is streamed in full.
    parts={}
    def add(name,rows):parts[name]=digest(rows)
    add('configuration',[r.rules,r.spot_rules,r.roster,r.roster_settings,r.physical_options,r.scenario_controls,r.generation_snapshot,{k:m.profile for k,m in r.production.items()}])
    add('commands',r.commands);add('orders',r.market.orders.values());add('trades',r.market.trades);add('events',r.market.events)
    add('market_authority',[r.market._actions,r.market._directions,r.market.trading_day])
    add('contracts',[r.contract_book.records,r.contract_book.manifest])
    add('physical',r.physical.rows);add('ledger',r.interval_ledger)
    add('inventory',[r.physical.generator_state,r.physical.production_state,r.physical.batteries,r.physical.battery_plans,r.physical.cloud,r.physical.wind_factor,r.physical._daily_tasks])
    add('plans',[{k:{'plans':m.plans,'recovery_targets':m.recovery_targets,'curtailments':m.curtailments} for k,m in r.production.items()},r.generation_plans])
    add('published_information',[r.day_ahead_results,r.public_spot,r.physical.events])
    add('npc',[{k:s.export() for k,s in getattr(r,'npc_states',{}).items()},r.npc_arrival_queue.export(),r.npc_arrival_cursor,r.npc_arrival_budgets,r.last_ai_point,r.ai_rounds_today])
    add('bills',([actor,bill] for actor in sorted(r.settlements) for bill in r.settlements[actor]))
    add('display_bills',([actor,row] for actor in sorted(r.settlements) for row in r.display_settlements(actor)))
    add('adjustments',([actor,row] for actor in sorted(r.settlement_adjustments) for row in r.settlement_adjustments[actor]))
    add('monthly',r.monthly_adjustment_ledger);add('finality',[r.finalized_months,r.financial_finalized,r.clock_cursor()])
    add('positions',([actor,(START+timedelta(days=d)).isoformat(),h,r._position(actor,START+timedelta(days=d),h)] for actor in sorted(r.participants) for d in range(33) for h in range(24)))
    originals,number=evidence(directory/'decisions.sqlite3');parts['original_audit']=originals
    return {'components':parts,'digest':digest([parts]),'audit_records':number,'points':r.physical.step,'orders':len(r.market.orders),'trades':len(r.market.trades),'cursor':r.clock_cursor()}


def compare(actual,expected,label):
    different=[k for k in expected['components'] if actual['components'].get(k)!=expected['components'][k]]
    assert not different,f'{label}: business components differ: {different}'
    assert actual==expected,f'{label}: complete state/counts/cursor differs'


def check_intervals(r,start,counts):
    for row in r.physical.rows[start:]:
        assert abs(sum(row['meters_mwh'].values()))<1e-7,'physical energy balance'
        assert 'vpp_001' not in row['meters_mwh'],'VPP double counting'
        for owner,s in row['storage'].items():
            b=r.physical.batteries[owner]
            assert -1e-8<=s['after_mwh']<=b['capacity_mwh']+1e-8
            assert s['charge_mwh']<=b['power_mw']*.25+1e-8 and s['discharge_mwh']<=b['power_mw']*.25+1e-8
            assert s['charge_mwh']*s['discharge_mwh']==0
            assert abs(s['before_mwh']+s['charge_mwh']*s['efficiency']-s['discharge_mwh']/s['efficiency']-s['after_mwh'])<1e-7
            counts['charged_intervals']+=int(s['charge_mwh']>0);counts['discharged_intervals']+=int(s['discharge_mwh']>0)
        for k,v in row['produced_units'].items():assert v>=0
        for key,(low,high) in row['generation_bounds'].items():
            assert low-1e-7<=row['asset_generation_mw'][key]<=high+1e-7
        for water in row['water'].values():
            assert water['after_m3']>=-1e-7
            assert abs(water['before_m3']+water['inflow_m3']-water['spill_m3']-water['release_m3']-water['after_m3'])<1e-6
    for row in r.interval_ledger[start:]:
        assert abs(row['cash_balance_yuan'])<1e-6 and abs(row['sum_contract_mwh'])<1e-7 and abs(row['sum_contract_cash_yuan'])<1e-5
    for s in r.physical.production_state.values():
        assert s['remaining_units']>=-1e-7 and abs(s['task_units']-s['produced_units']-s['remaining_units'])<1e-6
    assert all(0<=n<=r.rules.max_monthly_actions for n in r.market._actions.values())


def run_variant(out,resume,expected=None):
    out.mkdir(parents=True,exist_ok=False);data=out/'data';checkpoints={};prefixes={};daily=[];counts=Counter();began=time.perf_counter()
    with audit_fixture() as ids,policy_boundary() as guards:
        r=make_room();r.start();check_intervals(r,0,counts)
        while True:
            label=r.trading_day.isoformat() if not r.finished else 'finished'
            server.save_room(RID,r,directory=data)
            if label in CHECKPOINTS or r.finished:
                snap=snapshot(r,data);checkpoints[label]=snap
                if label!='finished':
                    bounds={'points':r.physical.step,'bills':{a:len(v) for a,v in r.settlements.items()},'audits':snap['audit_records'],'monthly':len(r.monthly_adjustment_ledger)}
                    prefixes[label]={'bounds':bounds,'digest':original_prefix(r,data,**bounds)}
                if expected:compare(snap,expected['checkpoints'][label],f'{out.name}/{label}/live')
                if resume and label in CHECKPOINTS:
                    previous=ids[0];before=hashlib.sha256((data/(RID+'.json')).read_bytes()).hexdigest();rest=time.perf_counter()
                    r=server.load_room(RID,directory=data,management=Management(out/'management.json'))
                    assert ids[0]==previous,'replay manufactured new original audit records'
                    assert hashlib.sha256((data/(RID+'.json')).read_bytes()).hexdigest()==before,'restore rewrote archive'
                    compare(snapshot(r,data),snap,f'{out.name}/{label}/restore')
                    daily.append({'restored_at':label,'seconds':time.perf_counter()-rest})
            if r.finished:break
            # Exogenous, journaled operating instruction, not scripted NPC trades.
            power=.75 if (r.trading_day-START).days%2==0 else -.75
            r.set_battery_plan('vpp_001',power)
            start=r.physical.step;r.advance_day();check_intervals(r,start,counts)
            daily.append({'day':r.trading_day.isoformat(),'points':r.physical.step,'orders':len(r.market.orders),'trades':len(r.market.trades),'seconds':time.perf_counter()-began})
            (out/'progress.json').write_text(json.dumps(daily,indent=2));print(out.name,r.trading_day,r.physical.step,len(r.market.orders),len(r.market.trades),round(time.perf_counter()-began,2),flush=True)
        assert r.physical.step==33*96 and set(r.finalized_months)=={'2026-10','2026-11'}
        assert r.npc_enabled and r.uses_enterprise_arrivals and r.physical_options['npc_production_plans']
        assert len(r.market.orders)>0 and len(r.market.trades)>0,'NPCs must generate actual orders and trades'
        assert counts['charged_intervals'] and counts['discharged_intervals']
        assessments=[x for s in r.npc_states.values() for x in s.production_assessments.values()]
        assert any(x.get('applied') for x in assessments),'NPC factory planning never ran'
        assert {key[2] for key in r.market._actions}=={10,11},'NPC actions did not cross both months'
        changes=[row for rows in r.settlement_adjustments.values() for row in rows]
        assert {x['calendar_month'] for x in changes if abs(x['adjustment_yuan'])>.001}=={'2026-10','2026-11'},'both months need actual nonzero adjustments'
        for row in changes:
            assert abs(row['original_total_yuan']+row['adjustment_yuan']-row['final_total_yuan'])<1e-6
        for label,old in prefixes.items():assert original_prefix(r,data,**old['bounds'])==old['digest'],f'original history rewritten after {label}'
        assert guards['prepare_factory_plan'] and guards['assess_delivery_plan']
        for line in r.monthly_adjustment_ledger:assert abs(line['account_adjustment_yuan']+line['clearing_pool_adjustment_yuan'])<1e-6
        report={'checkpoints':checkpoints,'immutable_prefixes':prefixes,'policy_information_guards':dict(guards),'nonzero_adjustments':sum(abs(x['adjustment_yuan'])>.001 for x in changes),'daily':daily,'storage_checks':dict(counts),'production_assessments':len(assessments),'production_plan_modes':dict(Counter(v for m in r.production.values() for v in m.plans.values())),'seconds':time.perf_counter()-began,'subjects':len(r.roster),'days':33,'seed':73,'npc_states':list(r.npc_states),'max_monthly_actions':max(r.market._actions.values()),'finalized_months':list(r.finalized_months),'scope':__doc__}
        with (out/'original-decisions.jsonl').open('w',encoding='utf-8') as f:
            for row in DecisionStore(data/'decisions.sqlite3').iter_decisions(RID):f.write(json.dumps(row,ensure_ascii=False,allow_nan=False)+'\n')
    (out/'report.json').write_text(json.dumps(report,indent=2),encoding='utf-8');return report


def independent(source,out,expected):
    out.mkdir(parents=True,exist_ok=False);data=out/'data';shutil.copytree(source,data);began=time.perf_counter()
    archive=data/(RID+'.json');before=hashlib.sha256(archive.read_bytes()).hexdigest()
    with policy_boundary() as guards:r=server.load_room(RID,directory=data,management=Management(out/'management.json'))
    assert hashlib.sha256(archive.read_bytes()).hexdigest()==before,'independent replay rewrote original archive'
    compare(snapshot(r,data),expected['checkpoints']['finished'],'independent fresh process final replay')
    report={'seconds':time.perf_counter()-began,'exact_full_state':True,'audit':evidence(data/'decisions.sqlite3'),'checkpoint_cache_enabled':r.physical_options.get('finished_checkpoint',False)}
    assert not report['checkpoint_cache_enabled'];(out/'report.json').write_text(json.dumps(report,indent=2));print(json.dumps(report),flush=True)


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',type=Path,required=True);p.add_argument('--replay-source',type=Path);p.add_argument('--expected',type=Path);a=p.parse_args();out=a.output.resolve()
    if a.replay_source:independent(a.replay_source.resolve(),out,json.loads(a.expected.read_text()));return
    out.mkdir(parents=True,exist_ok=False);began=time.perf_counter()
    base=run_variant(out/'uninterrupted',False)
    resumed=run_variant(out/'resumed',True,base)
    subprocess.run([sys.executable,__file__,'--output',str(out/'independent'),'--replay-source',str(out/'uninterrupted/data'),'--expected',str(out/'uninterrupted/report.json')],check=True)
    final={'commit':subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip(),'subjects':7,'days':33,'physical_points':3168,'boundaries_restored':sorted(CHECKPOINTS),'uninterrupted':base['checkpoints']['finished'],'resumed':resumed['checkpoints']['finished'],'independent':json.loads((out/'independent/report.json').read_text()),'seconds':time.perf_counter()-began,'scope':__doc__}
    (out/'comparison.json').write_text(json.dumps(final,indent=2));print(json.dumps(final),flush=True)


if __name__=='__main__':main()
