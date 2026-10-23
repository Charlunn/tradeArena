"""Matched seed73 own-information experiment; quarter =15 minutes, energy MWh.

Each source creates its own compatible archive. Standing test liquidity does not
model endogenous price discovery. Comparing bills across intentional policies is
not a cross-version exact-replay assertion; each source must replay itself.
"""
import argparse
from dataclasses import asdict,replace
import json
from math import fsum
from pathlib import Path
import subprocess
import sys


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source-root',type=Path,default=Path(__file__).resolve().parents[1])
    parser.add_argument('--output-dir',type=Path,required=True)
    args=parser.parse_args();source=args.source_root.resolve();output=args.output_dir.resolve()
    output.mkdir(parents=True,exist_ok=False);sys.path.insert(0,str(source))
    from arena.server import save_room,load_room
    from arena.management import Management
    from arena.engine_version import ENGINE_FINGERPRINT
    from arena.npc_controller import _declaration
    from arena.npc_schedule import profile_for_room
    from arena.npc_utility import choose_hedge,score_hedge
    from tests.test_shared_physical import tiny_room
    from scripts.benchmark_room_restore import record_digest
    cases=[];actor='gen_solar_001'
    for hour in (7,18):
        path=output/str(hour);path.mkdir()
        room=tiny_room(horizon_days=1);room.start();day=room.earliest_delivery
        opening=room.contract_book.terms(actor,day,hour);assessment={}
        forecast=room.planned_meter_hourly(actor,day,hour)
        available=tuple(-room.physical.assets[actor]['capacity_mw']*p/4 for p in room.physical._forecast_solar_factors(day,hour))
        proposal=_declaration(room,actor,day,hour,profile_for_room(room,actor),100,assessment=assessment)
        assert proposal is not None and proposal['side']=='sell'
        observation=assessment['observation']
        flat=replace(observation,scenarios=tuple(replace(s,meters_mwh=(fsum(s.meters_mwh)/4,)*4) for s in observation.scenarios))
        flat_choice=choose_hedge(flat,room.spot_rules,actions_remaining=100)
        old_quantity_on_current=score_hedge(observation,flat_choice.quantity_mwh,room.spot_rules)
        assert assessment['choice'].objective_yuan<=old_quantity_on_current.objective_yuan+1e-8
        before=len(room.physical.rows)
        room.submit('load_cement_002','buy',day,hour,room.rules.fusion_price_max,proposal['quantity_mwh'])
        room.submit(actor,'sell',day,hour,proposal['price'],proposal['quantity_mwh'])
        assert len(room.market.trades)==1 and len(room.physical.rows)==before
        while not room.finished:room.advance_day()
        assert room.physical.step==288 and room.contract_book.terms(actor,day,hour)==opening
        assert all(abs(sum(row['meters_mwh'].values()))<1e-6 for row in room.physical.rows)
        assert all(abs(row['account_cash_yuan']+row['clearing_pool_cash_yuan'])<1e-6 and abs(row['sum_contract_mwh'])<1e-6 for row in room.interval_ledger)
        digest=record_digest(room);save_room('quarter00001',room,directory=path)
        restored=load_room('quarter00001',directory=path,management=Management(path/'management.json'))
        assert record_digest(restored)==digest
        rows=list(room.physical.day_rows(day));accounts=[room._interval_account(actor,r) for r in rows]
        costs={k:fsum(a[k] for a in accounts) for k in ('contract_cash_yuan','spot_cash_yuan','recovery_charge_yuan')}
        cases.append({'seed':73,'actor':actor,'day':str(day),'hour':hour,'issued_step':40,
            'hour_plan_mwh':forecast,'known_own_availability_mwh':available,'opening_contract':opening,
            'observation':asdict(assessment['observation']),'choice':asdict(assessment['choice']),
            'flat_choice':asdict(flat_choice),'flat_quantity_scored_on_current_observation':asdict(old_quantity_on_current),
            'proposal':proposal,'standing_bid':room.rules.fusion_price_max,
            'actual_meter_mwh':[r['meters_mwh'][actor] for r in rows],
            'actual_day_cost_components_yuan':costs,'actual_day_bill_yuan':room.settlements[actor][-1].total_yuan,
            'full_digest':digest,'steps':288,'exact_replay':True,'energy_cash_contract_balance':True})
    report={'source_commit':subprocess.check_output(['git','rev-parse','HEAD'],cwd=source,text=True).strip(),
            'engine_fingerprint':ENGINE_FINGERPRINT,'uncommitted_engine_changes':subprocess.run(['git','diff','--quiet','HEAD','--','arena'],cwd=source).returncode!=0,'cases':cases,'scope':__doc__}
    (output/'report.json').write_text(json.dumps(report,indent=2,default=str),encoding='utf-8')
    print(json.dumps({'source':report['source_commit'],'cases':[{k:c[k] for k in ('hour','hour_plan_mwh','proposal','actual_day_bill_yuan','exact_replay')} for c in cases]},default=str))


if __name__=='__main__':main()
