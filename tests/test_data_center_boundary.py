"""Audit existing continuous demand; no fitted cooling model is implied."""
from copy import deepcopy
from dataclasses import replace
from datetime import timedelta
from math import fsum
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import json, os, unittest

from arena.production import ProductionModel
from arena.npc_production import prepare_factory_plan
from arena.npc_schedule import EnterpriseState, profile_for_room
from arena.npc_controller import _declaration
from arena import server
from arena.management import Management
from arena.retail_contracts import money
from scripts.factory_shape_acceptance import make_room, run_native, RID
from scripts.check_retail_adjustments import verify_projection

CLIENT='load_data_center_010'
RETAILER='retailer_001'


class DataCenterBoundaryTests(unittest.TestCase):
    def test_continuous_profile_has_no_movable_block_and_fixed_base_is_not_curtailed(self):
        m=ProductionModel('data_center','iot',7,load_factor=.07)
        day=make_room().start_day
        normal=m.hourly_parts(day,'normal')
        self.assertEqual(normal,m.hourly_parts(day,'avoid_peak'))
        self.assertEqual(normal,m.hourly_parts(day+timedelta(days=3),'avoid_peak'))
        self.assertEqual(m.recovery_capacity_mwh(),0)
        with self.assertRaises(ValueError):m.set_plan(day,'catch_up',.01)
        before=m.actual_breakdown(day)
        m.curtail(day,0,4,m.profile['max_realtime_curtail_fraction'])
        after=m.actual_breakdown(day)
        fixed,flex=normal
        for i in range(4):
            # Same seeded innovation: only the declared adjustable fraction falls.
            expected=(fixed[0]+flex[0]*(1-.08))/(fixed[0]+flex[0])
            self.assertAlmostEqual(after['gross_mwh'][i]/before['gross_mwh'][i],expected,places=5)
        self.assertEqual(before['gross_mwh'][4:],after['gross_mwh'][4:])

    def test_direct_npc_retains_continuous_plan_without_reading_future(self):
        r=make_room(native=True)
        direct=replace(r.participants[CLIENT],kind='industrial',side='buy',retailer_id=None,claimable=True)
        # Controller guard audited independently; no market ownership is reassigned.
        r.participants[CLIENT]=direct
        r.start();state=EnterpriseState(CLIENT);day=r.earliest_delivery
        with patch.object(r.production[CLIENT],'actual_breakdown',side_effect=AssertionError('future actual')),patch.object(r.physical,'_rng',side_effect=AssertionError('future draw')):
            prepare_factory_plan(r,CLIENT,day,profile_for_room(r,CLIENT),state)
        self.assertEqual(state.production_assessments[str(day)]['reason'],'no_shiftable_block')
        self.assertEqual(r.production[CLIENT].plans[day],'normal')

    def test_published_weather_changes_pv_net_load_and_real_retail_procurement_not_gross(self):
        samples=[]
        for solar in (.2,1.3):
            r=make_room(solar=solar,coverage=0.)
            # Isolate the represented customer's demand effect within this portfolio.
            for client in r.participants[RETAILER].client_ids:
                if client!=CLIENT:r.production[client].profile['onsite_pv_mw']=0.
            r.start();day=r.earliest_delivery
            frozen=deepcopy(list(r.physical.rows));contracts=deepcopy(r.contract_book.records)
            with patch.object(r.physical,'_rng',side_effect=AssertionError('future draw')),patch.object(r.production[CLIENT],'actual_breakdown',side_effect=AssertionError('future actual')):
                points=r.physical.forecast_factory_points(CLIENT,day,13)
                assessment={}
                proposal=_declaration(r,RETAILER,day,13,profile_for_room(r,RETAILER),100,assessment=assessment)
            self.assertIsNotNone(proposal);self.assertEqual(proposal['side'],'buy')
            self.assertEqual(list(r.physical.rows),frozen);self.assertEqual(r.contract_book.records,contracts)
            r.submit('gen_thermal_001','sell',day,13,.08,proposal['quantity_mwh'])
            r.submit(RETAILER,'buy',day,13,proposal['price'],proposal['quantity_mwh'])
            self.assertEqual(len(r.market.trades),1)
            self.assertEqual(list(r.physical.rows),frozen)
            samples.append({'solar':solar,'gross':fsum(p['gross_mwh'] for p in points),'net':fsum(p['grid_mwh'] for p in points),'portfolio_net':r._forecast(RETAILER,day,13),'quantity':proposal['quantity_mwh'],'proposal':proposal,'assessment':assessment})
        self.assertEqual(samples[0]['gross'],samples[1]['gross'])
        self.assertGreater(samples[0]['net'],samples[1]['net'])
        self.assertGreater(samples[0]['quantity'],samples[1]['quantity'])
        self.assertAlmostEqual(samples[0]['portfolio_net']-samples[1]['portfolio_net'],samples[0]['net']-samples[1]['net'],places=3)
        if os.environ.get('DATA_CENTER_OUTPUT'):
            p=Path(os.environ['DATA_CENTER_OUTPUT']);p.mkdir(parents=True,exist_ok=True)
            (p/'procurement.json').write_text(json.dumps(samples,indent=2,default=str))

    def test_native_customer_delivery_both_contracts_and_fresh_replay(self):
        with TemporaryDirectory() as td:
            root=Path(os.environ.get('DATA_CENTER_OUTPUT',td));summaries=[]
            for mode in ('cost_plus','fixed_price'):
                out=root/mode;report=run_native(mode,out)
                r=server.load_room(RID,directory=out/'data',management=Management(out/'data'/'management.json'))
                rows=list(r.physical.rows);meters=[]
                for row in rows:
                    own=r.physical.realized_factory_onsite(row,CLIENT)
                    self.assertAlmostEqual(row['meters_mwh'][CLIENT]+own['pv_mwh']+own['waste_heat_mwh'],row['produced_units'][CLIENT],places=7)
                    meters.append(row['meters_mwh'][CLIENT])
                projection=verify_projection(r)
                client=next(c for c in projection['current']['clients'] if c['id']==CLIENT)
                self.assertAlmostEqual(client['meter_mwh'],fsum(meters),places=8)
                expected=client['meter_mwh']*projection['current']['contract']['rate_yuan_per_mwh']
                if mode=='cost_plus':
                    # Use independent raw allocation oracle, before currency rounding.
                    from scripts.retail_adjustment_fixture import oracle,accounts
                    expected+=oracle(r,accounts(r))['cost'][CLIENT]
                self.assertEqual(money(client['retail_bill_yuan']),money(expected))
                self.assertFalse(r.settlements[CLIENT]);self.assertTrue(report['fresh_process_exact_replay'])
                summaries.append({'mode':mode,'client':client,'retail_bridge':projection['bridge'],'points':len(rows),'native_orders':report['orders'],'native_trades':report['trades']})
            if os.environ.get('DATA_CENTER_OUTPUT'):(root/'customer-closure.json').write_text(json.dumps(summaries,indent=2,default=str))
