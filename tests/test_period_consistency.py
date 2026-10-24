"""A filled obligation and an unrelated far-window query must not spend stock twice."""
from copy import deepcopy
from dataclasses import asdict,replace
from datetime import timedelta
from math import fsum
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import json,os,subprocess,sys,unittest

from arena import server
from arena.room import TrainingRoom
from arena.roster import make_roster
from arena.management import Management
from arena.npc_controller import _declaration
from arena.npc_schedule import profile_for_room
from arena.public_forecast import delivery_forecast
from scripts.hydro_budget_acceptance import make_room as base_room,HYDRO,RETAILER,RID,START,capture,water_check
from scripts.check_retail_adjustments import verify_projection
from scripts.check_long_enterprise import check_intervals,plain,digest
from collections import Counter

VPP='vpp_001'


def room_for(mode):
    old=base_room(.1,mode);original={p.id:p for p in make_roster()}
    roster=[replace(p,retailer_id=VPP) if p.id=='load_food_processing_010' else
            replace(p,client_ids=('load_data_center_010',)) if p.id==RETAILER else p for p in old.roster]
    roster.append(replace(original[VPP],client_ids=('load_food_processing_010',)))
    r=TrainingRoom(old.rules,START,old.seed,old.host_digest,old.invite_digest,
        scenario_controls=old.scenario_controls,generation_snapshot=deepcopy(old.generation_snapshot),
        roster_saved=[asdict(p) for p in roster],roster_settings=old.roster_settings,
        training_end_day=old.training_end_day,physical_options={**old.physical_options,'npc_arrivals':True},clock_options={'mode':'manual'})
    r.room_id=RID;r.record_decisions=True
    return r


def observe(r,day,far):
    before=deepcopy((r.physical.generator_state,r.physical.batteries,list(r.physical.rows),r.contract_book.records))
    def read():
        return {a:{'points':r.planned_meter_points(a,day,h),'forecast':r.planned_meter_hourly(a,day,h),
            'position':r._position(a,day,h)} for a,h in ((HYDRO,0),(VPP,12))}
    with patch.object(r.physical,'_rng',side_effect=AssertionError('future actual draw')),patch.object(r.physical,'propose',side_effect=AssertionError('future dispatch')):
        first=read()
        horizon=delivery_forecast(r,far)
        for target,hour in ((far,23),(day,23),(far,0),(day,0)):
            r.planned_meter_points(HYDRO,target,hour)
            r.planned_meter_points(VPP,target,hour)
        second=read()
    assert first==second,'far/near read order changed stock-backed exposure'
    assert before==(r.physical.generator_state,r.physical.batteries,list(r.physical.rows),r.contract_book.records)
    return {'near':plain(first),'far_kind':horizon['kind'],'far_points':len(horizon['points']),
        'issued_step':horizon['issued_step'],'far_target':str(far)}


