"""Boundary tests for independent, non-committing shortage diagnostics."""
from copy import deepcopy
from datetime import timedelta
import unittest

from arena.physical_world import NODES, dc_dispatch
from scripts.check_physical_shortfall import audit_row, counterfactuals, diagnose, shortage
from test_shared_physical import tiny_room


class PhysicalShortfallTests(unittest.TestCase):
    def fixture(self):
        specs=[{'id':'thermal','node':'west','minimum':0.,'maximum':0.,'cost':300.},
               {'id':'physical_import','node':'central','minimum':0.,'maximum':0.,'cost':450.}]
        assets={'thermal':{'kind':'thermal','capacity_mw':20.},
                'physical_import':{'kind':'external','capacity_mw':0.}}
        demand=dict(west=0.,central=10.,east=0.)
        lines=[{'id':'wc','source':'west','target':'central','capacity_mw':0.,'reactance_pu':.1},
               {'id':'ce','source':'central','target':'east','capacity_mw':20.,'reactance_pu':.1}]
        return dict(specs=specs, demand=demand, injections=dict.fromkeys(NODES,0.), lines=lines,
                    assets=assets,batteries={},charge={},flexible_reduction=dict.fromkeys(NODES,0.))

    def test_independent_bounds_are_not_additive_and_inputs_unchanged(self):
        inputs=self.fixture(); original=deepcopy(inputs)
        result=counterfactuals(**inputs)
        self.assertEqual(inputs,original)
        self.assertAlmostEqual(result['baseline_replay'],10)
        self.assertAlmostEqual(result['thermal_nameplate_without_outage_commitment_or_ramp'],10)
        self.assertAlmostEqual(result['line_limits_relaxed_same_topology'],10)
        self.assertAlmostEqual(result['central_import_capacity_relaxed'],0)
        # Thermal alone and lines alone do not help, jointly they do.
        combined=deepcopy(inputs);combined['specs'][0]['maximum']=20;combined['lines'][0]['capacity_mw']=20
        self.assertAlmostEqual(counterfactuals(**combined)['baseline_replay'],0)

    def test_network_bottleneck_with_sufficient_total_supply(self):
        inputs=self.fixture();inputs['specs'][0]['maximum']=20
        result=counterfactuals(**inputs)
        self.assertAlmostEqual(result['baseline_replay'],10)
        self.assertAlmostEqual(result['line_limits_relaxed_same_topology'],0)

    def test_storage_is_limited_by_inventory_and_efficiency(self):
        inputs=self.fixture();inputs['assets']['battery:b']={'node':'central'}
        inputs['batteries']['b']={'power_mw':20.,'stored_mwh':1.,'efficiency':.9,'capacity_mwh':10.}
        inputs['charge']['b']=0.
        result=counterfactuals(**inputs)
        self.assertAlmostEqual(result['storage_max_discharge_from_actual_start_inventory'],6.4)
        inputs['batteries']['b']['stored_mwh']=0
        self.assertAlmostEqual(counterfactuals(**inputs)['storage_max_discharge_from_actual_start_inventory'],10)

    def test_storage_counterfactual_removes_charging_request(self):
        inputs=self.fixture();inputs['assets']['battery:b']={'node':'central'}
        inputs['batteries']['b']={'power_mw':20.,'stored_mwh':0.,'efficiency':.9,'capacity_mwh':10.}
        inputs['charge']['b']=3.
        self.assertAlmostEqual(counterfactuals(**inputs)['storage_max_discharge_from_actual_start_inventory'],7)

    def test_flexible_drop_not_supply(self):
        inputs=self.fixture();inputs['flexible_reduction']['central']=4
        self.assertAlmostEqual(counterfactuals(**inputs)['drop_current_flexible_production_without_recovery'],6)

    def test_diagnosis_preserves_actual_trajectory_and_all_balances(self):
        a=tiny_room(physical_options={'scenario':'outage'});b=tiny_room(physical_options={'scenario':'outage'})
        for point in range(44):
            report,raw=diagnose(a.physical,a.start_day,point,a.generation_plans)
            row,state=b.physical.propose(b.start_day,point,b.generation_plans)
            b.physical.commit(row,state)
            self.assertEqual(raw['row'],row)
            self.assertEqual(a.physical.generator_state,b.physical.generator_state)
            self.assertEqual(a.physical.batteries,b.physical.batteries)
            self.assertEqual(a.physical.production_state,b.physical.production_state)
            self.assertLessEqual(max(report['conservation_residuals'].values()),1e-6)
            self.assertLessEqual(report['aggregate_capacity_shortfall_lower_bound_mwh'],report['unserved_mwh']+1e-6)

    def test_audit_rejects_corrupted_meter(self):
        room=tiny_room();world=room.physical
        before=deepcopy(world.production_state)
        _,raw=diagnose(world,room.start_day,0,{})
        raw['row']['meters_mwh']['invented']=1.
        inputs=raw['dispatch_inputs']
        with self.assertRaises(AssertionError):
            audit_row(raw['row'],inputs['specs'],inputs['demand'],inputs['injections'],before,world.production_state)

    def test_nodal_audit_detects_meter_cancelling_error(self):
        room=tiny_room();world=room.physical;before=deepcopy(world.production_state)
        _,raw=diagnose(world,room.start_day,0,{})
        raw['row']['flows_mw']['west-central']+=1
        inputs=raw['dispatch_inputs']
        with self.assertRaises(AssertionError):
            audit_row(raw['row'],inputs['specs'],inputs['demand'],inputs['injections'],before,world.production_state)


if __name__=='__main__': unittest.main()
