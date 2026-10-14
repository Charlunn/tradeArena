"""Focused information-boundary and directional market regressions."""
from copy import deepcopy
from datetime import date, timedelta
from unittest.mock import patch
import unittest
from arena.npc_beliefs import calculate_belief, public_beliefs
from arena.public_forecast import delivery_forecast
from tests.test_shared_physical import tiny_room


def weather(origin, solar=.5, wind=.4):
    return [{'step':origin+i,'solar_factor':solar,'wind_factor':wind} for i in range(96)]


class PublicBeliefTests(unittest.TestCase):
    def inputs(self):
        return dict(persistence=.2,low=.08,high=.65,issued_step=40,target_day='2026-10-03',
                    target_origin=192,hour=12,lead_days=2,
                    forecast={'issued_step':40,'points':weather(192)},
                    baseline={'issued_step':0,'points':weather(0)},notices=[])

    def test_weather_delta_direction_and_limits(self):
        x=self.inputs();same=calculate_belief(**x)
        self.assertEqual(same.weather_delta,0)
        x['forecast']['points']=weather(192,0,0)
        worse=calculate_belief(**x);self.assertGreater(worse.reference,same.reference)
        self.assertLessEqual(worse.weather_delta,.06)
        x['forecast']['points']=weather(192,1,1)
        better=calculate_belief(**x);self.assertLess(better.reference,same.reference)
        self.assertGreaterEqual(better.weather_delta,-.06)
        self.assertTrue(all(.08<=v<=.65 for v in better.scenario_prices))

    def test_missing_future_or_duplicate_vintage_falls_back(self):
        for kind in ('missing','future','duplicate'):
            x=self.inputs()
            if kind=='missing': x['baseline']={}
            elif kind=='future': x['baseline']['issued_step']=41
            else:x['forecast']['points'].append(x['forecast']['points'][48])
            b=calculate_belief(**x)
            self.assertEqual(b.reference,.2);self.assertIsNotNone(b.fallback)

    def test_only_published_overlapping_finite_notices_change_risk(self):
        x=self.inputs();ordinary=calculate_belief(**x)
        event={'id':'known','kind':'thermal_outage','published_step':39,
               'effective_step':240,'expected_return_step':248}
        x['notices']=[event];b=calculate_belief(**x)
        self.assertEqual(b.reference,ordinary.reference)  # no hidden capacity guess
        self.assertGreater(b.uncertainty,ordinary.uncertainty)
        self.assertEqual(b.notice_ids,('known',))
        x['notices']=[event,event]
        self.assertEqual(calculate_belief(**x),b)
        for override in ({'published_step':41},{'expected_return_step':240},
                         {'effective_step':244},{'expected_return_step':None}):
            x['notices']=[{**event,**override}]
            self.assertEqual(calculate_belief(**x),ordinary)

    def test_shared_projection_is_same_as_direct_and_cache_is_bounded(self):
        r=tiny_room(horizon_days=1);r.start();day=r.earliest_delivery
        origin=(day-r.start_day).days*96
        direct=r.physical.forecast(origin+96-r.physical.step)
        projected=delivery_forecast(r,day)
        self.assertEqual(projected['points'],[p for p in direct['points'] if origin<=p['step']<origin+96])
        projected['points'][0]['wind_factor']=999
        self.assertNotEqual(delivery_forecast(r,day)['points'][0]['wind_factor'],999)
        r.physical.forecast(96)
        self.assertEqual(len(r.physical._forecast_vintages),1)
        r.advance_tick();r.physical.forecast(96)
        self.assertTrue(all(k[0]==r.physical.step for k in r.physical._forecast_vintages))

    def test_supported_later_month_date_has_explicit_forecast_gap(self):
        r=tiny_room(horizon_days=31);r.start()
        before=r.physical.step
        result=delivery_forecast(r,r.training_end_day)
        self.assertEqual(result['kind'],'beyond_forecast_horizon')
        self.assertEqual(result['points'],[])
        self.assertEqual(r.physical.step,before)
        nearby=delivery_forecast(r,r.earliest_delivery)
        self.assertEqual(len(nearby['points']),96)

    def test_room_shared_public_input_and_hidden_future_not_read(self):
        r=tiny_room(horizon_days=1);r.start();day=r.earliest_delivery
        before=deepcopy(r.day_ahead_results)
        with patch.object(r.physical,'propose',side_effect=AssertionError('future actual')):
            b=public_beliefs(r,day)
        self.assertEqual(len(b),24);self.assertIs(b,public_beliefs(r,day))
        self.assertEqual(r.day_ahead_results,before)
        self.assertEqual(delivery_forecast(r,day)['issued_step'],r.physical.step)
        self.assertIn('weather_reference',r.published_day_ahead()[0])
        self.assertTrue(all(x.fallback is None for x in b))
        # Changing private actual machinery never enters the pure public inputs.
        r.physical.generator_state['invented-private']={'repair_step':999999}
        r._npc_public_belief_cache.clear()
        with patch.object(r.physical,'propose',side_effect=AssertionError('future actual')):
            self.assertEqual(public_beliefs(r,day),b)


if __name__=='__main__':unittest.main()