class PeriodConsistencyTests(unittest.TestCase):
    def test_filled_obligations_survive_far_window_switch_stock_and_replay_both_contracts(self):
        with TemporaryDirectory() as td:
            root=Path(os.environ.get('PERIOD_CONSISTENCY_OUTPUT',td));root.mkdir(parents=True,exist_ok=True)
            results=[]
            for mode in ('cost_plus','fixed_price'):
                out=root/mode;data=out/'data';out.mkdir(parents=True,exist_ok=True)
                r=room_for(mode);r.start();day=r.earliest_delivery;far=START+timedelta(days=32)
                r.set_battery_plan(VPP,-min(1.,r.physical.batteries[VPP]['power_mw']))
                initial_stored=r.physical.batteries[VPP]['stored_mwh'];initial=observe(r,day,far)
                self.assertEqual(initial['far_kind'],'beyond_forecast_horizon')
                stock=deepcopy((r.physical.generator_state,r.physical.batteries,list(r.physical.rows)))
                fills=[]
                for actor,hour,counterparty in ((HYDRO,0,RETAILER),(VPP,12,'gen_thermal_001')):
                    assessment={}
                    with patch.object(r.physical,'_rng',side_effect=AssertionError('future draw')),patch.object(r.physical,'propose',side_effect=AssertionError('future dispatch')):
                        proposal=_declaration(r,actor,day,hour,profile_for_room(r,actor),100,assessment=assessment)
                    self.assertIsNotNone(proposal)
                    if proposal['side']=='sell':
                        r.submit(actor,'sell',day,hour,proposal['price'],proposal['quantity_mwh'])
                        r.submit(counterparty,'buy',day,hour,proposal['price'],proposal['quantity_mwh'])
                    else:
                        r.submit(counterparty,'sell',day,hour,proposal['price'],proposal['quantity_mwh'])
                        r.submit(actor,'buy',day,hour,proposal['price'],proposal['quantity_mwh'])
                    fills.append(plain({'actor':actor,'proposal':proposal,'assessment':assessment}))
                self.assertEqual(len(r.market.trades),2)
                self.assertEqual(stock,(r.physical.generator_state,r.physical.batteries,list(r.physical.rows)))
                contracted=observe(r,day,far)
                for actor in (HYDRO,VPP):
                    self.assertEqual(initial['near'][actor]['points'],contracted['near'][actor]['points'])
                    self.assertNotEqual(initial['near'][actor]['position'],contracted['near'][actor]['position'])
                follow={}
                self.assertIsNone(_declaration(r,HYDRO,day,0,profile_for_room(r,HYDRO),100,assessment=follow))
                self.assertEqual(follow['reason'],'no_uncovered_exposure')
                r.advance_day();self.assertEqual(r.physical.step,136)
                window=observe(r,day,far)
                self.assertNotEqual(window['far_kind'],'beyond_forecast_horizon');self.assertEqual(window['far_points'],96)
                server.save_room(RID,r,directory=data);before=capture(r,data);archive=(data/(RID+'.json')).read_bytes()
                r=server.load_room(RID,directory=data,management=Management(data/'management.json'))
                self.assertEqual(before,capture(r,data));self.assertEqual(archive,(data/(RID+'.json')).read_bytes())
                self.assertEqual(window,observe(r,day,far))
                while not r.finished:r.advance_day()
                counts=Counter();check_intervals(r,0,counts);self.assertGreater(counts['discharged_intervals'],0)
                discharged=fsum(row['storage'][VPP]['discharge_mwh'] for row in r.physical.rows)
                eta=r.physical.batteries[VPP]['efficiency']
                self.assertLessEqual(discharged,initial_stored*eta+1e-8)
                self.assertAlmostEqual(initial_stored-discharged/eta,r.physical.batteries[VPP]['stored_mwh'],places=8)
                water=water_check(r);retail=verify_projection(r)
                server.save_room(RID,r,directory=data);final=capture(r,data)
                replay=out/'fresh-replay.json'
                subprocess.run([sys.executable,'scripts/hydro_budget_acceptance.py','--replay',str(data),'--report',str(replay)],check=True)
                self.assertEqual(final,json.loads(replay.read_text()))
                result={'mode':mode,'seed':r.seed,'subjects':len(r.roster),'points':r.physical.step,
                    'initial':initial,'after_fills':contracted,'after_window_switch':window,'policy_fills':fills,
                    'water':water,'storage':{'initial_mwh':initial_stored,'discharged_mwh':discharged,'final_mwh':r.physical.batteries[VPP]['stored_mwh'],'efficiency':eta},
                    'retail':retail,'final':final,'fresh_process_equal':True,
                    'scope':'real policy quotations plus explicit synthetic counterparties;autonomous NPC actions disabled;far weather query is diagnostic,not a legal far-date order;no unpublished variable inflow exists in current model'}
                (out/'report.json').write_text(json.dumps(result,indent=2));results.append(result)
            (root/'summary.json').write_text(json.dumps([{'mode':x['mode'],'subjects':x['subjects'],'points':x['points'],'water':x['water'],'storage':x['storage'],'fresh_process_equal':x['fresh_process_equal']} for x in results],indent=2))
