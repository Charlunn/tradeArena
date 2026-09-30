"""Regression tests for authorization, numeric evidence and physical accounting."""
from datetime import date
from http.server import ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from urllib.request import Request, urlopen
from urllib.error import HTTPError
import json
import unittest

from arena import server as api
from arena.management import Management
from arena.room import TrainingRoom, token_hash
from arena.config import load_rules_for_date
from arena.decision_data import DecisionStore, new_record


class IntegrityTests(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.previous = api.MANAGEMENT, api.ROOM_DATA, api.ROOMS
        api.MANAGEMENT = Management(Path(self.tmp.name) / 'management.json')
        api.ROOM_DATA = Path(self.tmp.name) / 'rooms'
        api.ROOMS = {}
        self.server = ThreadingHTTPServer(('127.0.0.1', 0), api.ArenaHandler)
        self.thread = Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base = f'http://127.0.0.1:{self.server.server_port}'

    def tearDown(self):
        self.server.shutdown(); self.server.server_close(); self.thread.join()
        api.MANAGEMENT, api.ROOM_DATA, api.ROOMS = self.previous
        self.tmp.cleanup()

    def call(self, path, body=None, token=None):
        headers = {'Content-Type': 'application/json'}
        if token:
            headers['Authorization'] = 'Bearer ' + token
        data = json.dumps(body).encode() if body is not None else None
        try:
            with urlopen(Request(self.base + path, data=data, headers=headers)) as response:
                return response.status, json.load(response)
        except HTTPError as error:
            with error:
                return error.code, json.load(error)

    def test_public_null_invite_and_nonfinite_json_rejected(self):
        day = date(2026, 10, 28)
        room = TrainingRoom(load_rules_for_date(day), day, 13, token_hash('host'), token_hash('INVITE42'))
        room_id = 'safetytest01'
        api.ROOMS[room_id] = room
        for code in [None, '', True, 12]:
            status, _ = self.call(f'/api/rooms/{room_id}/join',
                                 {'invite_code': code, 'seat_id': 'load_cement_002', 'name': 'test'})
            self.assertEqual(status, 400)
        self.assertFalse(room.seats['load_cement_002'].is_human)
        for value in [float('inf'), float('-inf'), float('nan')]:
            status, _ = self.call(f'/api/rooms/{room_id}/orders', {'price': value})
            self.assertEqual(status, 400)
        for value in [True, 1.9, '1']:
            with self.assertRaises(ValueError):
                api.strict_int(value)

    def test_disabled_admin_cannot_read_previous_room_after_restart(self):
        _, root = self.call('/api/manage/bootstrap', {'username': 'rootadmin', 'password': 'root-pass-123', 'name': 'root'})
        root_token = root['token']
        self.call('/api/manage/administrator', {'username': 'operator', 'password': 'admin-pass-123', 'name': 'operator'}, root_token)
        _, operator = self.call('/api/manage/login', {'username': 'operator', 'password': 'admin-pass-123'})
        _, created = self.call('/api/manage/room', {'start_day': '2026-10-28', 'seed': 13}, root_token)
        room_id = created['room']['id']
        _, overview = self.call('/api/manage/overview', token=operator['token'])
        old_token = overview['room_session']['token']
        self.assertEqual(self.call(f'/api/rooms/{room_id}/export', token=old_token)[0], 200)
        api.ROOMS[room_id].finished = True
        self.call('/api/manage/room', {'start_day': '2026-10-28', 'seed': 14}, root_token)
        self.call('/api/manage/account-status', {'username': 'operator', 'enabled': False}, root_token)
        for restart in [False, True]:
            if restart:
                api.ROOMS.clear()
            self.assertEqual(self.call(f'/api/rooms/{room_id}/export', token=old_token)[0], 403)
        self.assertEqual(self.call(f'/api/rooms/{room_id}/join',
                         {'invite_code': None, 'seat_id': 'load_cement_002', 'name': 'x'})[0], 403)

    def test_invalid_decision_evidence_remains_exportable(self):
        store = DecisionStore(Path(self.tmp.name) / 'decisions.sqlite3')
        record = new_record('r', 's', 'human', 'orders', {}, {'price': float('inf')}, {'accepted': False})
        store.append([record])
        result = store.decisions('r')[0]
        self.assertEqual(result['intent']['price'], {'invalid_number': 'inf'})
        json.dumps(result, allow_nan=False)
        # Old records are read safely without modifying their source evidence.
        with store._connect() as connection:
            connection.execute('UPDATE decisions SET intent_json=?', ('{"price":Infinity}',))
        json.dumps(store.decisions('r'), allow_nan=False)


if __name__ == '__main__':
    unittest.main()

class GridConservationTests(unittest.TestCase):
    def test_no_phantom_power_and_randomized_nodal_balance(self):
        from arena.grid import clear_grid
        from random import Random
        zero = dict(west=0., central=0., east=0.)
        result = clear_grid(zero, dict(west=10., central=0., east=10.), 10, 10, 0)
        self.assertEqual(result.unserved_by_zone_mw, dict(west=10., central=0., east=10.))
        rng = Random(37)
        for _ in range(300):
            generation = {zone: rng.random() * 50 for zone in zero}
            demand = {zone: rng.random() * 50 for zone in zero}
            caps = [rng.random() * 20 for _ in range(3)]
            state = clear_grid(generation, demand, *caps)
            incoming = dict(west=-state.west_to_central_mw,
                            east=-state.east_to_central_mw,
                            central=state.west_to_central_mw + state.east_to_central_mw + state.imports_mw)
            for zone in zero:
                self.assertAlmostEqual(generation[zone] + incoming[zone],
                    demand[zone] - state.unserved_by_zone_mw[zone] + state.surplus_by_zone_mw[zone], places=8)
                self.assertGreaterEqual(state.unserved_by_zone_mw[zone], 0)
                self.assertLessEqual(state.unserved_by_zone_mw[zone], demand[zone] + 1e-8)
            self.assertLessEqual(abs(state.west_to_central_mw), caps[0] + 1e-8)
            self.assertLessEqual(abs(state.east_to_central_mw), caps[1] + 1e-8)
            self.assertLessEqual(state.imports_mw, caps[2] + 1e-8)

    def test_stranded_generation_can_require_imports_even_with_total_surplus(self):
        from arena.grid import clear_grid
        state = clear_grid(dict(west=100, central=0, east=0), dict(west=0, central=10, east=0), 0, 0, 10)
        self.assertEqual(state.imports_mw, 10)
        self.assertEqual(state.unmet_balance_mw, 0)
        self.assertEqual(state.surplus_by_zone_mw['west'], 100)

class PhysicalStateTests(unittest.TestCase):
    def test_dispatch_carries_state_and_scales_hydro(self):
        from arena.generation import dispatch_day, fleet_config
        from copy import deepcopy
        config = fleet_config()
        first = dispatch_day([30.] * 96, .5, .5, .8, config=config)
        carried = dispatch_day([30.], .5, .5, .8, config=config, initial_state=first[-1])
        fresh = dispatch_day([30.], .5, .5, .8, config=config)
        self.assertGreater(carried[0]['thermal_run_points'], fresh[0]['thermal_run_points'])
        self.assertLessEqual(abs(carried[0]['thermal_mw'] - first[-1]['thermal_mw']), config['thermal']['ramp_mw_per_point'])
        scaled = deepcopy(config)
        for values in scaled.values():
            if not isinstance(values, dict):
                continue
            for key in values:
                if key.endswith('_mw') or key.endswith('_mwh') or key == 'ramp_mw_per_point':
                    values[key] *= 20
        large = dispatch_day([600.] * 96, .5, .5, .8, config=scaled)
        self.assertAlmostEqual(sum(x['hydro_mw'] for x in large), 20 * sum(x['hydro_mw'] for x in first), places=2)

    def test_generator_forecast_does_not_read_actual_or_grid(self):
        from unittest.mock import patch
        day = date(2026, 10, 28)
        room = TrainingRoom(load_rules_for_date(day), day, 13, token_hash('host'), token_hash('invite'))
        with patch.object(room.scenario, 'grid_at', side_effect=AssertionError('future actual read')), \
             patch.object(room.scenario, '_weather', side_effect=AssertionError('future weather read')):
            forecast = room._forecast('gen_solar_001', date(2026, 10, 30), 12)
        self.assertGreater(forecast, 0)

    def test_physical_cache_invalidates_downstream_days(self):
        from arena.game import SyntheticScenario
        day = date(2026, 10, 28)
        scenario = SyntheticScenario(13, load_rules_for_date(day), network_enabled=True, start_day=day)
        target = date(2026, 10, 30)
        before = scenario.prices(target)
        self.assertEqual(len(scenario._dispatch_end), 3)
        scenario.invalidate(date(2026, 10, 29))
        self.assertEqual(list(scenario._dispatch_end), [day])
        self.assertEqual(before, scenario.prices(target))
