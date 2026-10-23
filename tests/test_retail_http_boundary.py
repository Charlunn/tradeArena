"""Independent HTTP clients around a synthetic nonzero retail month close.

Progression uses cursor/revision conflict responses; trading uses durable intent
receipts. These are deliberately tested as different existing protocols.
"""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from datetime import date
from http.server import ThreadingHTTPServer
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Barrier, Event, Thread
import time
import unittest
from unittest.mock import patch
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from arena import server as api
from arena.management import Management
from arena.room import token_hash
from scripts.retail_adjustment_fixture import RETAILER, retail_room, sample
from scripts.check_retail_adjustments import verify_projection
from scripts.check_long_enterprise import digest, original_prefix
from arena.decision_data import DecisionStore

ROOT = Path(__file__).resolve().parents[1]
PASSWORD = 'fixture-password-123'


def snapshot(room, directory):
    """Full focused-room business state; no fixed33day/NPC fixture assumptions."""
    parts = {
        'commands': digest(room.commands), 'receipts': digest(room.request_receipts),
        'orders': digest(room.market.orders.values()), 'trades': digest(room.market.trades),
        'events': digest(room.market.events),
        'contracts': digest([room.contract_book.records, room.contract_book.manifest]),
        'physical': digest(room.physical.rows), 'ledger': digest(room.interval_ledger),
        'bills': digest([actor, bill] for actor in sorted(room.settlements) for bill in room.settlements[actor]),
        'adjustments': digest([actor, bill] for actor in sorted(room.settlement_adjustments) for bill in room.settlement_adjustments[actor]),
        'monthly': digest(room.monthly_adjustment_ledger),
        'configuration': digest([room.rules, room.roster, room.physical_options]),
        'inventory': digest([room.physical.generator_state, room.physical.production_state,
            room.physical.batteries, room.physical.battery_plans]),
        'plans': digest([{key: [model.plans, model.curtailments, model.recovery_targets]
            for key, model in room.production.items()}, room.generation_plans]),
        'published_information': digest([room.day_ahead_results, room.public_spot, room.physical.events]),
        'finality': digest([room.finalized_months, room.financial_finalized, room.clock_cursor()]),
        'retail': digest(verify_projection(room)),
    }
    records = list(DecisionStore(directory / 'decisions.sqlite3').iter_decisions(room.room_id))
    parts['audit'] = digest(records)
    return {'components': parts, 'audit_records': len(records)}


