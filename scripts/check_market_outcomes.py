"""Capture realized order outcomes and provisional actor bills for paired experiments.

Synthetic full-roster diagnostics only. No default market/physical policy change.
VPP point cash is signed account cash, not profit. Never double-count clients.
"""
from collections import Counter, defaultdict
from dataclasses import asdict
from hashlib import sha256
from math import fsum
from pathlib import Path
import argparse
import json
import sys
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from scripts import check_hour_rotation as hour

BILL_FIELDS=('spot_energy_yuan','contract_adjustment_yuan','recovery_charge_yuan',
    'total_yuan','spot_only_yuan','actual_load_mwh','net_contract_mwh',
    'under_contract_exposure_mwh','over_contract_exposure_mwh','pending_reference_points')
POINT_FIELDS=('step','day','point','meter_mwh','contract_mwh','base_contract_mwh','fusion_contract_mwh',
    'contract_cash_yuan','spot_cash_yuan','physical_cash_yuan','contract_effect_yuan',
    'recovery_charge_yuan','cash_yuan','price_yuan_per_mwh','contract_price_yuan_per_kwh',
    'contract_price_source','settlement_status','recovery_pending','as_of_trade_count')


def validate_bill(bill):
    """Daily components are independently rounded to cents, so allow 2 cents."""
    residual=bill.total_yuan-fsum((bill.spot_energy_yuan,bill.contract_adjustment_yuan,bill.recovery_charge_yuan))
    if abs(residual)>.020001:
        raise AssertionError(('daily cash decomposition',bill.agent_id,bill.delivery_day,residual))
    return residual


def vpp_point_rows(actor,bill):
    rows=[]
    for p in bill.point_rows:
        expected=fsum((p['physical_cash_yuan'],p['contract_effect_yuan'],p['recovery_charge_yuan']))
        if abs(expected-p['cash_yuan'])>1e-6:
            raise AssertionError(('VPP physical/hedge/recovery cash',actor,p['day'],p['point']))
        expected=fsum((p['spot_cash_yuan'],p['contract_cash_yuan'],p['recovery_charge_yuan']))
        if abs(expected-p['cash_yuan'])>1e-6:
            raise AssertionError(('VPP deviation/contract/recovery cash',actor,p['day'],p['point']))
        rows.append({'actor':actor,**{k:p[k] for k in POINT_FIELDS}})
    if abs(fsum(p['cash_yuan'] for p in rows)-bill.total_yuan)>.005001:
        raise AssertionError('VPP raw points do not reconcile to rounded daily bill')
    return rows


def financial_outcomes(room):
    bills=[]; points=[]; seen=set(); status=Counter(); kinds=defaultdict(list)
    max_residual=0.
    for actor,sequence in room.settlements.items():
        p=room.participants.get(actor)
        if p is None or not p.claimable: continue
        for index,bill in enumerate(sequence.iter_summaries()):
            key=(actor,bill.delivery_day.isoformat())
            if key in seen: raise AssertionError('duplicate actor/day bill')
            seen.add(key); max_residual=max(max_residual,abs(validate_bill(bill)))
            item={'actor':actor,'kind':p.kind,'archetype':p.archetype,'size':p.size,
                'delivery_day':bill.delivery_day.isoformat(),'settlement_status':bill.settlement_status,
                **{k:getattr(bill,k) for k in BILL_FIELDS}}
            bills.append(item); kinds[p.kind].append(item); status[bill.settlement_status]+=1
            if p.kind=='vpp': points.extend(vpp_point_rows(actor,sequence[index]))
    by_kind={kind:{k:fsum(row[k] for row in rows) for k in BILL_FIELDS} for kind,rows in kinds.items()}
    return {'summary':{'actor_daily_bill_count':len(bills),'by_kind':by_kind,
        'status_counts':dict(status),'pending_reference_points':sum(row['pending_reference_points'] for row in bills),
        'calendar_month_finalized':room.financial_finalized,
        'max_daily_cash_rounding_residual_yuan':max_residual,'vpp_point_count':len(points),
        'cash_identity':'daily total = deviation spot cash + signed contract cash + recovery, within independent cent rounding; VPP raw total = physical cash + contract effect + recovery',
        'scope':'Original actor-day account bills, not profit or final month-close bills. Claimable actors only; VPP client bills are not added again.'},
        'actor_daily_bills':bills,'vpp_cash_points':points}


