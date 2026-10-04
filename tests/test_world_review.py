"""Focused review-log and same-day practice checks for isolated world rooms."""
import tempfile
import unittest
from pathlib import Path

from worldpilot.web import _stores, handle_request, tick_clocks


class WorldReviewTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.data = Path(self.temp.name) / "world"
        _stores.clear()
        self.admin = {"username": "host", "role": "admin"}
        self.alice = {"username": "alice", "role": "member"}
        self.bob = {"username": "bob", "role": "member"}
        self.stranger = {"username": "outsider", "role": "member"}

    def tearDown(self):
        self.temp.cleanup()
        _stores.clear()

    def call(self, method, path, body=None, account=None):
        return handle_request(method, path, {}, body or {}, account or self.admin, self.data)

    def create(self, **options):
        status, value = self.call("POST", ["api", "world", "rooms"], options)
        self.assertEqual(status, 201, value)
        return value["room"]["id"], value

    def action(self, rid, name, body=None, account=None):
        _, snap = self.call("GET", ["api", "world", "rooms", rid], account=account)
        return self.call("POST", ["api", "world", "rooms", rid, name],
                         {"revision": snap["room"]["revision"], **(body or {})}, account)

    def test_published_observations_are_account_bound_and_both_sides_get_private_fill_log(self):
        rid, _ = self.create(scripted_opponent=False)
        self.action(rid, "claim", {"actor": "factory"}, self.alice)
        self.action(rid, "claim", {"actor": "hydro"}, self.bob)
        self.action(rid, "start")

        _, seller_view = self.call("GET", ["api", "world", "rooms", rid], account=self.bob)
        self.assertEqual(seller_view["public_world"]["step"], 0)
        self.assertEqual(seller_view["history"], [])
        self.assertEqual(seller_view["forecast"]["issued_step"], 0)
        seller_version = seller_view["observation_version"]
        status, _ = self.action(rid, "orders", {"side": "sell", "hour": 0,
                           "quantity_mwh": 1, "price_yuan_per_mwh": 280,
                           "observation_version": seller_version}, self.bob)
        self.assertEqual(status, 200)

        _, seller_view = self.call("GET", ["api", "world", "rooms", rid], account=self.bob)
        _, buyer_view = self.call("GET", ["api", "world", "rooms", rid], account=self.alice)
        buyer_version = buyer_view["observation_version"]
        status, buyer_view = self.action(rid, "orders", {"side": "buy", "hour": 0,
                                    "quantity_mwh": 1, "price_yuan_per_mwh": 284,
                                    "observation_version": buyer_version}, self.alice)
        self.assertEqual(status, 200)
        buyer_events = buyer_view["review"]["events"]
        buyer_trade = next(event for event in buyer_events if event["event_type"] == "trade")
        self.assertEqual(buyer_trade["observation_ref"]["source"], "published_snapshot")
        self.assertFalse(buyer_trade["proof_of_read"])
        self.assertTrue(buyer_trade["occurred_at_utc"].endswith("Z"))

        _, seller_view = self.call("GET", ["api", "world", "rooms", rid], account=self.bob)
        seller_trade = next(event for event in seller_view["review"]["events"]
                            if event["event_type"] == "trade")
        self.assertEqual(seller_trade["action_context"], "passive_fill")
        self.assertEqual(seller_trade["observation_ref"]["source"], "published_snapshot")
        self.assertEqual(seller_trade["side"], "sell")
        self.assertNotIn("alice", str(seller_trade).lower())
        self.assertEqual(seller_trade["observation"]["own_state"]["trades"], [])
        self.assertEqual(seller_trade["observation"]["own_state"]["orders"][0]["status"], "open")
        self.assertEqual(seller_view["own"]["trades"][0]["id"], seller_trade["trade_id"])
        self.assertEqual(seller_view["own"]["orders"][0]["status"], "filled")
        self.assertTrue(all(event["actor"] == "factory" for event in buyer_events))

        # A valid token from another account does not block the order and is not
        # attributed to this participant's published snapshot.
        status, _ = self.action(rid, "orders", {"side": "sell", "hour": 1,
                           "quantity_mwh": 1, "price_yuan_per_mwh": 280,
                           "observation_version": buyer_version}, self.bob)
        self.assertEqual(status, 200)
        _, seller_view = self.call("GET", ["api", "world", "rooms", rid], account=self.bob)
        reconstructed = next(event for event in seller_view["review"]["events"]
                             if event["event_type"] == "order" and event["hour"] == 1)
        self.assertEqual(reconstructed["observation_ref"]["source"], "server_reconstructed")

        self.action(rid, "advance", {"steps": 96})
        for account in (self.alice, self.bob):
            _, view = self.call("GET", ["api", "world", "rooms", rid], account=account)
            impacts = view["review"]["contract_impacts"]
            self.assertEqual(len(impacts), 1)
            self.assertAlmostEqual(sum(row["effect_yuan"] for row in impacts),
                                   view["own"]["totals"]["contract_effect_yuan"], places=6)
            self.assertAlmostEqual(impacts[0]["cash_without_this_contract_yuan"],
                                   view["own"]["totals"]["cash_yuan"] - impacts[0]["effect_yuan"], places=6)
        _stores.clear()
        _, restored = self.call("GET", ["api", "world", "rooms", rid], account=self.alice)
        self.assertEqual(restored["review"]["events"], buyer_events)

    def test_observation_version_survives_pure_clock_ticks_but_changes_on_delivery(self):
        rid, _ = self.create(clock={"mode": "manual", "trading_seconds": 60})
        self.action(rid, "claim", {"actor": "factory"}, self.alice)
        self.action(rid, "start")
        _, before = self.call("GET", ["api", "world", "rooms", rid], account=self.alice)
        version = before["observation_version"]
        self.action(rid, "clock-step")
        _, after_clock = self.call("GET", ["api", "world", "rooms", rid], account=self.alice)
        self.assertEqual(after_clock["observation_version"], version)
        self.action(rid, "clock-pause")
        self.action(rid, "clock-end-trading")
        self.action(rid, "clock-step")
        _, after_delivery = self.call("GET", ["api", "world", "rooms", rid], account=self.alice)
        self.assertNotEqual(after_delivery["observation_version"], version)
        self.assertEqual(after_delivery["public_world"]["step"], 1)

    def test_retry_is_private_idempotent_same_seed_and_compares_replayed_strategy(self):
        rid, _ = self.create(seed=51, scenario="light_load", scripted_opponent=False,
                             clock={"mode": "manual", "trading_seconds": 60})
        self.action(rid, "claim", {"actor": "factory"}, self.alice)
        self.action(rid, "claim", {"actor": "hydro"}, self.bob)
        self.action(rid, "start")
        self.action(rid, "advance", {"steps": 96})

        status, child = self.action(rid, "retry")
        self.assertEqual(status, 201, child)
        child_id = child["room"]["id"]
        self.assertTrue(child["room"]["practice"])
        self.assertEqual(child["room"]["parent_room_id"], rid)
        self.assertEqual(child["room"]["steps"], 0)
        self.assertEqual(child["own"]["orders"], [])
        self.assertEqual(child["own"]["trades"], [])
        self.assertEqual(child["review"]["events"], [])
        self.assertEqual(child["forecast"]["issued_step"], 0)
        self.assertEqual(child["history"], [])
        status, duplicate = self.action(rid, "retry")
        self.assertEqual(status, 200)
        self.assertEqual(duplicate["room"]["id"], child_id)
        _, source_again = self.call("GET", ["api", "world", "rooms", rid], account=self.bob)
        self.assertEqual(source_again["review"]["retry"]["room_id"], child_id)
        self.assertEqual(source_again["review"]["retry"]["state"], "created")
        self.assertEqual(self.call("GET", ["api", "world", "rooms", child_id], account=self.stranger)[0], 403)
        self.assertEqual(self.call("POST", ["api", "world", "rooms", child_id, "claim"],
                                   {"revision": 0, "actor": "solar"}, self.stranger)[0], 403)

        self.action(child_id, "start")
        _, child_member = self.call("GET", ["api", "world", "rooms", child_id], account=self.alice)
        status, _ = self.action(child_id, "plan", {"factory_mw": 10,
                           "observation_version": child_member["observation_version"]}, self.alice)
        self.assertEqual(status, 200)
        self.action(child_id, "advance", {"steps": 96})
        _, completed = self.call("GET", ["api", "world", "rooms", child_id], account=self.alice)
        comparison = completed["review"]["comparison"]
        self.assertEqual(comparison["parent_room_id"], rid)
        self.assertEqual(comparison["previous"]["plan"]["factory_mw"], 20)
        self.assertEqual(comparison["current"]["plan"]["factory_mw"], 10)
        self.assertEqual(comparison["previous"]["produced"], 480)
        self.assertNotEqual(comparison["previous"]["produced"], comparison["current"]["produced"])
        self.assertIn("difference_cash_yuan", comparison)

        store = _stores[str(self.data.resolve())]
        parent_rows = store.rooms[rid]["session"].world.rows
        child_rows = store.rooms[child_id]["session"].world.rows
        self.assertEqual([(r["cloud"], r["wind_factor"]) for r in parent_rows],
                         [(r["cloud"], r["wind_factor"]) for r in child_rows])

    def test_save_failure_keeps_order_and_audit_log_atomic(self):
        rid, _ = self.create(scripted_opponent=True)
        self.action(rid, "claim", {"actor": "factory"}, self.alice)
        self.action(rid, "start")
        _, view = self.call("GET", ["api", "world", "rooms", rid], account=self.alice)
        store = _stores[str(self.data.resolve())]
        original = store.save
        store.save = lambda *args: (_ for _ in ()).throw(OSError("disk unavailable"))
        try:
            status, _ = self.call("POST", ["api", "world", "rooms", rid, "orders"],
                                  {"revision": view["room"]["revision"], "side": "buy", "hour": 0,
                                   "quantity_mwh": 1, "price_yuan_per_mwh": 284,
                                   "observation_version": view["observation_version"]}, self.alice)
        finally:
            store.save = original
        self.assertEqual(status, 503)
        _, unchanged = self.call("GET", ["api", "world", "rooms", rid], account=self.alice)
        self.assertEqual(unchanged["review"]["events"], [])
        self.assertEqual(unchanged["own"]["trades"], [])
        self.assertEqual(unchanged["room"]["revision"], view["room"]["revision"])

    def test_retry_save_failure_does_not_advance_order_or_publish_child(self):
        rid, _ = self.create(scripted_opponent=False)
        self.action(rid, "claim", {"actor": "factory"}, self.alice)
        self.action(rid, "start")
        self.action(rid, "advance", {"steps": 96})
        store = _stores[str(self.data.resolve())]
        before_order = store.next_order
        original = store.save
        store.save = lambda *args: (_ for _ in ()).throw(OSError("disk unavailable"))
        try:
            status, _ = self.action(rid, "retry")
        finally:
            store.save = original
        self.assertEqual(status, 503)
        self.assertEqual(store.next_order, before_order)
        self.assertFalse(any(entry["room"].get("parent_room_id") == rid
                             for entry in store.rooms.values()))
        status, child = self.action(rid, "retry")
        self.assertEqual(status, 201)
        self.assertNotEqual(child["room"]["id"], rid)

    def test_battery_room_does_not_offer_a_retry(self):
        rid, _ = self.create(scripted_opponent=False)
        self.action(rid, "claim", {"actor": "battery"}, self.alice)
        self.action(rid, "start")
        self.action(rid, "advance", {"steps": 96})
        _, view = self.call("GET", ["api", "world", "rooms", rid])
        self.assertFalse(view["review"]["retry"]["allowed"])
        self.assertEqual(view["review"]["retry"]["state"], "not_available")
        self.assertEqual(self.action(rid, "retry")[0], 409)


if __name__ == "__main__":
    unittest.main()
