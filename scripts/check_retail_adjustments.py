"""Real enterprise retail NPCs: original costs, corrections and known energy margins.

Two independent contract-mode rooms. Synthetic energy-only contracts; not tax,
net profit,1350-subject monthly load, real money or office-LAN acceptance.
"""
import argparse,hashlib,json,shutil,subprocess,sys,time
from pathlib import Path
from datetime import date
from decimal import Decimal
from math import fsum
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from arena import server
from arena.management import Management
from arena.decision_data import DecisionStore
from scripts.retail_adjustment_fixture import RETAILER,CLIENTS,retail_room,accounts,oracle
from arena.retail_contracts import statement,money
from scripts.check_long_enterprise import audit_fixture,policy_boundary,snapshot,compare,original_prefix,digest
CHECKPOINTS={'2026-10-31','2026-11-01','2026-11-15'};RID='retailadj001'


def verify_projection(room):
    rows=accounts(room);result=statement(room,RETAILER,rows);expected=oracle(room,rows);D=lambda x:Decimal(str(x))
    # This checks repeatable iterators as well as the normal materialized API.
    assert statement(room,RETAILER,iter(rows))==result
    billed={b.delivery_day.isoformat() for b in room.settlements[RETAILER].iter_summaries()}
    daily_original=sum((D(b.total_yuan) for b in room.settlements[RETAILER].iter_summaries()),Decimal(0))
    correction=sum((D(a['adjustment_yuan']) for a in room.settlement_adjustments.get(RETAILER,[])),Decimal(0))
    unbilled=sum((money(fsum(b['original_cash_yuan'] for b in rows if b['day'] not in billed and b['day'][:7]==month)) for month in sorted({b['day'][:7] for b in rows})),Decimal(0))
    original_wholesale=daily_original+unbilled
    assert D(result['wholesale_energy_cost_yuan'])==original_wholesale+correction,'daily original+monthly correction+unbilled bridge'
    clients=[];base_revenue=Decimal(0);allocated=Decimal(0);revenue=Decimal(0)
    for client in result['clients']:
        key=client['id'];fee=expected['meters'][key]*result['contract']['rate_yuan_per_mwh'];old=fee;now=fee
        if result['contract']['mode']=='cost_plus':old+=expected['original'][key];now+=expected['cost'][key]
        old_revenue=money(old);current_revenue=money(now)
        assert D(client['retail_bill_yuan'])==current_revenue
        assert D(client['allocated_wholesale_yuan'])==money(expected['cost'][key])
        assert abs(expected['original'][key]+expected['adjustment'][key]-expected['cost'][key])<1e-7
        assert abs(client['meter_mwh']-expected['meters'][key])<1e-8
        assert not room.settlements[key],'represented customer is not a separate wholesale account'
        delta=current_revenue-old_revenue
        if result['contract']['mode']=='fixed_price':assert delta==0
        clients.append({'id':key,'meter_mwh':client['meter_mwh'],'original_procurement_basis_yuan':float(money(expected['original'][key])),'raw_allocated_correction_yuan':expected['adjustment'][key],'current_allocated_procurement_yuan':client['allocated_wholesale_yuan'],'original_cost_basis_retail_projection_yuan':float(old_revenue),'retail_correction_effect_yuan':float(delta),'current_retail_projection_yuan':float(current_revenue)})
        base_revenue+=old_revenue;revenue+=current_revenue;allocated+=D(client['allocated_wholesale_yuan'])
    unallocated=D(result['unallocated_cost_and_rounding_yuan']);margin=D(result['energy_margin_yuan']);wholesale=D(result['wholesale_energy_cost_yuan'])
    assert revenue==D(result['retail_revenue_yuan']) and revenue-wholesale==margin
    assert allocated+unallocated==wholesale
    assert margin-(base_revenue-original_wholesale)==(revenue-base_revenue)-correction
    assert result['recovery_pending_points']==sum(bool(b['recovery_pending']) for b in rows)
    assert money(fsum(b['cash_yuan'] for b in rows))+D(result['statement_rounding_bridge_yuan'])==wholesale
    fee_total=money(result['actual_meter_mwh']*result['contract']['rate_yuan_per_mwh'])
    rounding=revenue-allocated-fee_total if result['contract']['mode']=='cost_plus' else Decimal(0)
    if result['contract']['mode']=='cost_plus':assert margin==fee_total+rounding-unallocated
    return {'current':result,'clients':clients,'bridge':{'original_daily_wholesale_yuan':float(daily_original),'unbilled_original_known_yuan':float(unbilled),'monthly_wholesale_correction_yuan':float(correction),'original_wholesale_basis_yuan':float(original_wholesale),'original_retail_cost_basis_yuan':float(base_revenue),'retail_correction_effect_yuan':float(revenue-base_revenue),'known_energy_margin_correction_effect_yuan':float(margin-(base_revenue-original_wholesale)),'service_fee_basis_yuan':float(fee_total) if result['contract']['mode']=='cost_plus' else None,'retail_revenue_rounding_bridge_yuan':float(rounding) if result['contract']['mode']=='cost_plus' else None},'financial_months':room.financial_months(RETAILER,rows),'basis':'Current realized-meter projection evaluated on original wholesale costs versus those costs plus append-only corrections; not two issued customer invoices.'}


