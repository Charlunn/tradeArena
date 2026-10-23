"""Quarter means a 15-minute delivery interval, not a calendar quarter."""
from math import fsum
from copy import deepcopy
from dataclasses import replace
from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from arena.npc_utility import choose_hedge
import unittest
from arena.npc_controller import _declaration
from arena.npc_schedule import profile_for_room
from tests.test_shared_physical import tiny_room


class QuarterShapeTests(unittest.TestCase):
    def test_sunset_observation_retains_known_zero_output_intervals(self):
        room=tiny_room(horizon_days=1);room.start()
        actor='gen_solar_001';day=room.earliest_delivery;assessment={}
        _declaration(room,actor,day,18,profile_for_room(room,actor),100,assessment=assessment)
        central=assessment['observation'].scenarios[1].meters_mwh
        self.assertAlmostEqual(fsum(central),room.planned_meter_hourly(actor,day,18))
        self.assertEqual(central[2:],(0.,0.))
        self.assertLess(central[0],central[1])

    def test_own_rooftop_shape_reaches_industrial_risk_scenarios(self):
        room=tiny_room(horizon_days=1);room.start()
        actor='load_cement_002';day=room.earliest_delivery;assessment={}
        _declaration(room,actor,day,18,profile_for_room(room,actor),100,assessment=assessment)
        central=assessment['observation'].scenarios[1].meters_mwh
        expected=room.physical.forecast_factory_points(actor,day,18)
        self.assertGreater(central[2],central[0])
        self.assertAlmostEqual(central[2]-central[0],expected[2]['grid_mwh']-expected[0]['grid_mwh'],places=4)


    def test_sunrise_and_sunset_change_decision_with_identical_hour_totals(self):
        room=tiny_room(horizon_days=1);room.start();actor='gen_solar_001';day=room.earliest_delivery
        for hour in (7,18):
            with self.subTest(hour=hour):
                assessment={}
                proposal=_declaration(room,actor,day,hour,profile_for_room(room,actor),100,assessment=assessment)
                obs=assessment['observation']
                flat=replace(obs,scenarios=tuple(replace(s,meters_mwh=(fsum(s.meters_mwh)/4,)*4) for s in obs.scenarios))
                for a,b in zip(obs.scenarios,flat.scenarios):
                    self.assertAlmostEqual(fsum(a.meters_mwh),fsum(b.meters_mwh))
                    self.assertEqual((a.probability,a.prices_yuan_per_kwh),(b.probability,b.prices_yuan_per_kwh))
                self.assertEqual(obs.contracts_mwh,(room._position(actor,day,hour)/4,)*4)
                shaped=choose_hedge(obs,room.spot_rules,actions_remaining=100)
                previous=choose_hedge(flat,room.spot_rules,actions_remaining=100)
                self.assertGreater(previous.quantity_mwh,shaped.quantity_mwh*2)
                self.assertGreater(previous.quantity_mwh,proposal['quantity_mwh'])
                self.assertAlmostEqual(proposal['quantity_mwh'],int(shaped.quantity_mwh*1000)/1000)
                self.assertEqual(choose_hedge(obs,room.spot_rules,actions_remaining=0).quantity_mwh,0.)

    def test_flat_dispatchable_and_zero_solar_preserve_old_plan(self):
        room=tiny_room();room.start();day=room.earliest_delivery
        for actor in ('gen_thermal_001','gen_hydro_001'):
            self.assertEqual(room.planned_meter_points(actor,day,18),(room.planned_meter_hourly(actor,day,18)/4,)*4)
        room.physical.controls['solar_resource']=0.
        self.assertEqual(room.planned_meter_points('gen_solar_001',day,18),(0.,)*4)
        assessment={}
        self.assertIsNone(_declaration(room,'gen_solar_001',day,18,profile_for_room(room,'gen_solar_001'),100,assessment=assessment))
        self.assertEqual(assessment['reason'],'no_uncovered_exposure')

    def test_published_points_target_hour_day_and_generation_plan(self):
        room=tiny_room();room.physical.step=95
        actor='gen_solar_001';day=room.start_day+timedelta(days=1)
        room.generation_plans[(actor,day)]=.5
        for hour in (0,7,8,17,18,23):
            with self.subTest(hour=hour):
                expected=tuple(-room.physical.assets[actor]['capacity_mw']*.5*f/4
                               for f in room.physical._forecast_solar_factors(day,hour))
                points=room.planned_meter_points(actor,day,hour)
                self.assertAlmostEqual(fsum(points),room.planned_meter_hourly(actor,day,hour))
                for a,b in zip(points,expected):self.assertAlmostEqual(a,b,delta=.000051)
        self.assertEqual(room.planned_meter_points(actor,day,0),(0.,)*4)
        self.assertEqual(room.planned_meter_points(actor,day,23),(0.,)*4)

    def test_forecast_ignores_unrevealed_actuals_and_does_not_mutate_room(self):
        room=tiny_room();room.start();day=room.earliest_delivery
        rows=deepcopy(room.physical.rows);state=deepcopy(room.physical.generator_state)
        with patch.object(room.physical,'_rng',side_effect=AssertionError('future weather innovation')),patch.object(room.production['load_cement_002'],'actual_breakdown',side_effect=AssertionError('future production')):
            before={a:room.planned_meter_points(a,day,18) for a in room.participants}
            room.physical.events.append({'published_step':9999,'effective_step':200,'kind':'cloudy_supply'})
            after={a:room.planned_meter_points(a,day,18) for a in room.participants}
        self.assertEqual(before,after);self.assertEqual(rows,room.physical.rows);self.assertEqual(state,room.physical.generator_state)

    def test_retail_and_vpp_aggregate_clients_once(self):
        room=tiny_room();day=room.start_day+timedelta(days=2);owner='vpp_001'
        vpp=room.participants[owner]
        client=tuple(sum(room.physical.forecast_factory_points(c,day,18)[i]['grid_mwh'] for c in vpp.client_ids) for i in range(4))
        for kind in ('retailer','vpp'):
            row=replace(vpp,kind=kind)
            self.assertEqual(room.physical.forecast_meter_points(row,day,18),client)
        points=room.planned_meter_points(owner,day,18)
        self.assertAlmostEqual(fsum(points),room.planned_meter_hourly(owner,day,18))
        for a,b in zip(points,client):self.assertAlmostEqual(a,b,delta=.000051)

    def test_battery_depletes_or_fills_in_specific_interval_without_phantom_energy(self):
        room=tiny_room();owner='vpp_001';day=room.start_day
        b=room.physical.batteries[owner];b['power_mw']=4.;b['efficiency']=.8;b['capacity_mwh']=10.
        for power,stored,expected in ((-4.,1.5,(-1.,-.2,0.,0.)),(4.,9.,(1.,.25,0.,0.))):
            with self.subTest(power=power):
                b['stored_mwh']=stored;room.physical.set_battery_plan(owner,power)
                got=room.physical.planned_battery_points(owner,day,0)
                for a,c in zip(got,expected):self.assertAlmostEqual(a,c)
                self.assertAlmostEqual(fsum(got),room.physical.planned_battery_hourly(owner,day,0))
                self.assertEqual(room.physical.planned_battery_points(owner,day,1),(0.,)*4)
                self.assertEqual(room.physical.planned_battery_points(owner,day+timedelta(days=1),0),(0.,)*4)
                self.assertTrue(all(abs(p)<=b['power_mw']/4 for p in got))
                self.assertEqual(b['stored_mwh'],stored)
        room.physical.step=2
        self.assertEqual(room.physical.planned_battery_points(owner,day,0)[:2],(0.,0.))
        self.assertAlmostEqual(fsum(room.planned_meter_points(owner,day,0)),room.planned_meter_hourly(owner,day,0))

    def test_no_onsite_pv_industrial_plan_is_flat(self):
        room=tiny_room();actor='load_cement_002';day=room.start_day
        room.production[actor].profile['onsite_pv_mw']=0.
        points=room.planned_meter_points(actor,day,18)
        for value in points:self.assertAlmostEqual(value,room.planned_meter_hourly(actor,day,18)/4,delta=.000051)

    def test_wind_uses_issued_drift_with_own_capacity_and_no_actuals(self):
        room=tiny_room();room.physical.step=40;day=room.start_day+timedelta(days=2)
        actor='gen_wind_001';hour=18;lead=192+hour*4-40
        expected=[-room.physical.assets[actor]['capacity_mw']*min(1.,max(0.,w[1]*room.physical.controls['wind_resource']))/4
                  for w in room.physical._weather_projection(lead+4)[lead:lead+4]]
        with patch.object(room.physical,'propose',side_effect=AssertionError('future dispatch')):
            points=room.planned_meter_points(actor,day,hour)
        for a,b in zip(points,expected):self.assertAlmostEqual(a,b,delta=.000051)
        self.assertAlmostEqual(fsum(points),room.planned_meter_hourly(actor,day,hour))

    def test_retailer_scenarios_keep_client_shape_and_contract_mode(self):
        room=tiny_room();room.start();day=room.earliest_delivery;actor='vpp_001'
        room.participants[actor]=replace(room.participants[actor],kind='retailer')
        for mode in ('cost_plus','fixed_price'):
            room.physical_options['retail_contract']={'mode':mode,'rate_yuan_per_mwh':5. if mode=='cost_plus' else 180.}
            assessment={}
            _declaration(room,actor,day,18,profile_for_room(room,actor),100,assessment=assessment)
            obs=assessment['observation']
            self.assertEqual(obs.retail_mode,mode)
            self.assertEqual(obs.scenarios[1].meters_mwh,room.planned_meter_points(actor,day,18))
            self.assertGreater(len(set(obs.scenarios[1].meters_mwh)),1)
            self.assertEqual(obs.contracts_mwh,(room._position(actor,day,18)/4,)*4)

    def test_subprecision_hour_total_cannot_invent_opposite_sign_intervals(self):
        room=tiny_room();day=room.start_day
        with patch.object(room.physical,'forecast_meter_points',return_value=(.00001,)*4),patch.object(room,'_forecast',return_value=0.):
            self.assertEqual(room.planned_meter_points('load_cement_002',day,12),(0.,)*4)
            self.assertEqual(room.planned_meter_points('vpp_001',day,12),(0.,)*4)
        with patch.object(room.physical,'forecast_meter_points',return_value=(-.00001,)*4),patch.object(room,'_forecast',return_value=0.):
            self.assertEqual(room.planned_meter_points('gen_solar_001',day,12),(0.,)*4)

    def test_sunset_real_fill_delivery_settlement_and_exact_replay(self):
        from arena.server import save_room,load_room
        from arena.management import Management
        from scripts.benchmark_room_restore import record_digest
        room=tiny_room(horizon_days=1);room.start();actor='gen_solar_001';day=room.earliest_delivery
        assessment={};proposal=_declaration(room,actor,day,18,profile_for_room(room,actor),100,assessment=assessment)
        self.assertIsNotNone(proposal);self.assertEqual(proposal['side'],'sell')
        rows=deepcopy(room.physical.rows);opening=room.contract_book.terms(actor,day,18)
        room.submit('load_cement_002','buy',day,18,room.rules.fusion_price_max,proposal['quantity_mwh'])
        room.submit(actor,'sell',day,18,proposal['price'],proposal['quantity_mwh'])
        self.assertEqual(len(room.market.trades),1);self.assertEqual(rows,room.physical.rows)
        while not room.finished:room.advance_day()
        self.assertEqual(room.physical.step,288);self.assertEqual(room.contract_book.terms(actor,day,18),opening)
        for row in room.physical.rows:self.assertAlmostEqual(sum(row['meters_mwh'].values()),0.,places=7)
        for row in room.interval_ledger:
            self.assertAlmostEqual(row['account_cash_yuan']+row['clearing_pool_cash_yuan'],0.,places=6)
            self.assertAlmostEqual(row['sum_contract_mwh'],0.,places=7)
        with TemporaryDirectory(prefix='quarter-replay-') as td:
            path=Path(td);save_room('quarter00001',room,directory=path)
            restored=load_room('quarter00001',directory=path,management=Management(path/'management.json'))
            self.assertEqual(record_digest(restored),record_digest(room))


if __name__=='__main__':unittest.main()
