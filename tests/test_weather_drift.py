"""Published drift and owned generation must agree without future weather access."""
from copy import deepcopy
from datetime import timedelta
from unittest.mock import patch
import unittest
from tests.test_shared_physical import tiny_room

class WeatherDriftTests(unittest.TestCase):
    def test_coupled_drift_clipping_and_hourly_generation(self):
        r=tiny_room(horizon_days=1);w=r.physical;w.cloud=.9;w.wind_factor=.4
        before=(w.cloud,w.wind_factor,w.step,deepcopy(w.generator_state))
        with patch.object(w,'_rng',side_effect=AssertionError('future random')):
            forecast=w.forecast(96)
            actor=r.participants['gen_wind_001']
            q=w.forecast_hourly(actor,r.start_day,0)
        self.assertAlmostEqual(forecast['points'][0]['wind_factor']/w.controls['wind_resource'],.3934)
        expected=w.assets[actor.id]['capacity_mw']*sum(min(1.,p['wind_factor']) for p in forecast['points'][:4])/4
        self.assertAlmostEqual(q,expected)
        self.assertEqual(before,(w.cloud,w.wind_factor,w.step,w.generator_state))
        self.assertEqual(forecast['kind'],'uncalibrated_noiseless_weather_drift')
        w.cloud=.95;w.wind_factor=.02
        rows=w._weather_projection(96)
        self.assertTrue(all(0<=c<=.95 and .02<=v<=.95 for c,v in rows))

    def test_far_opening_contract_baseline_does_not_grow_cache(self):
        r=tiny_room(horizon_days=31);w=r.physical;w.forecast(96)
        n=len(w._weather_projection_rows)
        for kind in ['solar','wind']:
            value=w.forecast_hourly(r.participants['gen_'+kind+'_001'],r.start_day+timedelta(days=80),12)
            self.assertGreaterEqual(value,0)
        self.assertEqual(len(w._weather_projection_rows),n)

if __name__=='__main__':unittest.main()
