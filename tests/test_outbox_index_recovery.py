"""Exact original outbox recovery after real archive commit/index failure."""
from copy import deepcopy
from datetime import date
import hashlib
import json
import os
from pathlib import Path
import shutil
from unittest.mock import patch
from urllib.error import URLError
from arena import server as api
from arena.decision_data import DecisionStore
from scripts.retail_adjustment_fixture import RETAILER
from scripts.check_retail_adjustments import verify_projection
from tests import test_unknown_outcome_http as unknown


class OutboxIndexRecoveryTests(unknown.UnknownOutcomeHttpTests):
    pass


# Do not rerun inherited unknown-window cases through this module.
for name in dir(OutboxIndexRecoveryTests):
    if name.startswith('test_'): setattr(OutboxIndexRecoveryTests, name, None)


def exercise(self, mode, phase):
    self.prepare(mode)
    room = api.ROOMS[self.rid]
    # Three actual HTTP declarations produce a pre-existing indexed original,
    # an earlier deferred original, and the final matched-order original.
    common = {'side': 'buy', 'delivery_day': '2026-10-31',
              'quantity_mwh': .001, 'price_yuan_per_mwh': 80}
    self.assertEqual(self.request('/orders?view=enterprise', {**common,
        'hour': 10, 'request_id': 'outbox-index-prior-0001'})[0], 200)
    with patch.object(DecisionStore, 'append', side_effect=OSError('test initial deferred index')):
        self.assertEqual(self.request('/orders?view=enterprise', {**common,
            'hour': 9, 'request_id': 'outbox-index-earlier-0001'})[0], 200)
    self.assertEqual(len(room.pending_decisions), 1)
    room.submit('gen_thermal_001', 'sell', date(2026, 10, 31), 8, .08, .001)
    # Preserve the earlier durable outbox through this fixture save.
    api.save_room(self.rid, room, index_decisions=False)
    indexed_prior = list(DecisionStore(api.ROOM_DATA / 'decisions.sqlite3').iter_decisions(self.rid))
    self.assertEqual(len(indexed_prior), 1)
    order = {**common, 'hour': 8, 'request_id': 'unknown-outcome-request-0001'}
    self.launch_child(phase, 'orders')
    child_pid = self.process.pid
    if phase == 'index-hold':
        status, accepted = self.request('/orders?view=enterprise', order)
        self.assertEqual(status, 200, accepted)
    else:
        with self.assertRaises((ConnectionError, URLError)):
            self.request('/orders?view=enterprise', order)
        self.close_child(74)
    marker = json.loads((self.root / 'index-marker.json').read_text(encoding='utf-8'))
    self.assertEqual(marker['pid'], child_pid)
    archive = api.ROOM_DATA / (self.rid + '.json')
    self.assertEqual(hashlib.sha256(archive.read_bytes()).hexdigest(), marker['archive_sha256'])
    archived = json.loads(archive.read_text(encoding='utf-8'))
    self.assertEqual(archived['pending_decisions'], marker['outbox_originals'])
    shutil.copyfile(archive, self.root / 'index-boundary-archive.json')
    shutil.copyfile(api.ROOM_DATA / 'decisions.sqlite3', self.root / 'index-boundary.sqlite3')
    expected = indexed_prior + marker['outbox_originals']
    self.assertEqual(len(expected), 3)
    self.assertEqual(len({r['id'] for r in expected}), 3)
    self.assertTrue(all(r['room_id'] == self.rid and r['seat_id'] == RETAILER for r in expected))
    self.assertEqual(marker['index_before'], indexed_prior)
    self.assertEqual(marker['index_after'], expected[:2] if phase == 'index-partial' else indexed_prior)
    if phase == 'index-hold': self.close_child()
    # Keep the index unavailable in a new interpreter; account and exact own
    # originals remain readable from one indexed prefix plus the committed outbox.
    self.launch_child('index-read-hold', 'orders')
    delayed = self.read()
    self.assertEqual(delayed['retail_statement'], marker['retail']['current'])
    code, exported = self.request('/review-export?view=enterprise')
    self.assertEqual(code, 200, exported)
    originals = [{k: v for k, v in r.items() if k != 'index_source'}
                 for r in exported['review']['events']]
    self.assertEqual(originals, expected, 'full contents, IDs, order and ownership')
    self.assertEqual(self.request('/orders?view=enterprise', order)[1]['request_receipt'], marker['receipt'])
    self.assertEqual(list(DecisionStore(api.ROOM_DATA / 'decisions.sqlite3').iter_decisions(self.rid)), marker['index_after'])
    self.close_child()
    # Missing prefix/suffix rows drain once. Reopening the unchanged archive
    # repeatedly must not duplicate IDs or silently accept different contents.
    for _ in range(2):
        self.launch_child('normal', 'orders')
        self.assertEqual(self.read(), delayed)
        self.assertEqual(list(DecisionStore(api.ROOM_DATA / 'decisions.sqlite3').iter_decisions(self.rid)), expected)
        self.assertEqual(self.request('/orders?view=enterprise', order)[1]['request_receipt'], marker['receipt'])
        self.close_child()
    restored = api.load_room(self.rid)
    self.assertFalse(restored.pending_decisions)
    self.assertEqual(list(DecisionStore(api.ROOM_DATA / 'decisions.sqlite3').iter_decisions(self.rid)), expected)
    # Exercise actual month closing after index recovery, not just a store test.
    self.launch_child('normal', 'orders')
    while self.read()['cursor']['trading_day'] < '2026-11-01':
        body = self.progress(); body['steps'] = 96
        self.assertEqual(self.request('/advance?view=organizer', body, 'organizer')[0], 200)
    financial = self.read()
    final = api.load_room(self.rid); projection = verify_projection(final)
    self.assertEqual(financial['retail_statement'], projection['current'])
    self.assertNotEqual(projection['bridge']['monthly_wholesale_correction_yuan'], 0)
    self.assertGreater(financial['retail_statement']['recovery_pending_points'], 0)
    self.assertEqual(list(DecisionStore(api.ROOM_DATA / 'decisions.sqlite3').iter_decisions(self.rid)), expected)
    output = os.environ.get('OUTBOX_INDEX_OUTPUT')
    if output:
        target = Path(output) / f'{mode}-{phase}'; target.mkdir(parents=True, exist_ok=True)
        (target / 'report.json').write_text(json.dumps({'passed': True, 'mode': mode,
            'phase': phase, 'marker': marker, 'originals': expected, 'delayed_account': delayed,
            'final_account': financial, 'projection': projection, 'requests': self.requests,
            'scope': 'test-child process loss,not power loss'}, ensure_ascii=False, indent=2), encoding='utf-8')
        shutil.copytree(api.ROOM_DATA, target / 'rooms', dirs_exist_ok=True)
        for p in self.root.glob('*.log'): shutil.copyfile(p, target / p.name)
        shutil.copyfile(self.root / 'index-marker.json', target / 'index-marker.json')
        for name in ('index-boundary-archive.json', 'index-boundary.sqlite3'):
            shutil.copyfile(self.root / name, target / name)


def case(mode, phase):
    def test(self): exercise(self, mode, phase)
    return test


for mode in ('cost_plus', 'fixed_price'):
    for phase in ('index-fail', 'index-partial', 'index-hold'):
        setattr(OutboxIndexRecoveryTests, f'test_{mode}_{phase.replace("-", "_")}', case(mode, phase))
