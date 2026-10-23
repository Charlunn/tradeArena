"""Seed73 own rooftop PV must share issued/realized room weather boundaries."""
from copy import deepcopy
from datetime import timedelta
from types import SimpleNamespace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from tests.test_shared_physical import tiny_room


ACTOR = 'load_cement_002'


class RooftopWeatherTests(unittest.TestCase):
    def contrast(self):
        clear = tiny_room(horizon_days=1)
        clear.physical.step = 52
        cloudy = deepcopy(clear)
        clear.physical.cloud = .05
        cloudy.physical.cloud = .9
        return clear, cloudy

    def test_issued_weather_changes_own_rooftop_net_load_forecast(self):
        clear, cloudy = self.contrast()
        with patch.object(clear.production[ACTOR], 'actual_breakdown', side_effect=AssertionError('future actual')):
            with patch.object(clear.physical, '_rng', side_effect=AssertionError('future weather innovation')):
                low = clear._forecast(ACTOR, clear.start_day, 13)
        high = cloudy._forecast(ACTOR, cloudy.start_day, 13)
        self.assertGreater(high, low)

    def test_current_weather_changes_actual_factory_grid_demand(self):
        clear, cloudy = self.contrast()
        random = SimpleNamespace(gauss=lambda *args: 0., random=lambda: 1.)
        rows = []
        for room in (clear, cloudy):
            with patch.object(room.physical, '_rng', return_value=random):
                row, _ = room.physical.propose(room.start_day, 52, {})
            rows.append(row)
            self.assertEqual(len(room.physical.rows), 0)  # Uncommitted candidate.
        self.assertGreater(sum(rows[1]['requested_mw'].values()), sum(rows[0]['requested_mw'].values()))

    def test_no_rooftop_capacity_has_no_weather_load_effect(self):
        clear,cloudy=self.contrast()
        for room in (clear,cloudy):room.production[ACTOR].profile['onsite_pv_mw']=0.
        self.assertEqual(clear._forecast(ACTOR,clear.start_day,13),cloudy._forecast(ACTOR,cloudy.start_day,13))
        self.assertTrue(all(p['pv_mwh']==0 for p in clear.physical.forecast_factory_points(ACTOR,clear.start_day,13)))

    def test_night_and_zero_resource_have_zero_pv(self):
        room=tiny_room()
        self.assertTrue(all(p['pv_mwh']==0 for p in room.physical.forecast_factory_points(ACTOR,room.start_day,0)))
        room.physical.controls['solar_resource']=0.
        self.assertTrue(all(p['pv_mwh']==0 for p in room.physical.forecast_factory_points(ACTOR,room.start_day,13)))

    def test_zero_current_resource_and_zero_gross_cannot_create_pv_delivery(self):
        room,_=self.contrast();room.physical.controls['solar_resource']=0.
        row,_=room.physical.propose(room.start_day,52,{})
        own=room.physical.realized_factory_onsite(row,ACTOR)
        self.assertEqual(own['pv_mwh'],0.)
        self.assertEqual(room.production[ACTOR].onsite_supply(0.,10.,1.,.25)['pv_mwh'],0.)
        self.assertEqual(room.production[ACTOR].onsite_supply(0.,10.,1.,.25)['waste_heat_mwh'],0.)
        self.assertAlmostEqual(sum(row['meters_mwh'].values()),0.,places=7)

    def test_cross_midnight_forecast_uses_target_date_and_same_issued_points(self):
        room=tiny_room();room.physical.step=95
        day=room.start_day+timedelta(days=1)
        issuance=room.physical.forecast(58)
        selected=[p for p in issuance['points'] if 148<=p['step']<152]
        model=room.production[ACTOR]
        actual=room.physical.forecast_factory_points(ACTOR,day,13)
        for p,weather in zip(actual,selected):
            self.assertAlmostEqual(p['pv_mwh'],min(p['gross_mwh'],model.profile['onsite_pv_mw']*model.load_factor*min(1.,weather['solar_factor'])/4))
        self.assertEqual(len(selected),4)

    def test_repeated_forecasts_and_summary_do_not_change_actual_path(self):
        room=tiny_room();room.start();peer=deepcopy(room)
        for _ in range(3):
            room.physical.production_summary(ACTOR,room.earliest_delivery)
            for h in range(24):room._forecast('vpp_001',room.earliest_delivery,h)
        room.advance_tick();peer.advance_tick()
        self.assertEqual(room.physical.rows,peer.physical.rows)
        self.assertEqual(room.interval_ledger,peer.interval_ledger)

    def test_unrealized_forecast_does_not_populate_actual_telemetry(self):
        room=tiny_room()
        self.assertGreater(room.physical.production_summary(ACTOR,room.earliest_delivery)['onsite_pv_mwh'],0.)
        self.assertEqual(room._telemetry(ACTOR)['observed_pv_mwh'],0.)
        self.assertEqual(room._telemetry(ACTOR)['visible_points'],0)

    def test_outside_public_horizon_estimate_is_explicit_not_a_published_forecast(self):
        room=tiny_room()
        self.assertEqual(room.physical.production_summary(ACTOR,room.start_day)['forecast_basis'],'issued_weather_projection')
        self.assertEqual(room.physical.production_summary(ACTOR,room.start_day+timedelta(days=40))['forecast_basis'],'extended_or_climatological_plan_estimate')
        room.physical.step=96
        self.assertEqual(room.physical.production_summary(ACTOR,room.start_day)['forecast_basis'],'past_day_current_info_estimate')

    def test_effective_capacity_and_self_consumption_bound_oversupply(self):
        room=tiny_room();model=room.production[ACTOR]
        supply=model.onsite_supply(.001,0.,100.,.25)
        self.assertEqual(supply['pv_mwh'],.001)
        self.assertEqual(supply['waste_heat_mwh'],0.)
        self.assertGreater(supply['curtailed_generation_mwh'],0.)
        supply=model.onsite_supply(100.,0.,100.,.25)
        self.assertAlmostEqual(supply['pv_mwh'],model.profile['onsite_pv_mw']*model.load_factor*.25)
        summary=room.physical.production_summary(ACTOR,room.start_day)
        self.assertEqual(summary['onsite_pv_capacity_mw'],model.profile['onsite_pv_mw']*model.load_factor)

    def test_hourly_forecast_matches_issued_quarter_solar_and_summary(self):
        room,_=self.contrast();model=room.production[ACTOR]
        fixed,flex=model.hourly_parts(room.start_day)
        factors=[p['solar_factor'] for p in room.physical.forecast(4)['points']]
        gross=(fixed[13]+flex[13])/4
        expected=[]
        for factor in factors:
            pv=min(gross,model.profile['onsite_pv_mw']*model.load_factor*min(1.,factor)/4)
            heat=min(gross-pv,min(model.profile['waste_heat_mw']*model.load_factor,fixed[13]*.8)/4)
            expected.append(gross-pv-heat)
        self.assertEqual(room._forecast(ACTOR,room.start_day,13),round(sum(expected),4))
        summary=room.physical.production_summary(ACTOR,room.start_day)
        self.assertEqual(summary['hourly_forecast_mwh'][13],round(sum(expected),4))
        self.assertEqual(summary['forecast_issued_step'],52)

    def test_forecast_vintage_is_detached_and_contracts_stay_frozen(self):
        room=tiny_room();book=deepcopy(room.contract_book.records)
        issued=room.physical.forecast(96);frozen=deepcopy(issued)
        room.start();day_ahead=deepcopy(room.day_ahead_results)
        room.advance_tick()
        self.assertEqual(issued,frozen)
        self.assertEqual(room.contract_book.records,book)
        self.assertEqual(room.day_ahead_results,day_ahead)

    def test_forecast_error_current_delivery_and_delayed_actual_visibility(self):
        room=tiny_room();room.start()
        while room.current_point<52:room.advance_tick()
        forecast=room.physical.forecast_factory_points(ACTOR,room.trading_day,13)[0]
        visible_before=room._telemetry(ACTOR)['visible_points']
        # An unanticipated current innovation is a forecast error, not a rewrite
        # of the previous issuance. The point becomes actual only on commit.
        innovation=SimpleNamespace(gauss=lambda *args:.2,random=lambda:1.)
        before=deepcopy(room.physical.rows)
        with patch.object(room.physical,'_rng',return_value=innovation):
            candidate,_=room.physical.propose(room.trading_day,52,{})
        self.assertEqual(room.physical.rows,before)
        with patch.object(room.physical,'_rng',return_value=innovation):room.advance_tick()
        row=room.physical.rows[-1];own=room.physical.realized_factory_onsite(row,ACTOR)
        model=room.production[ACTOR]
        self.assertAlmostEqual(own['pv_mwh'],min(row['produced_units'][ACTOR],model.profile['onsite_pv_mw']*model.load_factor*min(1.,row['solar_factor'])/4))
        self.assertNotAlmostEqual(own['pv_mwh'],forecast['pv_mwh'],places=7)
        self.assertAlmostEqual(own['pv_mwh']+own['waste_heat_mwh']+row['meters_mwh'][ACTOR],row['produced_units'][ACTOR])
        self.assertAlmostEqual(sum(row['meters_mwh'].values()),0.,places=7)
        self.assertEqual(room._telemetry(ACTOR)['visible_points'],visible_before+1)
        visible=list(room.physical.day_rows(room.trading_day))[:room._telemetry(ACTOR)['visible_points']]
        self.assertEqual(room._telemetry(ACTOR)['observed_pv_mwh'],round(sum(room.physical.realized_factory_onsite(p,ACTOR)['pv_mwh'] for p in visible),3))

    def test_day_ahead_uses_same_boundary_weather_without_future_reads(self):
        from arena.day_ahead import clear_day
        from arena.physical_world import dc_dispatch
        demands=[]
        for cloud in (.05,.9):
            room=tiny_room();room.physical.cloud=cloud;rows=[]
            def dispatch(specs,demand,*args,**kwargs):
                rows.append(dict(demand));return dc_dispatch(specs,demand,*args,**kwargs)
            with patch('arena.day_ahead.dc_dispatch',side_effect=dispatch),patch.object(room.physical,'_rng',side_effect=AssertionError('future random')):
                clear_day(room,room.start_day)
            demands.append(rows[52])
        self.assertGreater(sum(demands[1].values()),sum(demands[0].values()))

    def test_cross_day_npc_hedge_fill_delivery_settlement_and_full_replay(self):
        from arena.npc_controller import _declaration
        from arena.npc_schedule import profile_for_room
        from arena.server import save_room,load_room
        from arena.management import Management
        from scripts.benchmark_room_restore import record_digest
        cases=[]
        for resource in (.2,1.3):
            room=tiny_room(horizon_days=1,scenario_controls={'solar_resource':resource})
            room.start();day=room.earliest_delivery
            assessment={}
            proposal=_declaration(room,ACTOR,day,13,profile_for_room(room,ACTOR),100,assessment=assessment)
            self.assertIsNotNone(proposal)
            self.assertEqual(proposal['side'],'buy')
            history=deepcopy(room.physical.rows)
            room.submit('gen_hydro_001','sell',day,13,.08,proposal['quantity_mwh'])
            room.submit(ACTOR,proposal['side'],day,13,proposal['price'],proposal['quantity_mwh'])
            self.assertEqual(len(room.market.trades),1)
            self.assertEqual(room.physical.rows,history)
            forecast=room._forecast(ACTOR,day,13)
            while not room.finished:room.advance_day()
            self.assertEqual(room.physical.step,288)
            self.assertAlmostEqual(room.settlements[ACTOR][-1].actual_load_mwh,sum(p['meters_mwh'][ACTOR] for p in room.physical.day_rows(day)),places=3)
            for ledger in room.interval_ledger:
                self.assertAlmostEqual(ledger['account_cash_yuan']+ledger['clearing_pool_cash_yuan'],0.,places=6)
                self.assertAlmostEqual(ledger['sum_contract_mwh'],0.,places=7)
            with TemporaryDirectory(prefix='rooftop-replay-') as td:
                path=Path(td);save_room('rooftop00001',room,directory=path)
                restored=load_room('rooftop00001',directory=path,management=Management(path/'management.json'))
                self.assertEqual(record_digest(restored),record_digest(room))
            cases.append((forecast,proposal['quantity_mwh']))
        self.assertGreater(cases[0][0],cases[1][0])
        self.assertGreater(cases[0][1],cases[1][1])


if __name__ == '__main__':
    unittest.main()
