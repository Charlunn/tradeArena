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
        room = TrainingRoom(load_rules_for_date(day), day, 13, token_hash('host'), token_hash('INVITE'))
        from copy import deepcopy
        before_state=deepcopy(room.physical.generator_state)
        before_rows=deepcopy(room.physical.rows)
        # Guard the current authority's realized dispatch and stochastic streams,
        # in addition to the compatibility reads used by the original terminal.
        with patch.object(room.scenario,'grid_at',side_effect=AssertionError('future actual read')), \
             patch.object(room.scenario,'prices',side_effect=AssertionError('future price read')), \
             patch.object(room.physical,'propose',side_effect=AssertionError('future dispatch read')), \
             patch.object(room.physical,'_rng',side_effect=AssertionError('future weather draw')):
            forecasts={kind:room._forecast('gen_'+kind+'_001',date(2026,10,30),12)
                       for kind in ('solar','wind','hydro','thermal')}
        self.assertTrue(all(value>0 for value in forecasts.values()))
        self.assertEqual(room.physical.step,0)
        self.assertEqual(room.physical.generator_state,before_state)
        self.assertEqual(room.physical.rows,before_rows)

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
    def test_shutdown_ramp_does_not_count_as_off_time(self):
        from arena.generation import dispatch_day, fleet_config
        config = fleet_config()
        rows = dispatch_day([30.] * 20 + [0.] * 5, 0., 0., 0., config=config)
        tail = rows[20:]
        self.assertTrue(any(row['thermal_shutting_down'] for row in tail))
        for row in tail:
            if row['thermal_mw'] > 0:
                self.assertTrue(row['thermal_on'])
                self.assertEqual(row['thermal_down_points'], 0)


class ObservationAndPolicyTests(unittest.TestCase):
    def make_room(self):
        day = date(2026, 10, 28)
        room = TrainingRoom(load_rules_for_date(day), day, 13, token_hash('host'), token_hash('INVITE'))
        room.join('invite', 'load_cement_002', 'one', token_hash('one'))
        room.join('invite', 'gen_thermal_001', 'two', token_hash('two'))
        return room

    def test_opening_has_no_hidden_ai_priority_and_no_two_round_limit(self):
        room = self.make_room()
        room.start()
        self.assertEqual(room.current_point, 40)
        self.assertEqual(len(room.public_spot[room.trading_day.isoformat()]), 40)
        self.assertEqual(len(room.market.orders), 0)
        for _ in range(3):
            room.ai_round()
            with self.assertRaisesRegex(ValueError, 'advance the clock'):
                room.ai_round()
            room.advance_tick()
            if room.last_ai_point == room.current_point:
                room.advance_tick()
        self.assertGreaterEqual(room.ai_rounds_today, 3)

    def test_observation_version_is_seat_bound_and_references_original_payload(self):
        room = self.make_room(); room.start()
        snapshot = room.snapshot('one')
        original_book = list(snapshot['book'])
        room.ai_round()
        current = room.decision_observation('load_cement_002')
        observed = room.client_observation('load_cement_002', snapshot['observation_version'], current)
        self.assertEqual(observed['client_snapshot']['book'], original_book)
        self.assertEqual(observed['visibility'], 'client_referenced_server_snapshot')
        self.assertNotIn('client_snapshot', room.client_observation('gen_thermal_001', snapshot['observation_version'], current))
        self.assertNotIn('client_snapshot', room.client_observation('load_cement_002', 'expired', current))

    def test_policy_can_wait_cancel_and_submit_using_one_interface(self):
        from dataclasses import replace
        from arena.agents import AdaptiveAgent, Observation, VisibleOrder
        day = date(2026, 10, 28)
        obs = Observation(day, date(2026, 10, 30), 12, 0, 10, (), .2, 2, .08, .284)
        policy = AdaptiveAgent('buy')
        self.assertEqual(policy.decide(obs)[0].action, 'submit')
        self.assertEqual(policy.decide(replace(obs, actions_remaining=0))[0].action, 'wait')
        stale = replace(obs, book=(VisibleOrder(1, 'buy', .28, 1, True),))
        result = policy.decide(stale)[0]
        self.assertEqual((result.action, result.order_id), ('cancel', 1))

    def test_incompatible_replay_fails_without_overwriting_archive(self):
        from arena.engine_version import require_compatible, ENGINE_FINGERPRINT
        with self.assertRaisesRegex(ValueError, 'different engine'):
            require_compatible({'engine_fingerprint': 'old'})
        require_compatible({'engine_fingerprint': ENGINE_FINGERPRINT})

class ProcessLockTests(unittest.TestCase):
    def test_second_writer_is_rejected_and_lock_is_released(self):
        from arena.state_lock import StateDirectoryLock
        with TemporaryDirectory() as directory:
            with StateDirectoryLock(directory):
                with self.assertRaisesRegex(RuntimeError, 'already in use'):
                    with StateDirectoryLock(directory):
                        pass
            with StateDirectoryLock(directory):
                pass