def check_attendance(result):
    legal=[r for r in result['daily'] if r['eligible_trading_day']]
    if not legal: raise AssertionError('no eligible trading days')
    counts=Counter(r['trading_day'] for r in result['original_quote_decisions'])
    actors=defaultdict(set)
    for r in result['original_quote_decisions']: actors[r['trading_day']].add(r['seat_id'])
    if set(counts)!={r['day'] for r in legal}: raise AssertionError('assessment days differ')
    for row in legal:
        if counts[row['day']]!=2496 or len(actors[row['day']])!=104:
            raise AssertionError(('incomplete full-roster attendance',row['day']))
    return {'eligible_days':len(legal),'observed_per_day':104,'assessments_per_day':2496,
            'total_assessments':sum(counts.values()),'passed':True}


def run_case(mode,seed=73,scenario='normal',days=7,resume=True,replay=True):
    from scripts.summarize_order_outcomes import summarize
    extras={}; original=hour.full.joint.daily_summary
    def capture(room,decisions):
        extras.update(financial_outcomes=financial_outcomes(room),
            final_orders=hour.full.joint.fixture.plain(list(room.market.orders.values())),
            final_trades=hour.full.joint.fixture.plain(room.market.trades),
            price_bounds=(room.rules.fusion_price_min,room.rules.fusion_price_max))
        return original(room,decisions)
    with patch.object(hour.full.joint,'daily_summary',capture):
        result=hour.run_case(mode,seed,scenario,days,resume,replay)
    result.update(extras)
    result['attendance_completeness']=check_attendance(result)
    result['order_outcomes']=summarize(result['original_quote_decisions'],result['final_orders'],result['final_trades'],
                                        price_bounds=tuple(result['price_bounds']))
    for kind,values in result['financial_outcomes']['summary']['by_kind'].items():
        for key,value in result['settled_metrics']['by_kind'][kind].items():
            if abs(values[key]-value)>1e-5: raise AssertionError(('old/new financial summary mismatch',kind,key))
    result['summary'].update(financial_outcomes=result['financial_outcomes']['summary'],
        order_outcomes=result['order_outcomes']['summary'],attendance_completeness=result['attendance_completeness'])
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--mode',choices=('fixed','rotating'),required=True)
    parser.add_argument('--seed',type=int,default=73)
    parser.add_argument('--scenario',choices=('normal','cloudy','outage'),default='normal')
    parser.add_argument('--days',type=int,default=7)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args(); summary=args.output.with_name(args.output.stem+'-summary.json')
    if args.output.exists() or summary.exists(): raise FileExistsError('use fresh evidence paths')
    paths=('scripts/check_market_outcomes.py','scripts/summarize_order_outcomes.py',
        'scripts/check_hour_rotation.py','scripts/check_full_market.py','scripts/check_joint_market.py','scripts/check_multiday_market.py')
    hashes={p:sha256((ROOT/p).read_bytes()).hexdigest() for p in paths}
    source=hour.full.joint.fixture.source_manifest(ROOT)
    result=run_case(args.mode,args.seed,args.scenario,args.days)
    assert source==hour.full.joint.fixture.source_manifest(ROOT)
    assert hashes=={p:sha256((ROOT/p).read_bytes()).hexdigest() for p in paths}
    result.update(source=source,diagnostic_sha256=hashes)
    args.output.parent.mkdir(parents=True,exist_ok=True)
    hour.full.joint.fixture.write(args.output,result); hour.full.joint.fixture.write(summary,result['summary'])
    print(json.dumps({k:result['summary'][k] for k in ('seed','scenario','total_trades','total_traded_mwh','checks','financial_outcomes')}),flush=True)


if __name__=='__main__': main()
