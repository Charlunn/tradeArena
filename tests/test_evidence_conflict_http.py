"""A committed trade plus unavailable audit projection is not an intent denial."""
from copy import deepcopy
import json
import unittest
from unittest.mock import patch
from datetime import date
from arena import server as api
from arena.decision_data import DecisionStore
from scripts.retail_adjustment_fixture import RETAILER
from tests import test_retail_http_boundary as boundary


class EvidenceConflictHttpTests(boundary.RetailHttpBoundaryTests):
    test_cost_plus_month_close_http_failure_recovery_and_receipts = None
    test_fixed_price_month_close_http_failure_recovery_and_receipts = None

    def test_post_commit_conflict_is_unknown503_and_original_receipt_remains_queryable(self):
        self.prepare('cost_plus')
        room = api.ROOMS[self.rid]
        room.submit('gen_thermal_001', 'sell', date(2026, 10, 31), 8, .08, .001)
        api.save_room(self.rid, room)
        body = {'request_id': 'audit-conflict-http-0001', 'hour': 8,
            'delivery_day': '2026-10-31', 'side': 'buy',
            'quantity_mwh': .001, 'price_yuan_per_mwh': 80}
        append = DecisionStore.append
        originals = []
        def collide(store, records):
            originals.extend(deepcopy(records))
            bad = deepcopy(records); bad[0]['outcome'] = {'accepted': False}
            append(store, bad)
            return append(store, records)
        with patch.object(DecisionStore, 'append', new=collide):
            status, payload = self.request('/orders?view=enterprise', body)
        self.assertEqual(status, 503, {k:v for k,v in payload.items() if k in ('error','code')})
        self.assertEqual(payload['code'], 'decision_evidence_conflict')
        self.assertNotIn('own', payload)
        self.assertEqual(room.pending_decisions, originals)
        self.assertEqual(json.loads((api.ROOM_DATA / (self.rid+'.json')).read_text())['pending_decisions'], originals)
        self.assertEqual(len(room.market.trades), 2)  # opening fixture trade+this match
        self.assertEqual(room.market.actions_used(RETAILER), 2)
        before = deepcopy((room.commands, room.market.trades, room.market._actions))
        for _ in range(2):
            code, found = self.request('/receipt-status', {'request_id':body['request_id']})
            self.assertEqual(code, 200)
            self.assertTrue(found['request_receipt']['accepted'])
            self.assertEqual(len(found['request_receipt']['order_ids']), 1)
            code, error = self.request('/review-export?view=enterprise')
            self.assertEqual(code, 503)
            self.assertEqual(error['code'], 'decision_evidence_conflict')
            self.assertNotIn('review', error)
        self.assertEqual((room.commands, room.market.trades, room.market._actions), before)
