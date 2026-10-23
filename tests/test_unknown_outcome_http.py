"""Process-loss acceptance, local virtual data and test-created children only."""
from datetime import date
from dataclasses import replace
import hashlib
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import time
from urllib.error import URLError

from arena import server as api
from scripts.check_long_enterprise import digest, original_prefix
from scripts.check_retail_adjustments import verify_projection
from scripts.retail_adjustment_fixture import RETAILER
from tests import test_retail_http_boundary as boundary
from tests.test_retail_http_boundary import ROOT, snapshot


class UnknownOutcomeHttpTests(boundary.RetailHttpBoundaryTests):
    # The original tests remain independently discoverable in their own module.
    test_cost_plus_month_close_http_failure_recovery_and_receipts = None
    test_fixed_price_month_close_http_failure_recovery_and_receipts = None

    def launch_child(self, phase, trigger):
        self.http.shutdown(); self.http.server_close(); self.thread.join()
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0)); port = sock.getsockname()[1]
        self.base = 'http://127.0.0.1:' + str(port)
        self.child_number = getattr(self, 'child_number', 0) + 1
        self.log = open(self.root / f'child-{self.child_number}-{phase}.log', 'w')
        self.process = subprocess.Popen([sys.executable, str(ROOT / 'tests/serve_unknown_outcome_fixture.py'),
            '--port', str(port), '--data-dir', str(self.root), '--phase', phase,
            '--trigger', trigger], cwd=ROOT, stdout=self.log, stderr=self.log)
        for _ in range(150):
            try:
                if self.request('/api/manage/bootstrap')[0] == 200: break
            except (ConnectionError, URLError): pass
            if self.process.poll() is not None: self.fail('test child exited before ready')
            time.sleep(.1)
        else: self.fail('test child readiness deadline')
        for _ in range(300):
            code, payload = self.request('?view=enterprise')
            if code == 200: return self.financial(payload)
            self.assertEqual(code, 202, payload)
            self.assertEqual(payload['code'], 'room_restoring')
            self.assertNotIn('own', payload)
            time.sleep(.1)
        self.fail('archive restoration deadline')

    def close_child(self, expected=None):
        if expected is None: self.process.terminate()
        result = self.process.wait(timeout=20)
        if expected is not None: self.assertEqual(result, expected)
        self.log.close(); self.process = None

    def exercise_unknown(self, mode, trigger, phase):
        self.prepare(mode)
        room = api.ROOMS[self.rid]
        # Explicit test-only tight quota. The base training rule allows700;
        # never infer exhaustion from a fourth declaration under that rule.
        room.rules = replace(room.rules, max_monthly_actions=3)
        room.market.rules = room.rules
        # The new human buy will match this resting test offer, not merely add
        # a quote; quotas, trade quantity and durable receipt are all inspected.
        room.submit('gen_thermal_001', 'sell', date(2026, 10, 31), 8, .08, .001)
        api.save_room(self.rid, room)
        prior = {'request_id': 'known-earlier-request-0001', 'side': 'buy',
                 'hour': 9, 'delivery_day': '2026-10-31', 'quantity_mwh': .001,
                 'price_yuan_per_mwh': 80}
        self.assertEqual(self.request('/orders?view=enterprise', prior)[0], 200)
        order = {'request_id': 'unknown-outcome-request-0001', 'side': 'buy',
            'hour': 8, 'delivery_day': '2026-10-31', 'quantity_mwh': .001,
            'price_yuan_per_mwh': 80}
        receipt = None
        if trigger == 'advance':
            code, payload = self.request('/orders?view=enterprise', order)
            self.assertEqual(code, 200, payload); receipt = payload['request_receipt']
            while room.trading_day < date(2026, 10, 31): room.advance_day()
            while room.current_point < 95: room.advance_tick()
            api.save_room(self.rid, room)
        before = self.read()
        body = order if trigger == 'orders' else self.progress()
        counts = (len(room.physical.rows), {a: len(v) for a, v in room.settlements.items()},
                  snapshot(room, api.ROOM_DATA)['audit_records'], len(room.monthly_adjustment_ledger))
        original = original_prefix(room, api.ROOM_DATA, *counts)
        self.assertGreater(counts[2], 0, 'baseline raw audit prefix must be nonempty')
        original_business = snapshot(room, api.ROOM_DATA)
        baseline_trades = len(room.market.trades)
        baseline_actions = digest(room.market._actions.items())
        archive = api.ROOM_DATA / (self.rid + '.json')
        baseline_hash = hashlib.sha256(archive.read_bytes()).hexdigest()
        shutil.copyfile(archive, self.root / 'baseline-archive.json')
        self.assertEqual(self.launch_child(phase, trigger), before)
        child_pid = self.process.pid
        with self.assertRaises((ConnectionError, URLError)) as lost_response:
            self.request('/' + trigger + '?view=enterprise' if trigger == 'orders'
                         else '/advance?view=organizer', body,
                         'buyer' if trigger == 'orders' else 'organizer')
        self.close_child(73)
        transport_error = {'type': type(lost_response.exception).__name__,
                           'message': str(lost_response.exception)}
        marker = json.loads((self.root / 'boundary-marker.json').read_text(encoding='utf-8'))
        self.assertEqual(marker['pid'], child_pid)
        self.assertEqual(marker['phase'], phase)
        independently_read_hash = hashlib.sha256(archive.read_bytes()).hexdigest()
        self.assertEqual(marker['archive_sha256'], independently_read_hash)
        self.assertEqual(marker['old_archive_sha256'], baseline_hash)
        shutil.copyfile(archive, self.root / 'post-exit-archive.json')
        # Independent parent inspection after actual child exit. No same-process
        # candidate, HTTP acknowledgement or marker alone is treated as commit.
        persisted = api.load_room(self.rid)
        if phase == 'before':
            self.assertEqual(marker['archive_sha256'], baseline_hash)
            self.assertEqual(snapshot(persisted, api.ROOM_DATA), original_business)
            self.assertEqual(digest(persisted.market._actions.items()), baseline_actions)
        else:
            self.assertNotEqual(marker['archive_sha256'], baseline_hash)
            self.assertEqual(snapshot(persisted, api.ROOM_DATA), marker['candidate_business'])
            if trigger == 'orders':
                receipt = marker['candidate_receipt']['receipt']
                self.assertEqual(persisted.request_receipts[(RETAILER, order['request_id'])]['receipt'], receipt)
                self.assertEqual(len(persisted.market.trades), baseline_trades + 1)
            else:
                self.assertEqual(persisted.trading_day.isoformat(), '2026-11-01')
                self.assertGreater(len(persisted.monthly_adjustment_ledger), counts[3])
        restored_view = self.launch_child('normal', trigger)
        self.assertEqual(restored_view['retail_statement'], verify_projection(persisted)['current'])
        code, retry = self.request('/' + trigger + '?view=enterprise' if trigger == 'orders'
                                  else '/advance?view=organizer', body,
                                  'buyer' if trigger == 'orders' else 'organizer')
        self.assertEqual(code, 200 if trigger == 'orders' or phase == 'before' else 409, retry)
        if trigger == 'orders':
            self.assertEqual(retry['request_replayed'], phase == 'after')
            receipt = retry['request_receipt'] if receipt is None else receipt
            self.assertEqual(retry['request_receipt'], receipt)
        # Deliberately lose the original response: callers resolve the durable
        # outcome using the same key/cursor, never inventing a new operation.
        once = self.read()
        self.assertEqual(self.request('/orders?view=enterprise', order)[1]['request_receipt'], receipt)
        same_key_conflict = {**order, 'quantity_mwh': .002}
        conflict_code, conflict_body = self.request('/orders', same_key_conflict)
        self.assertEqual(conflict_code, 400, conflict_body)
        self.assertIn('different trading intent', conflict_body['error'])
        # A different key is a new intent, not an acknowledgement retry. The
        # otherwise legal buy hits the exhausted monthly quota (or the closed
        # delivery window after rollover); it cannot return the old receipt.
        different_key = {**order, 'request_id': 'unknown-outcome-request-0002'}
        new_code, new_body = self.request('/orders', different_key)
        self.assertEqual(new_code, 400, new_body)
        if trigger == 'orders': self.assertIn('monthly action limit reached', new_body['error'])
        else: self.assertIn('delivery day must be D+2', new_body['error'])
        self.assertNotIn('request_receipt', new_body)
        if trigger == 'advance':
            self.assertEqual(self.request('/advance', body, 'organizer')[0], 409)
        self.assertEqual(self.read(), once)
        final = api.load_room(self.rid)
        final_state = snapshot(final, api.ROOM_DATA)
        self.assertEqual(original_prefix(final, api.ROOM_DATA, *counts), original)
        self.assertEqual(sum(c.get('type') == 'request_receipt' and c.get('request_id') == order['request_id']
                             for c in final.commands), 1)
        self.assertEqual(final.request_receipts[(RETAILER, order['request_id'])]['receipt'], receipt)
        self.assertEqual(len(final.market.trades), baseline_trades + (trigger == 'orders'))
        if trigger == 'orders':
            self.assertEqual(final.market.actions_used(RETAILER), receipt['actions_used'])
            self.assertEqual(len(final.monthly_adjustment_ledger), counts[3])
        else:
            self.assertEqual(digest(final.market._actions.items()), baseline_actions)
            projection = verify_projection(final)
            self.assertNotEqual(projection['bridge']['monthly_wholesale_correction_yuan'], 0)
            self.assertGreater(once['retail_statement']['recovery_pending_points'], 0)
            self.assertEqual(once['financial_status']['phase'], 'pending_reference')
            self.assertTrue(once['financial_status']['known_amount_only'])
        # Persisted output remains identical after all acknowledgement/conflict
        # queries and one more fresh interpreter, including raw audit originals.
        self.close_child(); self.launch_child('normal', trigger)
        self.assertEqual(self.read(), once)
        replayed = api.load_room(self.rid)
        self.assertEqual(snapshot(replayed, api.ROOM_DATA), final_state)
        self.assertEqual(digest(replayed.market._actions.items()), digest(final.market._actions.items()))
        output = os.environ.get('UNKNOWN_HTTP_OUTPUT')
        if output:
            target = Path(output) / f'{mode}-{trigger}-{phase}'; target.mkdir(parents=True, exist_ok=True)
            (target / 'report.json').write_text(json.dumps({'passed': True, 'mode': mode,
                'trigger': trigger, 'phase': phase, 'marker': marker, 'before': before,
                'created_child_pid': child_pid, 'observed_child_exit_code': 73,
                'transport_error': transport_error,
                'independently_read_post_exit_sha256': independently_read_hash,
                'after': once, 'requests': self.requests, 'final_business': final_state,
                'receipt': receipt, 'original_prefix': original,
                'actions_digest': digest(final.market._actions.items()),
                'scope': 'test-child process loss;not power-loss or office-LAN acceptance'},
                ensure_ascii=False, indent=2), encoding='utf-8')
            shutil.copytree(api.ROOM_DATA, target / 'rooms', dirs_exist_ok=True)
            for path in self.root.glob('*'):
                if path.suffix in {'.log', '.json'} and path.name != 'management.json':
                    shutil.copyfile(path, target / path.name)


def case(mode, trigger, phase):
    def test(self): self.exercise_unknown(mode, trigger, phase)
    return test


for mode in ('cost_plus', 'fixed_price'):
    for trigger in ('orders', 'advance'):
        for phase in ('before', 'after'):
            setattr(UnknownOutcomeHttpTests, f'test_{mode}_{trigger}_{phase}_persistence', case(mode, trigger, phase))
