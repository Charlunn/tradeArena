"""Same issued information, exact point tuples, and no cross-call memoization."""
from copy import deepcopy
from datetime import timedelta
from math import fsum
import struct
import unittest
from unittest.mock import patch
from tests.test_shared_physical import tiny_room
from tests.reference.meter_points_before_reuse import planned_meter_points as before


def bits(values):
    return struct.pack('!4d', *values)


class MeterForecastReuseTests(unittest.TestCase):
    def test_each_point_read_obtains_rounded_forecast_once(self):
        r=tiny_room();day=r.start_day+timedelta(days=2)
        for actor in r.participants:
            with self.subTest(actor=actor),patch.object(r,'_forecast',wraps=r._forecast) as read:
                r.planned_meter_points(actor,day,18)
                self.assertEqual(read.call_args_list,[unittest.mock.call(actor,day,18)])

    def test_exact_legacy_bits_for_all_roles_windows_and_storage_boundaries(self):
        r=tiny_room();b=r.physical.batteries['vpp_001']
        for step,power,stored in ((0,0.,0.),(40,-1.,.2),(95,1.,b['capacity_mwh']-.1),(96,-1.,b['capacity_mwh'])):
            r.physical.step=step;b['stored_mwh']=stored;r.physical.set_battery_plan('vpp_001',power)
            r.generation_plans[('gen_solar_001',r.start_day+timedelta(days=1))]=.37
            for offset in (0,1,2):
                day=r.start_day+timedelta(days=offset)
                for hour in (0,7,12,18,23):
                    for actor in r.participants:
                        with self.subTest(step=step,actor=actor,offset=offset,hour=hour):
                            self.assertEqual(bits(r.planned_meter_points(actor,day,hour)),bits(before(r,actor,day,hour)))

    def test_vpp_preserves_separate_hourly_storage_arithmetic_and_reads(self):
        r=tiny_room();actor='vpp_001';day=r.start_day;b=r.physical.batteries[actor]
        b.update(power_mw=4.,efficiency=.8,capacity_mwh=10.,stored_mwh=1.5)
        r.physical.set_battery_plan(actor,-4.)
        with patch.object(r.physical,'planned_battery_hourly',wraps=r.physical.planned_battery_hourly) as hourly:
            got=r.planned_meter_points(actor,day,0)
            self.assertEqual(hourly.call_count,1)
        self.assertEqual(bits(got),bits(before(r,actor,day,0)))
        self.assertEqual(fsum(got),r.planned_meter_hourly(actor,day,0))
        self.assertEqual(b['stored_mwh'],1.5)

    def test_next_call_observes_new_issued_step_plan_weather_and_inventory(self):
        r=tiny_room();day=r.start_day+timedelta(days=1)
        def check():
            return {actor:bits(r.planned_meter_points(actor,day,18)) for actor in r.participants}
        first=check()
        r.physical.controls['solar_resource']=0.;r.generation_plans[('gen_thermal_001',day)]=.2
        r.physical.step=95;r.physical.batteries['vpp_001']['stored_mwh']=.1;r.physical.set_battery_plan('vpp_001',-1.)
        second=check();self.assertNotEqual(first['gen_solar_001'],second['gen_solar_001'])
        for actor in r.participants:self.assertEqual(second[actor],bits(before(r,actor,day,18)))
        with patch.object(r,'_forecast',return_value=0.):zero=r.planned_meter_points('load_cement_002',day,18)
        with patch.object(r,'_forecast',return_value=3.25):changed=r.planned_meter_points('load_cement_002',day,18)
        self.assertEqual(zero,(0.,)*4);self.assertEqual(fsum(changed),3.25)

    def test_reads_do_not_reveal_actuals_or_mutate_physical_business_state(self):
        r=tiny_room();day=r.start_day+timedelta(days=2)
        state=deepcopy((r.physical.generator_state,r.physical.batteries,list(r.physical.rows),r.commands,r.pending_decisions))
        with patch.object(r.physical,'_rng',side_effect=AssertionError('unpublished actual')),patch.object(r.physical,'propose',side_effect=AssertionError('future dispatch')):
            for model in r.production.values():
                with patch.object(model,'actual_breakdown',side_effect=AssertionError('future production')):
                    for actor in r.participants:r.planned_meter_points(actor,day,18)
        self.assertEqual(state,(r.physical.generator_state,r.physical.batteries,list(r.physical.rows),r.commands,r.pending_decisions))


if __name__=='__main__':unittest.main()
