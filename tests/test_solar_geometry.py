"""Focused causal checks for shared date-aware solar timing, not UI acceptance."""
from datetime import date, timedelta
import unittest
from arena.solar_geometry import solar_shape
from tests.test_shared_physical import tiny_room


class SolarGeometryTests(unittest.TestCase):
    def test_qinghai_clock_and_day_length(self):
        day=date(2026,10,12)
        samples=[solar_shape(day,h/60) for h in range(1440)]
        noon=samples.index(max(samples))/60
        self.assertTrue(13.0 < noon < 13.2)
        self.assertEqual(solar_shape(day,6),0)
        self.assertGreater(solar_shape(day,18),0)
        self.assertEqual(solar_shape(day,20),0)
        summer=sum(solar_shape(date(2026,6,21),h/4)>0 for h in range(96))
        winter=sum(solar_shape(date(2026,12,21),h/4)>0 for h in range(96))
        self.assertGreater(summer,winter)
        self.assertTrue(all(0<=v<=1 for v in samples))

    def test_shared_forecast_target_date_and_rooftop(self):
        room=tiny_room()
        world=room.physical
        world.step=95
        before=(world.step,world.cloud,len(world.rows))
        forecast=world.forecast(96)['points']
        for lead,row in enumerate(forecast,1):
            absolute=95+lead-1
            day=world.start_day+timedelta(days=absolute//96)
            hour=(absolute%96+.5)/4
            cloud=.35+(world.cloud-.35)*.96**lead
            self.assertAlmostEqual(row['solar_factor'],solar_shape(day,hour)*(1-cloud)*world.controls['solar_resource'])
        self.assertEqual(before,(world.step,world.cloud,len(world.rows)))
        model=room.production['load_cement_002']
        day=world.start_day
        pv,_=model._onsite_hourly(day,18.5,False)
        self.assertAlmostEqual(pv,model.profile['onsite_pv_mw']*model.load_factor*solar_shape(day,18.5)*.8)
        actor=room.participants['gen_solar_001']
        target=day+timedelta(days=2)
        lead=max(0,(target-world.start_day).days*96+18*4-world.step)
        # An hour straddling sunset still contains energy before sunset.
        expected=world.assets[actor.id]['capacity_mw']*sum(min(1,solar_shape(target,18+(i+.5)/4)*(1-(.35+(world.cloud-.35)*.96**(lead+i+1)))*world.controls['solar_resource']) for i in range(4))/4
        self.assertAlmostEqual(world.forecast_hourly(actor,target,18),expected)

    def test_leap_day_and_invalid_hour(self):
        self.assertTrue(0<solar_shape(date(2028,2,29),13)<1)
        for hour in (-1,24,float('nan'),float('inf')):
            with self.assertRaises(ValueError):solar_shape(date(2026,10,12),hour)

if __name__=='__main__':unittest.main()
