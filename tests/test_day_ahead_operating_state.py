"""Regression for known-state DA/RT constraint mismatch, not a UI substitute."""
from copy import deepcopy
import unittest
from unittest.mock import patch
from tests.test_shared_physical import tiny_room
from arena.day_ahead import clear_day
from arena.physical_world import dc_dispatch

class DayAheadOperatingStateTests(unittest.TestCase):
    def test_initial_lower_bounds_and_ramps_are_preserved_without_actual_reads(self):
        r=tiny_room(horizon_days=1); before=deepcopy(r.physical.generator_state); first=[]
        def capture(specs,*args,**kwargs):
            if not first:first.extend(deepcopy(specs))
            return dc_dispatch(specs,*args,**kwargs)
        with patch('arena.day_ahead.dc_dispatch',side_effect=capture), patch.object(r.physical,'propose',side_effect=AssertionError('future actual read')):
            result=clear_day(r,r.start_day)
        self.assertEqual(before,r.physical.generator_state)
        self.assertEqual(r.physical.step,0)
        specs={x['id']:x for x in first}
        self.assertAlmostEqual(specs['gen_thermal_001']['minimum'],5.)
        self.assertAlmostEqual(specs['gen_thermal_001']['maximum'],7.)
        self.assertAlmostEqual(specs['gen_hydro_001']['minimum'],1.2405)
        self.assertAlmostEqual(specs['gen_hydro_001']['maximum'],2.8405)
        self.assertAlmostEqual(result['prices'][0],.08)
        self.assertEqual(len(result['prices']),96)
        self.assertLessEqual(result['max_balance_residual_mw'],1e-6)

    def test_known_repair_is_respected_without_drawing_future_faults(self):
        r=tiny_room(horizon_days=1);r.physical.generator_state['gen_thermal_001']['repair_step']=4
        captured=[]
        def capture(specs,*args,**kwargs):
            captured.append(next(deepcopy(x) for x in specs if x['id']=='gen_thermal_001'))
            return dc_dispatch(specs,*args,**kwargs)
        with patch('arena.day_ahead.dc_dispatch',side_effect=capture),patch.object(r.physical,'_rng',side_effect=AssertionError('future random draw')):
            clear_day(r,r.start_day)
        self.assertTrue(all(x['maximum']==0 for x in captured[:4]))
        self.assertEqual(r.physical.generator_state['gen_thermal_001']['repair_step'],4)

    def test_known_battery_plan_is_included_and_inventory_remains_private(self):
        r=tiny_room(horizon_days=1);r.physical.set_battery_plan('vpp_001',1.)
        before=deepcopy(r.physical.batteries);demands=[]
        def capture(specs,demand,injections,lines):
            demands.append(sum(demand.values()))
            return dc_dispatch(specs,demand,injections,lines)
        with patch('arena.day_ahead.dc_dispatch',side_effect=capture):clear_day(r,r.start_day)
        charged=demands[0];demands.clear();r.physical.set_battery_plan('vpp_001',0.)
        with patch('arena.day_ahead.dc_dispatch',side_effect=capture):clear_day(r,r.start_day)
        self.assertAlmostEqual(charged-demands[0],1.)
        self.assertEqual(before,r.physical.batteries)

if __name__=='__main__':unittest.main()