class MeteringTests(unittest.TestCase):
    def test_discarded_generation_is_not_metered_as_sold_electricity(self):
        from arena.game import SyntheticScenario
        day = date(2026, 10, 28)
        scenario = SyntheticScenario(13, load_rules_for_date(day), {'west_central_capacity_mw': 0}, network_enabled=True, start_day=day)
        scenario.prices(day)
        for state in scenario._grid_cache[day]:
            metered = sum(state['metered_generation'][kind + '_mw'] for kind in ('solar','wind','hydro','thermal'))
            served = sum(state['demand_by_zone_mw'][zone] - state['unserved_by_zone_mw'][zone] for zone in ('west','central','east'))
            self.assertAlmostEqual(metered + state['imports_mw'], served, places=8)

class ConcurrentRequestTests(unittest.TestCase):
    setUp = IntegrityTests.setUp
    tearDown = IntegrityTests.tearDown
    call = IntegrityTests.call

    def test_parallel_orders_have_unique_ids_and_exact_action_charges(self):
        from concurrent.futures import ThreadPoolExecutor
        day = date(2026, 10, 28)
        room = TrainingRoom(load_rules_for_date(day), day, 13, token_hash('host'), token_hash('INVITE42'))
        token = 'synthetic-member-token-1234567890'
        room.join('INVITE42', 'load_cement_002', 'test', token_hash(token))
        room.start(); api.ROOMS['parallel0001'] = room
        body = {'side':'buy', 'delivery_day':'2026-10-30', 'period':0, 'price':.08, 'quantity_mwh':.001}
        with ThreadPoolExecutor(max_workers=5) as pool:
            results = list(pool.map(lambda _: self.call('/api/rooms/parallel0001/orders', body, token), range(5)))
        self.assertEqual([status for status, _ in results], [200] * 5)
        self.assertEqual(room.market.actions_used('load_cement_002'), 5)
        self.assertEqual(len(room.market.orders), 5)
        self.assertEqual(len({order.sequence for order in room.market.orders.values()}), 5)


class OriginalTerminalCommitTests(unittest.TestCase):
    setUp = IntegrityTests.setUp
    tearDown = IntegrityTests.tearDown
    call = IntegrityTests.call

    def test_failed_matched_order_keeps_book_actions_audit_and_archive_unchanged(self):
        from copy import deepcopy
        from unittest.mock import patch
        day = date(2026, 10, 28)
        room = TrainingRoom(load_rules_for_date(day), day, 73, token_hash('host'), token_hash('invite'),
                            physical_options={'npc_enabled': False})
        buyer = 'load_cement_002'
        seller = 'gen_hydro_001'
        token = 'synthetic-atomic-buyer-token-1234567890'
        room.assign_seat(buyer, 'Synthetic buyer', token_hash(token))
        room.start()
        room.submit(seller, 'sell', date(2026, 10, 30), 18, .2, .001)
        rid = 'atomicroom01'
        api.ROOMS[rid] = room
        api.save_room(rid, room)
        path = api.ROOM_DATA / (rid + '.json')
        original_disk = path.read_bytes()
        original_economics = deepcopy((room.market.events, room.market.orders, room.market.trades,
                                       room.market._actions, room.commands, room.pending_decisions))
        with patch.object(api, 'save_room', side_effect=OSError('isolated disk failure')):
            status, _ = self.call(f'/api/rooms/{rid}/orders',
                                 {'side': 'buy', 'delivery_day': '2026-10-30', 'period': 18,
                                  'price': .225, 'quantity_mwh': .001}, token)
        self.assertEqual(status, 503)
        self.assertEqual(original_economics, (room.market.events, room.market.orders, room.market.trades,
                                             room.market._actions, room.commands, room.pending_decisions))
        self.assertEqual(path.read_bytes(), original_disk)
        restored = api.load_room(rid)
        self.assertEqual(restored.market.events, room.market.events)
        self.assertEqual(restored.market.actions_used(buyer), 0)
        self.assertEqual(room.market.orders[1].remaining_mwh, .001)

    def test_failed_terminal_cancel_keeps_quote_and_action_charge_unchanged(self):
        from copy import deepcopy
        from unittest.mock import patch
        day = date(2026, 10, 28)
        room = TrainingRoom(load_rules_for_date(day), day, 73, token_hash('host'), token_hash('invite'),
                            physical_options={'npc_enabled': False})
        seller = 'gen_hydro_001'
        token = 'synthetic-atomic-seller-token-1234567890'
        room.assign_seat(seller, 'Synthetic seller', token_hash(token))
        room.start()
        room.submit(seller, 'sell', date(2026, 10, 30), 18, .2, .001)
        rid = 'atomicroom02'
        api.ROOMS[rid] = room
        api.save_room(rid, room)
        path = api.ROOM_DATA / (rid + '.json')
        original_disk = path.read_bytes()
        original_economics = deepcopy((room.market.events, room.market.orders, room.market._actions,
                                       room.commands, room.pending_decisions))
        with patch.object(api, 'save_room', side_effect=OSError('isolated disk failure')):
            status, _ = self.call(f'/api/rooms/{rid}/cancel', {'order_id': 1}, token)
        self.assertEqual(status, 503)
        self.assertEqual(original_economics, (room.market.events, room.market.orders, room.market._actions,
                                             room.commands, room.pending_decisions))
        self.assertEqual(path.read_bytes(), original_disk)
        self.assertEqual(room.market.orders[1].status, 'open')
        self.assertEqual(room.market.actions_used(seller), 1)


if __name__ == '__main__':
    unittest.main()