class RetailHttpBoundaryTests(unittest.TestCase):
    def request(self, action='', body=None, user='buyer'):
        path = action if action.startswith('/api/') else self.path + action
        start = time.monotonic()
        request = Request(self.base + path,
            data=json.dumps(body).encode() if body is not None else None,
            headers={'Content-Type': 'application/json',
                     **({'Authorization': 'Bearer ' + self.tokens[user]} if user in self.tokens else {})})
        try:
            with urlopen(request, timeout=90) as response:
                status, payload = response.status, json.load(response)
        except HTTPError as response:
            status, payload = response.code, json.load(response)
        self.requests.append({'path': path, 'user': user, 'intent': body,
            'status': status, 'seconds': time.monotonic() - start,
            'revision': payload.get('room', {}).get('revision'),
            'cursor': payload.get('room', {}).get('clock_cursor'),
            'receipt': payload.get('request_receipt'), 'error': payload.get('error'),
            'financial_snapshot_digest': digest([self.financial(payload)])
                if payload.get('own', {}).get('retail_statement') else None})
        return status, payload

    def race(self, calls):
        gate = Barrier(len(calls))
        def call(args):
            gate.wait(timeout=15)
            return self.request(*args)
        with ThreadPoolExecutor(max_workers=len(calls)) as pool:
            return list(pool.map(call, calls))

    def setUp(self):
        self.temp = TemporaryDirectory(prefix='retail-http-')
        self.root = Path(self.temp.name)
        self.old = api.MANAGEMENT, api.ROOM_DATA, api.ROOMS
        api.MANAGEMENT = Management(self.root / 'management.json')
        api.ROOM_DATA = self.root / 'rooms'
        api.ROOMS = {}
        self.tokens = {}; self.requests = []; self.process = None
        self.watch_reads, self.reader_arrived = Event(), Event()
        owner = self
        class ObservedHandler(api.ArenaHandler):
            def do_GET(handler):
                if owner.watch_reads.is_set() and 'view=enterprise' in handler.path:
                    owner.reader_arrived.set()
                return super().do_GET()
        self.http = ThreadingHTTPServer(('127.0.0.1', 0), ObservedHandler)
        self.thread = Thread(target=self.http.serve_forever, daemon=True)
        self.thread.start()
        self.base = 'http://127.0.0.1:' + str(self.http.server_port)

    def tearDown(self):
        if self.process is not None:
            self.process.terminate(); self.process.wait(timeout=20)
            self.log.close()
        self.http.shutdown(); self.http.server_close(); self.thread.join()
        api.MANAGEMENT, api.ROOM_DATA, api.ROOMS = self.old
        self.temp.cleanup()

    def prepare(self, mode):
        self.mode = mode; self.rid = 'retailhttp01'
        self.path = '/api/world/rooms/' + self.rid
        manager = api.MANAGEMENT; data = manager.read(); data['room_id'] = self.rid
        for user, role in [('organizer', 'super_admin'), ('buyer', 'member')]:
            manager.create_account(data, user, PASSWORD, user, role, 'assigned')
        room = retail_room(mode, end=date(2026, 11, 5))
        room.room_id = self.rid; room.managed = True; room.record_decisions = True
        room.host_digest = token_hash(manager.room_token(data, self.rid, 'organizer'))
        data['accounts']['buyer'].update(room_id=self.rid, seat_id=RETAILER)
        room.assign_seat(RETAILER, 'buyer', token_hash(manager.room_token(data, self.rid, 'buyer')))
        room.start(); sample(room)
        while room.trading_day < date(2026, 10, 29): room.advance_day()
        manager.save(data); api.save_room(self.rid, room); api.ROOMS[self.rid] = room
        for user in ('organizer', 'buyer'):
            code, body = self.request('/api/manage/login', {'username': user, 'password': PASSWORD}, user)
            self.assertEqual(code, 200, body); self.tokens[user] = body['token']

    @staticmethod
    def financial(payload):
        own = payload['own']; room = payload['room']
        return {'revision': room['revision'], 'cursor': room['clock_cursor'],
            'steps': room['committed_physical_steps'],
            **{key: own[key] for key in ('retail_statement', 'financial_status',
                'totals', 'statement_totals', 'settlement_adjustments', 'ledger')}}

    def read(self):
        status, payload = self.request('?view=enterprise')
        self.assertEqual(status, 200, payload)
        return self.financial(payload)

    def progress(self):
        status, view = self.request('?view=organizer', user='organizer')
        self.assertEqual(status, 200, view)
        return {'steps': 1, 'revision': view['room']['revision'],
                'expected_cursor': view['room']['clock_cursor']}

    def restart_process(self):
        # A genuinely new interpreter loads the signed archive, management and
        # decision outbox. No module-global room or in-memory receipt survives.
        self.http.shutdown(); self.http.server_close(); self.thread.join()
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0)); port = sock.getsockname()[1]
        self.base = 'http://127.0.0.1:' + str(port)
        self.restart_number = getattr(self, 'restart_number', 0) + 1
        self.log = open(self.root / f'restart-{self.restart_number}.log', 'w')
        self.process = subprocess.Popen([sys.executable, '-m', 'arena.server',
            '--host', '127.0.0.1', '--port', str(port), '--home', 'room',
            '--data-dir', str(self.root)], cwd=ROOT, stdout=self.log, stderr=self.log)
        for _ in range(150):
            try:
                if self.request('/api/manage/bootstrap')[0] == 200: break
            except (URLError, ConnectionError): pass
            if self.process.poll() is not None: self.fail('fresh server exited')
            time.sleep(.1)
        else: self.fail('fresh server readiness deadline')
        for _ in range(300):
            status, payload = self.request('?view=enterprise')
            if status == 200: return
            self.assertEqual(status, 202, payload)
            self.assertEqual(payload['code'], 'room_restoring')
            self.assertNotIn('own', payload, 'restoring response leaked partial account')
            time.sleep(.1)
        self.fail('fresh archive replay deadline')

    def exercise(self, mode):
        self.prepare(mode)
        order = {'request_id': 'retail-boundary-order-0001', 'side': 'buy',
            'hour': 8, 'delivery_day': '2026-10-31',
            'quantity_mwh': .001, 'price_yuan_per_mwh': 80}
        duplicates = self.race([('/orders?view=enterprise', order, 'buyer')] * 2)
        self.assertEqual([x[0] for x in duplicates], [200, 200], duplicates)
        receipt = duplicates[0][1]['request_receipt']
        self.assertEqual(receipt, duplicates[1][1]['request_receipt'])
        self.assertEqual(sum(x[1]['request_replayed'] for x in duplicates), 1)
        conflict = {**order, 'quantity_mwh': .002}
        conflicts = self.race([('/orders', conflict, 'buyer'),
                               ('/orders?view=enterprise', order, 'buyer')])
        self.assertEqual([x[0] for x in conflicts], [400, 200], conflicts)
        self.assertIn('different trading intent', conflicts[0][1]['error'])
        self.assertEqual(conflicts[1][1]['request_receipt'], receipt)
        # Seed the exact last pre-close interval; all tested boundary operations
        # below travel through independent HTTP connections.
        room = api.ROOMS[self.rid]
        while room.trading_day < date(2026, 10, 31): room.advance_day()
        while room.current_point < 95: room.advance_tick()
        self.assertEqual(room.trading_day.isoformat(), '2026-10-31')
        api.save_room(self.rid, room)
        before = self.read(); body = self.progress()
        self.assertEqual(before['financial_status']['phase'], 'pending_reference')
        self.assertTrue(before['financial_status']['known_amount_only'])
        counts = (len(room.physical.rows), {a: len(v) for a, v in room.settlements.items()},
                  snapshot(room, api.ROOM_DATA)['audit_records'], len(room.monthly_adjustment_ledger))
        prefix = original_prefix(room, api.ROOM_DATA, *counts)
        self.assertGreater(counts[2], 0, 'original audit prefix must be nonempty')
        business = snapshot(room, api.ROOM_DATA)
        entered, release = Event(), Event()
        def fail_save(*args, **kwargs):
            entered.set()
            if not release.wait(15): raise AssertionError('fault gate deadline')
            raise OSError('synthetic prepublication save failure')
        # Hold the writer after it computed the full private monthly candidate.
        # An overlapping reader must not observe any of that half-published work.
        with patch.object(api, 'save_room', side_effect=fail_save):
            with ThreadPoolExecutor(max_workers=2) as pool:
                writer = pool.submit(self.request, '/advance?view=organizer', body, 'organizer')
                self.assertTrue(entered.wait(15))
                self.watch_reads.set()
                reader = pool.submit(self.read)
                self.assertTrue(self.reader_arrived.wait(15), 'independent read never reached HTTP handler')
                self.assertFalse(reader.done(), 'read bypassed publication lock')
                release.set()
                self.assertEqual(writer.result()[0], 503)
                self.assertEqual(reader.result(), before)
                self.watch_reads.clear()
        self.assertEqual(snapshot(room, api.ROOM_DATA), business)
        self.assertEqual(snapshot(api.load_room(self.rid), api.ROOM_DATA), business)
        # Restart before the boundary, proving the failed candidate is absent.
        self.restart_process()
        self.assertEqual(self.read(), before)
        calls = [('/advance?view=organizer', body, 'organizer')] * 2
        calls += [('?view=enterprise', None, 'buyer')] * 3
        results = self.race(calls)
        self.assertEqual(sorted(x[0] for x in results[:2]), [200, 409], results[:2])
        after = self.read()
        self.assertNotEqual(before['revision'], after['revision'])
        self.assertEqual(after['cursor']['trading_day'], '2026-11-01')
        for code, payload in results[2:]:
            self.assertEqual(code, 200)
            self.assertIn(self.financial(payload), [before, after])
        self.assertEqual(self.request('/advance', body, 'organizer')[0], 409)
        retry = self.request('/orders?view=enterprise', {**order, 'revision': -999})
        self.assertEqual(retry[0], 200, retry)
        self.assertEqual(retry[1]['request_receipt'], receipt)
        self.assertTrue(retry[1]['request_replayed'])
        self.assertEqual(self.request('/orders', conflict)[0], 400)
        self.assertEqual(self.read(), after)
        restored = api.load_room(self.rid)
        self.assertEqual(restored.request_receipts[(RETAILER, order['request_id'])]['receipt'], receipt)
        self.assertEqual(sum(command.get('type') == 'request_receipt' and
            command.get('request_id') == order['request_id'] for command in restored.commands), 1)
        self.assertEqual(original_prefix(restored, api.ROOM_DATA, *counts), prefix)
        projection = verify_projection(restored)
        self.assertEqual(after['financial_status']['months'], projection['financial_months'])
        self.assertEqual(after['financial_status']['phase'], 'pending_reference')
        self.assertTrue(after['financial_status']['known_amount_only'])
        self.assertEqual(after['financial_status']['pending_reference_points'],
                         projection['current']['recovery_pending_points'])
        october = next(m for m in projection['financial_months'] if m['month'] == '2026-10')
        self.assertTrue(october['calendar_month_finalized'])
        self.assertEqual(october['phase'], 'pending_reference')
        self.assertGreater(october['pending_reference_points'], 0)
        self.assertTrue(october['known_amount_only'])
        self.assertTrue(any(abs(a['adjustment_yuan']) > .001 for a in restored.settlement_adjustments[RETAILER]))
        self.assertGreater(after['retail_statement']['recovery_pending_points'], 0)
        # Both a pre-boundary and post-boundary fresh-process load are covered.
        self.process.terminate(); self.process.wait(timeout=20); self.log.close(); self.process = None
        self.restart_process()
        self.assertEqual(self.read(), after)
        final_retry = self.request('/orders?view=enterprise', order)
        self.assertEqual(final_retry[1]['request_receipt'], receipt)
        self.assertEqual(self.read(), after)
        output = os.environ.get('RETAIL_HTTP_OUTPUT')
        if output:
            target = Path(output) / mode; target.mkdir(parents=True, exist_ok=True)
            (target / 'report.json').write_text(json.dumps({'passed': True, 'mode': mode,
                'subjects': 7, 'clients_racing': 5, 'requests': self.requests,
                'before': before, 'after': after, 'projection': projection,
                'original_prefix': prefix, 'final_business': snapshot(restored, api.ROOM_DATA)},
                ensure_ascii=False, indent=2), encoding='utf-8')
            shutil.copytree(api.ROOM_DATA, target / 'rooms', dirs_exist_ok=True)
            for log in self.root.glob('restart-*.log'):
                shutil.copyfile(log, target / log.name)

    def test_cost_plus_month_close_http_failure_recovery_and_receipts(self):
        self.exercise('cost_plus')

    def test_fixed_price_month_close_http_failure_recovery_and_receipts(self):
        self.exercise('fixed_price')
