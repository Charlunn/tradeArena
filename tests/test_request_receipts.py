from copy import deepcopy
from unittest.mock import patch
import arena.server as server
from arena.request_receipts import identity, lookup
from tests.unified_fixture import WorldAPITestCase


class RequestReceiptTests(WorldAPITestCase):
    def setUp(self):
        super().setUp()
        self.rid, self.room = self.create_room()
        self.action(self.rid, "start")
        self.body = {"request_id": "synthetic-request-0001", "side": "buy", "hour": 12,
                     "quantity_mwh": .1, "price_yuan_per_mwh": 80, "delivery_day": "2026-10-30"}

    def test_duplicate_before_stale_revision_and_after_restart_charges_once(self):
        status, first = self.action(self.rid, "orders", self.body, self.alice)
        self.assertEqual(status, 200)
        receipt = first["request_receipt"]
        events = deepcopy(list(self.room.market.events))
        retry = {**self.body, "revision": -999}
        status, again = self.world(self.rid, "orders", retry, self.alice, method="POST")
        self.assertEqual(status, 200)
        self.assertTrue(again["request_replayed"])
        self.assertEqual(again["request_receipt"], receipt)
        self.assertEqual(list(self.room.market.events), events)
        restored = server.load_room(self.rid)
        server.ROOMS[self.rid] = restored
        status, after = self.world(self.rid, "orders", retry, self.alice, method="POST")
        self.assertEqual(status, 200)
        self.assertEqual(after["request_receipt"], receipt)
        self.assertEqual(restored.market.actions_used("load_cement_002"), 1)

    def test_conflicting_id_rejected_new_id_is_new_order(self):
        self.assertEqual(self.action(self.rid, "orders", self.body, self.alice)[0], 200)
        changed = {**self.body, "quantity_mwh": .2}
        self.assertEqual(self.action(self.rid, "orders", changed, self.alice)[0], 400)
        changed["request_id"] = "synthetic-request-0002"
        changed["quantity_mwh"] = .02
        self.assertEqual(self.action(self.rid, "orders", changed, self.alice)[0], 200)
        self.assertEqual(self.room.market.actions_used("load_cement_002"), 2)

    def test_save_failure_publishes_neither_order_nor_receipt(self):
        events = deepcopy(list(self.room.market.events))
        with patch.object(server, "save_room", side_effect=OSError("synthetic save failure")):
            self.assertEqual(self.action(self.rid, "orders", self.body, self.alice)[0], 503)
        self.assertEqual(list(self.room.market.events), events)
        self.assertEqual(self.room.market.actions_used("load_cement_002"), 0)
        self.assertEqual(self.room.request_receipts, {})

    def test_receipt_actor_isolation_and_immutable_lookup(self):
        status, first = self.action(self.rid, "orders", self.body, self.alice)
        intent = identity("world", "orders", self.body)
        self.assertIsNone(lookup(self.room, "gen_hydro_001", intent))
        copy = lookup(self.room, "load_cement_002", intent)
        copy["order_ids"].append(999)
        self.assertEqual(lookup(self.room, "load_cement_002", intent), first["request_receipt"])

    def test_status_is_actor_scoped_and_does_not_advance_or_mutate(self):
        _, first = self.action(self.rid, "orders", self.body, self.alice)
        before = deepcopy(self.room.commands)
        query = {"request_id": self.body["request_id"]}
        code, found = self.world(self.rid, "receipt-status", query, self.alice, method="POST")
        self.assertEqual(code, 200)
        self.assertEqual(found["request_receipt"], first["request_receipt"])
        code, other = self.world(self.rid, "receipt-status", query, self.bob, method="POST")
        self.assertEqual(code, 200)
        self.assertIsNone(other["request_receipt"])
        self.assertEqual(self.room.commands, before)

    def legacy(self, action, body):
        handler = server.ArenaHandler.__new__(server.ArenaHandler)
        handler.command = "POST"
        token = self.manager.room_token(self.data, self.rid, "alice")
        handler.headers = {"Authorization": "Bearer " + token}
        return handler._room_post(["api", "rooms", self.rid, action], body)

    def test_legacy_batch_cancel_duplicate_and_replay(self):
        batch = {"request_id": "legacy-batch-request-0001", "orders": [
            {"delivery_day": "2026-10-30", "period": hour, "side": "buy",
             "quantity_mwh": .01, "price": self.room.rules.fusion_price_min} for hour in (11, 12)]}
        _, first = self.legacy("orders-batch", batch)
        self.assertEqual(len(first["request_receipt"]["order_ids"]), 2)
        _, second = self.legacy("orders-batch", batch)
        self.assertTrue(second["request_replayed"])
        self.assertEqual(self.room.market.actions_used("load_cement_002"), 1)
        cancel = {"request_id": "legacy-cancel-request-0001",
                  "order_ids": first["request_receipt"]["order_ids"][:1]}
        _, cancelled = self.legacy("cancel-period", cancel)
        _, repeated = self.legacy("cancel-period", cancel)
        self.assertEqual(cancelled["request_receipt"], repeated["request_receipt"])
        self.assertTrue(repeated["request_replayed"])
        self.assertEqual(self.room.market.actions_used("load_cement_002"), 2)
        restored = server.load_room(self.rid)
        server.ROOMS[self.rid] = restored
        _, replayed = self.legacy("cancel-period", cancel)
        self.assertEqual(replayed["request_receipt"], cancelled["request_receipt"])
        self.assertEqual(restored.market.actions_used("load_cement_002"), 2)

    def test_concurrent_same_key_commits_once(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier
        barrier = Barrier(2)
        # Use the current valid revision for the first arrival; the retry may be stale.
        _, current = self.world(self.rid, account=self.alice)
        self.body["revision"] = current["room"]["revision"]
        def submit_valid():
            barrier.wait(timeout=5)
            return self.world(self.rid, "orders", self.body, self.alice, method="POST")
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: submit_valid(), range(2)))
        self.assertEqual([r[0] for r in results], [200, 200])
        self.assertEqual(sorted(r[1]["request_replayed"] for r in results), [False, True])
        self.assertEqual(self.room.market.actions_used("load_cement_002"), 1)

    def test_finished_cache_restores_authoritative_receipts(self):
        import json
        from arena.finished_checkpoint import write_finished, read_finished
        _, first = self.action(self.rid, "orders", self.body, self.alice)
        while not self.room.finished:
            self.room.advance_tick()
        server.save_room(self.rid, self.room)
        path = server.ROOM_DATA / (self.rid + '.json')
        payload = json.loads(path.read_text(encoding="utf-8"))
        self.assertTrue(write_finished(self.room, path))
        fresh = server._room_from_archive(payload)
        recovered = read_finished(fresh, path, payload)
        self.assertEqual(lookup(recovered, 'load_cement_002', identity('world', 'orders', self.body)),
                         first['request_receipt'])
        self.assertTrue(recovered.finished)
