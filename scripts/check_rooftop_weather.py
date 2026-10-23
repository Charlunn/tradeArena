"""Controlled synthetic rooftop→hedge→fill→delivery→settlement evidence.

Each source constructs its own compatible archive; this is not a price forecast,
market calibration, office-LAN measurement or cross-version financial equality
test. The standing offer is explicit test liquidity at the configured floor.
"""
import argparse
from copy import deepcopy
from dataclasses import asdict
import json
from math import fsum
from pathlib import Path
import subprocess
import sys


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source-root',type=Path,default=Path(__file__).resolve().parents[1])
    parser.add_argument('--output-dir',type=Path,required=True)
    args=parser.parse_args();source=args.source_root.resolve()
    output=args.output_dir.resolve();output.mkdir(parents=True,exist_ok=False)
    sys.path.insert(0,str(source))
    from arena import server as api
    from arena.management import Management
    from arena.engine_version import ENGINE_FINGERPRINT
    from arena.npc_controller import _declaration
    from arena.npc_schedule import profile_for_room
    from arena.public_forecast import delivery_forecast
    from tests.test_shared_physical import tiny_room
    from scripts.benchmark_room_restore import record_digest
    assert Path(api.__file__).resolve()==source/'arena/server.py'
    cases=[];actor='load_cement_002'
    for resource in (.2,1.3):
        directory=output/str(resource);directory.mkdir()
        room=tiny_room(horizon_days=1,scenario_controls={'solar_resource':resource})
        room.start();day=room.earliest_delivery;hour=13
        opening=room.contract_book.terms(actor,day,hour)
        forecast=room._forecast(actor,day,hour)
        weather=delivery_forecast(room,day)
        origin=(day-room.start_day).days*96+hour*4
        selected=[p for p in weather['points'] if origin<=p['step']<origin+4]
        assessment={}
        proposal=_declaration(room,actor,day,hour,profile_for_room(room,actor),100,assessment=assessment)
        assert proposal is not None and proposal['side']=='buy'
        history=deepcopy(room.physical.rows)
        room.submit('gen_hydro_001','sell',day,hour,room.rules.fusion_price_min,proposal['quantity_mwh'])
        room.submit(actor,proposal['side'],day,hour,proposal['price'],proposal['quantity_mwh'])
        assert len(room.market.trades)==1 and room.physical.rows==history
        position=room._position(actor,day,hour)
        while not room.finished:room.advance_day()
        assert room.contract_book.terms(actor,day,hour)==opening
        assert room.physical.step==288
        assert all(abs(sum(row['meters_mwh'].values()))<1e-6 for row in room.physical.rows)
        assert all(abs(row['account_cash_yuan']+row['clearing_pool_cash_yuan'])<1e-6
                   and abs(row['sum_contract_mwh'])<1e-6 for row in room.interval_ledger)
        digest=record_digest(room)
        api.save_room('rooftop00001',room,directory=directory)
        restored=api.load_room('rooftop00001',directory=directory,management=Management(directory/'management.json'))
        assert record_digest(restored)==digest
        rows=list(room.physical.day_rows(day))
        actual_pv=(sum(room.physical.realized_factory_onsite(r,actor)['pv_mwh'] for r in rows)
                   if hasattr(room.physical,'realized_factory_onsite') else None)
        bill=room.settlements[actor][-1]
        meter=sum(r['meters_mwh'][actor] for r in rows)
        accounts=[room._interval_account(actor,r) for r in rows]
        costs={key:fsum(r[key] for r in accounts) for key in
               ('contract_cash_yuan','spot_cash_yuan','recovery_charge_yuan')}
        assert abs(bill.actual_load_mwh-meter)<.001
        assert abs(fsum(costs.values())-bill.total_yuan)<.01
        cases.append({'solar_resource':resource,'seed':73,'actor':actor,'delivery_day':str(day),'hour':hour,
            'issued_step':weather['issued_step'],'weather_kind':weather['kind'],'issued_weather_points':selected,
            'own_gross_schedule_mwh':sum(map(sum,room.production[actor].hourly_parts(day))),
            'own_initial_contract_mwh':opening[0],'own_initial_contract_yuan':opening[1],
            'net_forecast_mwh':forecast,'uncovered_before_mwh':forecast-opening[0],
            'proposal':proposal,'choice':asdict(assessment['choice']),
            'standing_offer_price_yuan_per_kwh':room.rules.fusion_price_min,
            'post_fill_position_mwh':position,'post_fill_residual_mwh':forecast-position,
            'delivery_grid_meter_mwh':meter,'delivery_used_pv_mwh':actual_pv,
            'delivery_user_price_range_yuan_per_mwh':[min(r['user_price_yuan_per_mwh'] for r in rows),max(r['user_price_yuan_per_mwh'] for r in rows)],
            'daily_cost_components_yuan':costs,
            'daily_bill_yuan':bill.total_yuan,'steps':room.physical.step,'full_digest':digest,
            'exact_replay':True,'energy_and_cash_balance':True,'contract_did_not_mutate_physics':True})
    report={'source_commit':subprocess.check_output(['git','rev-parse','HEAD'],cwd=source,text=True).strip(),
        'uncommitted_engine_changes':subprocess.run(['git','diff','--quiet','HEAD','--','arena','worldpilot/world.py'],cwd=source).returncode!=0,
        'engine_fingerprint':ENGINE_FINGERPRINT,'cases':cases,
        'units':{'dispatch':'MW','energy':'MWh','period_hours':.25,'quote':'yuan/kWh','bill':'yuan'},
        'scope':__doc__,'forecast_and_contract_horizon':'three-day miniature roster; no real data'}
    (output/'report.json').write_text(json.dumps(report,indent=2,default=str),encoding='utf-8')
    print(json.dumps({'source_commit':report['source_commit'],'cases':[{k:c[k] for k in
        ('solar_resource','net_forecast_mwh','proposal','delivery_grid_meter_mwh','delivery_used_pv_mwh','daily_bill_yuan','exact_replay')} for c in cases]},default=str),flush=True)


if __name__=='__main__':main()
