"""Export cutoffs and response failures against isolated synthetic business state."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from datetime import date
from http.server import ThreadingHTTPServer
from io import BytesIO, StringIO
import json
from pathlib import Path
from threading import Event, Thread
from time import monotonic
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from zipfile import ZipFile

from arena import server as api
from arena.decision_data import new_record
from tests.unified_fixture import WorldAPITestCase


def read_bundle(buffer):
    with ZipFile(BytesIO(buffer.getvalue())) as archive:
        return {name: json.loads(archive.read(name)) if name.endswith('.json') else
                [json.loads(line) for line in archive.read(name).splitlines()]
                for name in archive.namelist()}


class ExportSnapshotTests(WorldAPITestCase):
    def setUp(self):
        super().setUp()
        _, self.room = self.create_room()
        self.assertEqual(self.start()[0], 200)

    def decision(self, identifier):
        record = new_record(self.rid, 'load_cement_002', 'human', 'production-plan',
                            {'point': 40}, {'mode': 'normal'}, {'accepted': True})
        record['id'] = identifier
        return record

    def test_pending_deduplication_cutoffs_annotations_summary_and_paging(self):
        store = api.decision_store()
        first, pending = self.decision('indexed-first'), self.decision('committed-pending')
        store.append([first])
        annotation = store.annotate(self.rid, first['id'], 'decision_quality', 'sound',
                                    'synthetic-reviewer', 'before capture')
        self.room.pending_decisions = [deepcopy(first), pending]
        with patch.object(type(store), 'append', side_effect=OSError('synthetic index failure')):
            api.save_room(self.rid, self.room)
        capture = api.capture_training_export(self.rid, self.room)
        # Retry the deferred append after capture, then append a new business
        # decision and an annotation that supersedes the captured annotation.
        store.append([pending, self.decision('after-capture')])
        store.annotate(self.rid, first['id'], 'decision_quality', 'poor',
                       'synthetic-reviewer', 'after capture', supersedes_id=annotation)
        self.room.pending_decisions.clear()
        with store._connect() as connection:
            # recorded_at is intentionally not a submission-order boundary.
            connection.execute("UPDATE decisions SET recorded_at='1900-01-01' WHERE id='after-capture'")
        exported = api.training_export(self.rid, capture)
        rows = exported['decisions']
        self.assertEqual([row['id'] for row in rows][-2:], [first['id'], pending['id']])
        self.assertNotIn('after-capture', [row['id'] for row in rows])
        self.assertEqual(sum(row['id'] == first['id'] for row in rows), 1)
        self.assertEqual(rows[-1]['index_source'], 'committed_pending')
        self.assertEqual([row['id'] for row in exported['expert_annotations']], [annotation])
        self.assertEqual(capture.summary()['total'], len(rows))
        self.assertEqual(capture.summary()['expert_annotations'], 1)
        self.assertEqual(list(store.iter_decisions(self.rid, rowid_cutoff=capture.boundary['decision_rowid'], page_size=1)),
                         rows[:-1])
        output = BytesIO()
        api.write_training_archive(self.rid, capture, output)
        archive = read_bundle(output)
        self.assertEqual(archive['decisions.jsonl'], rows)
        self.assertEqual(archive['expert_annotations.jsonl'], exported['expert_annotations'])
        self.assertEqual(archive['subject_analysis.jsonl'], exported['subject_analysis'])

    def test_projection_detaches_nested_economic_state_and_never_reads_auth(self):
        class GuardRoom(type(self.room)):
            def __getattribute__(self, name):
                if name in {'host_digest', 'invite_digest', 'additional_host_digests', 'observed_snapshots'}:
                    raise AssertionError('export read authentication/session state')
                return super().__getattribute__(name)
        class GuardSeat:
            def __init__(self, seat):
                self.id, self.name, self.kind, self.size = seat.id, seat.name, seat.kind, seat.size
            def __getattribute__(self, name):
                if name in {'token_digest', 'human_name', 'is_human'}:
                    raise AssertionError('export read seat authentication state')
                return object.__getattribute__(self, name)
        self.room.__class__ = GuardRoom
        self.room.seats = {key: GuardSeat(seat) for key, seat in self.room.seats.items()}
        capture = api.capture_training_export(self.rid, self.room)
        before = api.training_export(self.rid, capture)
        self.room.commands[0]['seat_id'] = 'changed-live'
        with self.assertRaises(TypeError):
            self.room.physical.rows[0]['meters_mwh']['load_cement_002'] = 12345
        self.room.physical.rows[0] = {'meters_mwh': {'load_cement_002': 12345}}
        self.room.finalized_months['2099-01'] = {'as_of_trade_count': 7}
        self.room.public_spot[next(iter(self.room.public_spot))][0] = 99
        after = api.training_export(self.rid, capture)
        before['manifest'].pop('exported_at')
        after['manifest'].pop('exported_at')
        self.assertEqual(before, after)
        self.assertFalse({'host_digest', 'invite_digest', 'observed_snapshots'} & capture.room.__dict__.keys())

    def test_existing_order_and_financial_prefix_remain_at_capture_after_real_commit(self):
        seat = 'load_cement_002'
        delivery = self.room.start_day.replace(day=30)
        api._clock_candidate(self.room, self.rid,
            lambda room: room.submit(seat, 'buy', delivery, 0, .08, .001),
            freeze_on_operation_error=False)
        capture = api.capture_training_export(self.rid, self.room)
        before = api.training_export(self.rid, capture)
        def mutate(room):
            room.cancel(seat, 1)
            room.advance_day()
        api._clock_candidate(self.room, self.rid, mutate, freeze_on_operation_error=False)
        after = api.training_export(self.rid, capture)
        for value in (before, after):
            value['manifest'].pop('exported_at')
        self.assertEqual(before, after)
        self.assertEqual(after['posthoc_order_outcomes']['1']['status'], 'open')
        self.assertEqual(self.room.market.orders[1].status, 'cancelled')
        self.assertGreater(len(self.room.physical.rows), capture.boundary['physical_rows'])
        self.assertEqual(api.load_room(self.rid).physical.rows, self.room.physical.rows)
        self.assertEqual(api.load_room(self.rid).settlements, self.room.settlements)


class ExportTransportHTTPTests(WorldAPITestCase):
    def setUp(self):
        super().setUp()
        _, self.room = self.create_room()
        self.assertEqual(self.start()[0], 200)
        self.logs = StringIO()
        self.server = ThreadingHTTPServer(('127.0.0.1', 0), api.ArenaHandler)
        self.thread = Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base = 'http://127.0.0.1:' + str(self.server.server_port)
        self.admin_token = self.request('/api/manage/login', {'username': 'admin', 'password': 'test-password-123'})[1]['token']
        self.member_token = self.request('/api/manage/login', {'username': 'alice', 'password': 'test-password-123'})[1]['token']
        self.terminal = self.request('/api/manage/overview?room_id=' + self.rid, token=self.member_token)[1]['room_session']['token']

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()
        super().tearDown()

    def request(self, path, body=None, token=None, *, raw=False):
        headers = {'Content-Type': 'application/json'}
        if token:
            headers['Authorization'] = 'Bearer ' + token
        req = Request(self.base + path, data=json.dumps(body).encode() if body is not None else None, headers=headers)
        try:
            response = urlopen(req, timeout=10)
        except HTTPError as error:
            response = error
        with response:
            data = response.read()
            return response.status, data if raw else json.loads(data)

    def order(self, period=0):
        return dict(side='buy', delivery_day='2026-10-30', period=period, price=.08, quantity_mwh=.001)

    def test_slow_zip_allows_reads_and_exactly_once_trade_before_completion(self):
        entered, release = Event(), Event()
        original = api.write_training_archive
        captured = []
        def slow(rid, snapshot, output):
            captured.append(snapshot)
            entered.set()
            self.assertTrue(release.wait(8))
            original(rid, snapshot, output)
        with patch.object(api, 'write_training_archive', slow), ThreadPoolExecutor(2) as pool:
            download = pool.submit(self.request, '/api/manage/decision-archive?room_id=' + self.rid,
                                   token=self.admin_token, raw=True)
            self.assertTrue(entered.wait(5))
            started = monotonic()
            for view in ('trade', 'public', 'enterprise'):
                self.assertEqual(self.request(f'/api/world/rooms/{self.rid}?view={view}', token=self.member_token)[0], 200)
            status, _ = self.request(f'/api/rooms/{self.rid}/orders', self.order(), self.terminal)
            self.assertEqual(status, 200)
            self.assertLess(monotonic() - started, 4)
            self.assertFalse(download.done())
            self.assertEqual(self.room.market.actions_used('load_cement_002'), 1)
            release.set()
            status, data = download.result(timeout=10)
        archive = read_bundle(BytesIO(data))
        self.assertEqual(status, 200)
        self.assertEqual(archive['manifest.json']['capture_boundary']['commands'], len(archive['commands.jsonl']))
        self.assertFalse(any(row['type'] == 'submit' for row in archive['commands.jsonl']))
        self.assertFalse(any(row['kind'] == 'orders' for row in archive['decisions.jsonl']))
        self.assertEqual(len(self.room.market.orders), 1)
        replay = api.load_room(self.rid)
        self.assertEqual(replay.commands, self.room.commands)
        self.assertEqual(replay.market._actions, self.room.market._actions)

    def test_committed_response_header_and_body_disconnect_never_sends_second_response(self):
        original_headers = api.ArenaHandler.end_headers
        original_write = api.ArenaHandler._write
        original_response = api.ArenaHandler.send_response
        for stage in ('headers', 'body'):
            attempted = []
            def response(handler, status, message=None):
                if handler.path.endswith('/orders'):
                    attempted.append(status)
                return original_response(handler, status, message)
            def fail_write(_):
                raise BrokenPipeError('synthetic disconnected client')
            def headers(handler):
                if stage == 'headers' and handler.path.endswith('/orders'):
                    with patch.object(handler.wfile, 'write', fail_write):
                        return original_headers(handler)
                return original_headers(handler)
            def body(handler, data):
                if stage == 'body' and handler.path.endswith('/orders'):
                    with patch.object(handler.wfile, 'write', fail_write):
                        return original_write(handler, data)
                return original_write(handler, data)
            with patch.object(api.ArenaHandler, 'send_response', response), \
                 patch.object(api.ArenaHandler, 'end_headers', headers), \
                 patch.object(api.ArenaHandler, '_write', body), patch('sys.stdout', self.logs):
                with self.assertRaises(Exception):
                    self.request(f'/api/rooms/{self.rid}/orders', self.order(0 if stage == 'headers' else 1), self.terminal)
            self.assertEqual(attempted, [200])
            expected = 1 if stage == 'headers' else 2
            self.assertEqual(len(self.room.market.orders), expected)
            self.assertEqual(self.room.market.actions_used('load_cement_002'), expected)
            self.assertEqual(self.request(f'/api/rooms/{self.rid}', token=self.terminal)[0], 200)
            replay = api.load_room(self.rid)
            self.assertEqual(replay.market.orders, self.room.market.orders)
            self.assertEqual(replay.commands, self.room.commands)
            self.assertIsNone(self.room.clock.error)
        self.assertIn('response transport interrupted: BrokenPipeError', self.logs.getvalue())
        self.assertNotIn('clock_commit_failed', self.logs.getvalue())

    def test_actual_atomic_replace_failure_does_not_publish_or_charge(self):
        before = deepcopy((self.room.commands, self.room.market.orders, self.room.market._actions))
        original = Path.replace
        def fail_replace(path, target):
            if path.name == self.rid + '.tmp':
                raise PermissionError('synthetic durable replace denied')
            return original(path, target)
        with patch.object(Path, 'replace', fail_replace), patch('sys.stdout', self.logs):
            status, payload = self.request(f'/api/rooms/{self.rid}/orders', self.order(), self.terminal)
        self.assertEqual(status, 503)
        self.assertEqual(payload['code'], 'clock_commit_failed')
        self.assertEqual((self.room.commands, self.room.market.orders, self.room.market._actions), before)
        self.assertFalse(self.room.clock.running)
        self.assertEqual(self.room.clock.error, 'PermissionError')
        self.assertEqual(api.load_room(self.rid).market.orders, {})
        self.assertIn('room commit failed: PermissionError', self.logs.getvalue())

    def test_world_plan_commit_survives_body_disconnect_without_false_save_failure(self):
        path = f'/api/world/rooms/{self.rid}/plan?view=enterprise'
        view = self.request(f'/api/world/rooms/{self.rid}?view=enterprise', token=self.member_token)[1]
        original = api.ArenaHandler._write
        responses = []
        original_response = api.ArenaHandler.send_response
        def response(handler, status, message=None):
            if handler.path == path:
                responses.append(status)
            return original_response(handler, status, message)
        def write(handler, data):
            if handler.path == path:
                def disconnected(_):
                    raise ConnectionAbortedError('synthetic plan disconnect')
                with patch.object(handler.wfile, 'write', disconnected):
                    return original(handler, data)
            return original(handler, data)
        with patch.object(api.ArenaHandler, '_write', write), patch.object(api.ArenaHandler, 'send_response', response), patch('sys.stdout', self.logs):
            with self.assertRaises(Exception):
                self.request(path, {'revision': view['room']['revision'], 'delivery_day': '2026-10-30',
                                    'mode': 'avoid_peak'}, self.member_token)
        self.assertEqual(responses, [200])
        commands = [row for row in self.room.commands if row['type'] == 'production_plan']
        self.assertEqual(len(commands), 1)
        self.assertEqual(self.room.production['load_cement_002'].plans[date(2026, 10, 30)], 'avoid_peak')
        replay = api.load_room(self.rid)
        self.assertEqual(replay.production['load_cement_002'].plans, self.room.production['load_cement_002'].plans)
        self.assertEqual(replay.commands, self.room.commands)
        self.assertIsNone(self.room.clock.error)
        self.assertEqual(self.request(f'/api/world/rooms/{self.rid}?view=enterprise', token=self.member_token)[0], 200)
        self.assertIn('response transport interrupted: ConnectionAbortedError', self.logs.getvalue())
        self.assertNotIn('commit failed', self.logs.getvalue())

    def test_slow_post_transport_releases_room_lock_before_network_write(self):
        entered, release = Event(), Event()
        original = api.ArenaHandler._write
        def slow(handler, data):
            if handler.path.endswith('/orders'):
                entered.set()
                self.assertTrue(release.wait(8))
            return original(handler, data)
        with patch.object(api.ArenaHandler, '_write', slow), ThreadPoolExecutor(2) as pool:
            submit = pool.submit(self.request, f'/api/rooms/{self.rid}/orders', self.order(), self.terminal)
            self.assertTrue(entered.wait(5))
            self.assertEqual(self.request(f'/api/world/rooms/{self.rid}?view=trade', token=self.member_token)[0], 200)
            self.assertFalse(submit.done())
            self.assertEqual(self.room.market.actions_used('load_cement_002'), 1)
            release.set()
            self.assertEqual(submit.result(timeout=5)[0], 200)

    def test_two_exports_and_disconnected_zip_allow_independent_read_and_order(self):
        entered, release = Event(), Event()
        original = api.ArenaHandler._write
        attempts = []
        def slow_disconnected(handler, data):
            if 'decision-archive' in handler.path:
                attempts.append(handler)
                if len(attempts) == 2:
                    entered.set()
                self.assertTrue(release.wait(8))
                def disconnected(_):
                    raise ConnectionResetError('synthetic ZIP disconnect')
                with patch.object(handler.wfile, 'write', disconnected):
                    return original(handler, data)
            return original(handler, data)
        with patch.object(api.ArenaHandler, '_write', slow_disconnected), patch('sys.stdout', self.logs), ThreadPoolExecutor(3) as pool:
            downloads = [pool.submit(self.request, '/api/manage/decision-archive?room_id=' + self.rid,
                                     token=self.admin_token, raw=True) for _ in range(2)]
            self.assertTrue(entered.wait(5))
            self.assertEqual(self.request(f'/api/world/rooms/{self.rid}?view=public', token=self.member_token)[0], 200)
            self.assertEqual(self.request(f'/api/rooms/{self.rid}/orders', self.order(), self.terminal)[0], 200)
            self.assertEqual(self.room.market.actions_used('load_cement_002'), 1)
            self.assertTrue(all(not future.done() for future in downloads))
            release.set()
            for future in downloads:
                with self.assertRaises(Exception):
                    future.result(timeout=5)
        self.assertEqual(len(attempts), 2)
        self.assertEqual(self.logs.getvalue().count('response transport interrupted: ConnectionResetError'), 2)


if __name__ == '__main__':
    unittest.main()
