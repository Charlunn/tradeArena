"""Own-inventory planning must not create energy for an enterprise hedge."""
from copy import deepcopy
from datetime import timedelta
import unittest
from unittest.mock import patch
from tempfile import TemporaryDirectory
from pathlib import Path

from tests.test_shared_physical import tiny_room


class StoragePlanningTests(unittest.TestCase):
    def fixture(self, stored, power):
        room = tiny_room()
        battery = room.physical.batteries['vpp_001']
        battery['stored_mwh'] = stored
        room.physical.set_battery_plan('vpp_001', power)
        return room, battery

    def contribution(self, room, day, hour):
        return room.planned_meter_hourly('vpp_001', day, hour) - room._forecast('vpp_001', day, hour)

    def test_empty_battery_cannot_offer_energy_to_a_future_hedge(self):
        room, _ = self.fixture(0., -1.)
        self.assertEqual(self.contribution(room, room.start_day + timedelta(days=2), 12), 0.)

    def test_full_battery_does_not_invent_future_charging_demand(self):
        room = tiny_room()
        battery = room.physical.batteries['vpp_001']
        battery['stored_mwh'] = battery['capacity_mwh']
        room.physical.set_battery_plan('vpp_001', 1.)
        self.assertEqual(self.contribution(room, room.start_day + timedelta(days=2), 12), 0.)

    def test_discharge_forecast_respects_energy_and_efficiency(self):
        room, battery = self.fixture(.5, -1.)
        self.assertAlmostEqual(self.contribution(room, room.start_day, 0), -.5 * battery['efficiency'])
        self.assertAlmostEqual(sum(self.contribution(room, room.start_day, h) for h in range(24)), -.45)

    def test_charge_forecast_respects_headroom_and_efficiency(self):
        room, battery = self.fixture(0., 1.)
        battery['stored_mwh'] = battery['capacity_mwh'] - .45
        self.assertAlmostEqual(self.contribution(room, room.start_day, 0), .5)
        self.assertAlmostEqual(sum(self.contribution(room, room.start_day, h) for h in range(24)), .5)

    def test_projected_lead_consumes_energy_before_the_delivery_hour(self):
        room, _ = self.fixture(1.5, -1.)
        self.assertAlmostEqual(self.contribution(room, room.start_day, 0), -1.)
        self.assertAlmostEqual(self.contribution(room, room.start_day, 1), -.35)
        self.assertAlmostEqual(self.contribution(room, room.start_day, 2), 0.)

    def test_partial_current_hour_uses_only_uncommitted_quarters(self):
        room, _ = self.fixture(2., -1.)
        room.physical.step = 2
        self.assertAlmostEqual(self.contribution(room, room.start_day, 0), -.5)
        self.assertAlmostEqual(self.contribution(room, room.start_day - timedelta(days=1), 23), 0.)

    def test_projection_uses_no_future_dispatch_or_weather_and_mutates_nothing(self):
        room, _ = self.fixture(1., -1.)
        before = deepcopy((room.physical.batteries, room.physical.battery_plans,
                           room.physical.rows, room.commands))
        with patch.object(room.physical, 'propose', side_effect=AssertionError('future actual dispatch')):
            with patch.object(room.physical, '_rng', side_effect=AssertionError('future random draw')):
                self.assertAlmostEqual(self.contribution(room, room.start_day, 0), -.9)
        self.assertEqual(before, (room.physical.batteries, room.physical.battery_plans,
                                  room.physical.rows, room.commands))

    def test_inventory_bounded_exposure_reaches_fill_delivery_settlement_and_replay(self):
        from arena.npc_controller import _declaration
        from arena.npc_schedule import profile_for_room
        from arena.server import save_room, load_room
        from arena.management import Management
        from scripts.benchmark_room_restore import record_digest
        room = tiny_room(horizon_days=1)
        room.start()
        room.set_battery_plan('vpp_001', -1.)
        day = room.start_day + timedelta(days=2)
        assessment = {}
        proposal = _declaration(room, 'vpp_001', day, 12,
                                profile_for_room(room, 'vpp_001'), 10, assessment=assessment)
        self.assertIsNotNone(proposal)
        self.assertEqual(proposal['side'], 'buy')  # Held discharge is exhausted before D+2.
        before = deepcopy(room.physical.rows)
        room.submit('gen_hydro_001', 'sell', day, 12, .08, proposal['quantity_mwh'])
        room.submit('vpp_001', proposal['side'], proposal['delivery_day'],
                    proposal['period'], proposal['price'], proposal['quantity_mwh'])
        self.assertEqual(len(room.market.trades), 1)
        self.assertEqual(before, room.physical.rows)  # A contract cannot create energy.
        self.assertLess(abs(room.planned_meter_hourly('vpp_001', day, 12) - room._position('vpp_001', day, 12)), .001)
        while not room.finished:
            room.advance_day()
        delivery = list(room.physical.day_rows(day))
        self.assertEqual(len(delivery), 96)
        self.assertTrue(all(row['storage']['vpp_001']['discharge_mwh'] == 0 for row in delivery))
        bill = room.settlements['vpp_001'][-1]
        self.assertAlmostEqual(bill.actual_load_mwh, sum(room.physical.account_meter(row, room.participants['vpp_001']) for row in delivery), places=3)
        with TemporaryDirectory(prefix='storage-plan-') as temporary:
            directory = Path(temporary)
            save_room('storage00001', room, directory=directory)
            restored = load_room('storage00001', directory=directory,
                                 management=Management(directory / 'management.json'))
            self.assertEqual(record_digest(restored), record_digest(room))


if __name__ == '__main__':
    unittest.main()