def run(mode,out,restore,expected=None):
    out.mkdir(parents=True,exist_ok=False);data=out/'data';begin=time.perf_counter();checkpoints={};prefixes={};daily=[]
    with audit_fixture(),policy_boundary() as guards:
        room=retail_room(mode=mode,npc=True,start=date(2026,10,29),end=date(2026,11,30));room.room_id=RID;room.record_decisions=True;room.start()
        while True:
            label='finished' if room.finished else room.trading_day.isoformat();server.save_room(RID,room,directory=data)
            if label in CHECKPOINTS or room.finished:
                current={'business':snapshot(room,data),'retail':verify_projection(room)};checkpoints[label]=current
                if expected:assert current==expected['checkpoints'][label],f'{mode}/{label} live/resumed differs'
                if label!='finished':
                    bounds={'points':room.physical.step,'bills':{k:len(v) for k,v in room.settlements.items()},'audits':current['business']['audit_records'],'monthly':len(room.monthly_adjustment_ledger)}
                    prefixes[label]={'bounds':bounds,'signature':original_prefix(room,data,**bounds)}
                    assert not bounds['audits'] or prefixes[label]['signature']['audit']!=digest([]),'audit prefix must include this room originals'
                if restore and label in CHECKPOINTS:
                    before=(data/(RID+'.json')).read_bytes();started=time.perf_counter();room=server.load_room(RID,directory=data,management=Management(out/'management.json'))
                    assert (data/(RID+'.json')).read_bytes()==before
                    assert {'business':snapshot(room,data),'retail':verify_projection(room)}==current
                    daily.append({'restored_at':label,'seconds':time.perf_counter()-started})
            if room.finished:break
            previous=room.physical.step;room.advance_day()
            for row in room.interval_ledger[previous:]:assert abs(row['cash_balance_yuan'])<1e-6 and abs(row['sum_contract_mwh'])<1e-7
            for row in room.physical.rows[previous:]:assert abs(fsum(row['meters_mwh'].values()))<1e-7 and RETAILER not in row['meters_mwh']
            daily.append({'day':room.trading_day.isoformat(),'points':room.physical.step,'orders':len(room.market.orders),'trades':len(room.market.trades),'seconds':time.perf_counter()-begin});(out/'progress.json').write_text(json.dumps(daily,indent=2));print(mode,out.name,room.trading_day,room.physical.step,round(time.perf_counter()-begin,2),flush=True)
        assert room.physical.step==3168 and set(room.finalized_months)=={'2026-10','2026-11'}
        adjustments=room.settlement_adjustments[RETAILER]
        assert {a['calendar_month'] for a in adjustments if abs(a['adjustment_yuan'])>.001}=={'2026-10','2026-11'},'retailer must have real nonzero corrections in both months'
        assert any(o.agent_id==RETAILER for o in room.market.orders.values()) and room.market.trades
        for prefix in prefixes.values():assert original_prefix(room,data,**prefix['bounds'])==prefix['signature']
        before=snapshot(room,data);retail_before=verify_projection(room);room._finalize_month();room._finalize_month()
        compare(snapshot(room,data),before,'duplicate finalization');assert verify_projection(room)==retail_before
        assert len({a['id'] for a in adjustments})==len(adjustments)
        with (out/'original-decisions.jsonl').open('w',encoding='utf-8') as f:
            for row in DecisionStore(data/'decisions.sqlite3').iter_decisions(RID):f.write(json.dumps(row,ensure_ascii=False)+'\n')
        report={'mode':mode,'checkpoints':checkpoints,'prefixes':prefixes,'daily':daily,'policy_guards':dict(guards),'nonzero_retail_daily_corrections':sum(abs(a['adjustment_yuan'])>.001 for a in adjustments),'commands':len(room.commands),'seconds':time.perf_counter()-begin}
    (out/'report.json').write_text(json.dumps(report,indent=2));return report


def replay(src,expected,out):
    out.mkdir(parents=True,exist_ok=False);shutil.copytree(src,out/'data');before=(out/'data'/f'{RID}.json').read_bytes();start=time.perf_counter()
    with policy_boundary():room=server.load_room(RID,directory=out/'data',management=Management(out/'management.json'))
    assert (out/'data'/f'{RID}.json').read_bytes()==before
    assert {'business':snapshot(room,out/'data'),'retail':verify_projection(room)}==expected['checkpoints']['finished']
    result={'exact':True,'seconds':time.perf_counter()-start,'finished_cache':room.physical_options.get('finished_checkpoint',False)};assert not result['finished_cache'];(out/'report.json').write_text(json.dumps(result,indent=2))


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',type=Path,required=True);p.add_argument('--replay-source',type=Path);p.add_argument('--expected',type=Path);a=p.parse_args();out=a.output.resolve()
    if a.replay_source:replay(a.replay_source.resolve(),json.loads(a.expected.read_text()),out);return
    out.mkdir(parents=True,exist_ok=False);begin=time.perf_counter();reports={}
    for mode in ('cost_plus','fixed_price'):
        baseline=run(mode,out/mode/'uninterrupted',False);resumed=run(mode,out/mode/'resumed',True,baseline)
        subprocess.run([sys.executable,__file__,'--output',str(out/mode/'independent'),'--replay-source',str(out/mode/'uninterrupted/data'),'--expected',str(out/mode/'uninterrupted/report.json')],check=True)
        reports[mode]={'final':baseline['checkpoints']['finished'],'nonzero_retail_daily_corrections':baseline['nonzero_retail_daily_corrections'],'live_seconds':baseline['seconds'],'resumed_seconds':resumed['seconds'],'independent':json.loads((out/mode/'independent/report.json').read_text())}
    result={'commit':subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip(),'subjects_each':7,'days_each':33,'points_each':3168,'modes':reports,'seconds':time.perf_counter()-begin,'scope':__doc__};(out/'comparison.json').write_text(json.dumps(result,indent=2));print(json.dumps({k:result[k] for k in ('commit','subjects_each','days_each','seconds')}),flush=True)


if __name__=='__main__':main()
