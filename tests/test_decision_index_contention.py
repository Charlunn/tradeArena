"""Real SQLite contention against a durable synthetic room, never production I/O."""
from copy import deepcopy
from contextlib import closing
import json
import sqlite3
from time import perf_counter
from unittest.mock import patch

from arena import server
from arena.decision_data import DecisionStore, new_record
from tests.unified_fixture import WorldAPITestCase


class DecisionIndexContentionTests(WorldAPITestCase):
    def setUp(self):
        super().setUp()
        self.rid, self.room = self.create_room()
        self.assertEqual(self.start()[0], 200)

    def test_locked_index_keeps_durable_order_receipt_and_restored_outbox(self):
        body = {'side': 'buy', 'hour': 12, 'quantity_mwh': .001,
                'price_yuan_per_mwh': 80, 'request_id': 'contention-order-request-0001'}
        database = server.ROOM_DATA / 'decisions.sqlite3'
        with closing(sqlite3.connect(database)) as writer:
            writer.execute('BEGIN IMMEDIATE')
            began = perf_counter()
            status, result = self.action(self.rid, 'orders', body, self.alice, view='trade')
            self.assertEqual(status, 200, result)
            # A broad deadline distinguishes a bounded wait from the old 30s
            # SQLite timeout; this is not a production latency promise.
            self.assertLess(perf_counter() - began, 2.)
            self.assertTrue(self.room.pending_decisions)
            pending = deepcopy(self.room.pending_decisions)
            archive = json.loads((server.ROOM_DATA / (self.rid + '.json')).read_text(encoding='utf-8'))
            self.assertEqual(archive['pending_decisions'], pending)
            self.assertEqual(self.room.market.actions_used('load_cement_002'), 1)
            began = perf_counter()
            restored = server.load_room(self.rid)
            self.assertLess(perf_counter() - began, 3.)
            self.assertEqual(restored.pending_decisions, pending)
            self.assertEqual(restored.commands, self.room.commands)
            self.assertEqual(restored.market.events, self.room.market.events)
            self.assertEqual(restored.market.orders, self.room.market.orders)
            server.ROOMS[self.rid] = restored
            code, repeated = self.action(self.rid, 'orders', body, self.alice, view='trade')
            self.assertEqual(code, 200, repeated)
            self.assertTrue(repeated['request_replayed'])
            self.assertEqual(repeated['request_receipt'], result['request_receipt'])
            self.assertEqual(restored.market.actions_used('load_cement_002'), 1)
            # Pending originals remain available to the authenticated owner.
            visible = DecisionStore(database).member_decisions(self.rid, 'load_cement_002', restored.pending_decisions)
            self.assertTrue({r['id'] for r in pending} <= {r['id'] for r in visible})
            writer.rollback()
        server.save_room(self.rid, restored)
        self.assertFalse(restored.pending_decisions)
        indexed = DecisionStore(database).decisions(self.rid)
        indexed_ids = [r['id'] for r in indexed]
        self.assertEqual(len(indexed_ids), len(set(indexed_ids)))
        self.assertTrue({r['id'] for r in pending} <= set(indexed_ids))
        # Replay of the unchanged archive re-inserts the same IDs safely.
        again = server.load_room(self.rid)
        self.assertFalse(again.pending_decisions)
        self.assertEqual(again.market.events, restored.market.events)
        self.assertEqual([r['id'] for r in DecisionStore(database).decisions(self.rid)], indexed_ids)

    def test_acknowledges_only_submitted_ids_and_preserves_new_evidence(self):
        one = new_record(self.rid, 'load_cement_002', 'human', 'orders', {}, {}, {'accepted': True})
        two = new_record(self.rid, 'load_cement_002', 'human', 'orders', {}, {}, {'accepted': True})
        self.room.pending_decisions = [one]
        def append(records):
            self.assertEqual(records, [one])
            self.room.pending_decisions.append(two)
        with patch.object(DecisionStore, 'append', side_effect=append):
            self.assertTrue(server._index_room_decisions(self.rid, self.room, server.ROOM_DATA))
        self.assertEqual(self.room.pending_decisions, [two])

    def test_archive_failure_never_indexes_or_publishes_the_order(self):
        events = deepcopy(self.room.market.events)
        with patch.object(server.Path, 'replace', side_effect=OSError('synthetic disk failure')), \
             patch.object(DecisionStore, 'append') as append:
            status, _ = self.action(self.rid, 'orders', {'side': 'buy', 'hour': 12,
                'quantity_mwh': .001, 'price_yuan_per_mwh': 80}, self.alice, view='trade')
        self.assertEqual(status, 503)
        append.assert_not_called()
        self.assertEqual(self.room.market.events, events)
        self.assertEqual(self.room.market.actions_used('load_cement_002'), 0)
