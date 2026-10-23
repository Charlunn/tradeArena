"""Fixed seed 73: causal contrasts, no universal shortage/price assertions."""
from copy import deepcopy
import unittest

from tests.test_shared_physical import tiny_room


class SupplyDemandScenarioTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rooms = {}
        for scenario in ('normal', 'light_load', 'tight', 'cloudy'):
            room = tiny_room(physical_options={'scenario': scenario})
            room.start()
            cls.rooms[scenario] = room

    def assert_balanced(self, room):
        row = room.physical.rows[-1]
        self.assertAlmostEqual(sum(row['meters_mwh'].values()), 0., places=7)
        self.assertLessEqual(row['max_residual_mw'], 1e-6)
        ledger = room.interval_ledger[-1]
        self.assertAlmostEqual(ledger['sum_contract_mwh'], 0., places=7)
        self.assertAlmostEqual(ledger['sum_contract_cash_yuan'], 0., places=7)
        self.assertAlmostEqual(ledger['account_cash_yuan'] + ledger['clearing_pool_cash_yuan'], 0., places=6)

    def test_baseline_balances_physical_energy_and_cash(self):
        self.assert_balanced(self.rooms['normal'])

    def test_surplus_contrast_changes_industrial_demand_without_duplicate_meters(self):
        normal, surplus = self.rooms['normal'], self.rooms['light_load']
        self.assert_balanced(surplus)
        self.assertLess(sum(surplus.physical.rows[-1]['requested_mw'].values()),
                        sum(normal.physical.rows[-1]['requested_mw'].values()))
        self.assertNotIn('vpp_001', surplus.physical.rows[-1]['meters_mwh'])

    def test_scarcity_outage_reduces_available_supply_with_explicit_shortage(self):
        # Same disclosed stress inputs on both sides: keep thermal online before
        # the outage. An unconstrained surplus baseline would shut it down first.
        controls = {'load_factor': 3, 'hydro_inflow': .3, 'solar_resource': .3,
                    'wind_resource': .3, 'import_capacity_factor': 0}
        normal, tight = (tiny_room(physical_options={'scenario': k}, scenario_controls=controls)
                         for k in ('normal', 'tight'))
        normal.start(); tight.start()
        normal.advance_tick(); tight.advance_tick()
        self.assert_balanced(tight)
        self.assertEqual(tight.physical.rows[-1]['generation_bounds']['gen_thermal_001'][1], 0.)
        self.assertGreater(normal.physical.rows[-1]['generation_bounds']['gen_thermal_001'][1], 0.)
        self.assertGreater(sum(tight.physical.rows[-1]['unserved_mw'].values()),
                           sum(normal.physical.rows[-1]['unserved_mw'].values()))

    def test_forecast_error_does_not_retroactively_publish_the_future_actual(self):
        normal, cloudy = (deepcopy(self.rooms[k]) for k in ('normal', 'cloudy'))
        vintage = deepcopy(cloudy.physical.forecast(4))
        self.assertEqual(vintage, normal.physical.forecast(4))
        normal.advance_tick(); cloudy.advance_tick()
        self.assert_balanced(cloudy)
        self.assertAlmostEqual(cloudy.physical.rows[-1]['generation_bounds']['gen_solar_001'][1],
                               normal.physical.rows[-1]['generation_bounds']['gen_solar_001'][1] * .25)
        self.assertEqual(vintage['issued_step'], 40)
        self.assertTrue(all(event['published_step'] > 40 for event in cloudy.physical.events))

    def test_storage_response_conserves_energy_after_losses(self):
        room = deepcopy(self.rooms['normal'])
        room.set_battery_plan('vpp_001', 1.)
        room.advance_tick()
        self.assert_balanced(room)
        row = room.physical.rows[-1]
        storage = row['storage']['vpp_001']
        self.assertGreater(storage['charge_mwh'], 0.)
        self.assertEqual(storage['discharge_mwh'], 0.)
        self.assertAlmostEqual(storage['after_mwh'] - storage['before_mwh'],
                               storage['charge_mwh'] * storage['efficiency'])
        self.assertAlmostEqual(row['meters_mwh']['battery:vpp_001'], storage['charge_mwh'])


if __name__ == '__main__':
    unittest.main()
