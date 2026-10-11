"""Decision evidence, atomic saves and VPP practice replay coverage."""
from copy import deepcopy
from unittest.mock import patch

import arena.server as server
from tests.unified_fixture import WorldAPITestCase


class WorldReviewTests(WorldAPITestCase):
    def test_published_observations_are_account_bound_and_both_sides_log_fills(self):
        rid, room = self.create_room(npc_enabled=False)
        self.start(rid)
        _, buyer_before = self.world(rid, account=self.alice, view="trade")
        _, seller_before = self.world(rid, account=self.bob, view="trade")
        self.assertEqual(buyer_before["public_world"]["step"], 40)
        self.assertEqual(len(buyer_before["history"]), room.physical.step)
        status, _ = self.action(rid, "orders", {"side": "sell", "hour": 0,
            "quantity_mwh": .01, "price_yuan_per_mwh": 180,
            "observation_version": seller_before["observation_version"]}, self.bob)
        self.assertEqual(status, 200)
        status, filled = self.action(rid, "orders", {"side": "buy", "hour": 0,
            "quantity_mwh": .01, "price_yuan_per_mwh": 200,
            "observation_version": buyer_before["observation_version"]}, self.alice)
        self.assertEqual(status, 200)
        buyer_trade = next(event for event in filled["review"]["events"]
                           if event["kind"] == "orders")
        self.assertEqual(buyer_trade["observation"]["visibility"],
                         "client_referenced_server_snapshot")
        self.assertNotIn("client_snapshot", buyer_trade["observation"])
        self.assertEqual(buyer_trade["observation_ref"]["version"], buyer_before["observation_version"])
        status, exported = self.world(rid, "review-export", account=self.alice, view="enterprise")
        self.assertEqual(status, 200, exported)
        original = next(event for event in exported["review"]["events"] if event["id"] == buyer_trade["id"])
        self.assertIn("client_snapshot", original["observation"])
        self.assertIn("recorded_at", buyer_trade)

        _, seller_view = self.world(rid, account=self.bob)
        seller_trade = next(event for event in seller_view["review"]["events"]
                            if event["kind"] == "orders")
        self.assertEqual(seller_trade["intent"]["side"], "sell")
        self.assertNotIn("alice", str(seller_trade).lower())
        self.assertTrue(seller_view["own"]["trades"])
        self.assertEqual(seller_view["own"]["orders"][0]["status"], "filled")
        self.assertTrue(all(event["seat_id"] == "load_cement_002"
                            for event in filled["review"]["events"]))

        status, _ = self.action(rid, "orders", {"side": "sell", "hour": 1,
            "quantity_mwh": .01, "price_yuan_per_mwh": 180,
            "observation_version": buyer_before["observation_version"]}, self.bob)
        self.assertEqual(status, 200)
        _, seller_after = self.world(rid, account=self.bob)
        reconstructed = next(event for event in seller_after["review"]["events"]
                             if event.get("kind") == "orders" and
                             event.get("intent", {}).get("hour") == 1)
        self.assertEqual(reconstructed["observation"]["visibility"],
                         "server_reconstructed_client_snapshot_unavailable")
        server.ROOMS[rid] = server.load_room(rid)
        self.assertEqual(self.world(rid, account=self.alice)[1]["review"]["events"],
                         filled["review"]["events"])

    def test_pure_clock_settings_do_not_change_observation_but_delivery_does(self):
        rid, room = self.create_room(clock={"mode": "manual", "trading_seconds": 60})
        self.start(rid)
        _, before = self.world(rid, account=self.alice, view="trade")
        version = before["observation_version"]
        self.action(rid, "clock-pause")
        _, after_pause = self.world(rid, account=self.alice, view="trade")
        self.assertEqual(after_pause["observation_version"], version)
        self.action(rid, "clock-end-trading")
        self.action(rid, "clock-step")
        _, after_delivery = self.world(rid, account=self.alice, view="trade")
        self.assertNotEqual(after_delivery["observation_version"], version)
        self.assertEqual(after_delivery["public_world"]["step"], 61)

    def finish_horizon(self, rid):
        for _ in range(3):
            status, result = self.action(rid, "advance", {"steps": 96})
            self.assertEqual(status, 200, result)

    def test_vpp_storage_plan_is_supported_in_same_authority_practice_room(self):
        rid, source = self.create_room(assignments={"alice": "vpp_001"}, seed=51,
            scenario="light_load", clock={"mode": "manual", "trading_seconds": 60})
        self.start(rid)
        self.action(rid, "plan", {"battery_mw": 0}, self.alice)
        self.finish_horizon(rid)
        _, parent = self.world(rid, account=self.alice)
        self.assertTrue(parent["room"]["completed"])
        self.assertEqual(parent["review"]["retry"]["state"], "available")

        status, child = self.action(rid, "retry")
        self.assertEqual(status, 201, child)
        child_id = child["room"]["id"]
        _, child_member = self.world(child_id, account=self.alice)
        child = child_member
        self.assertTrue(child["room"]["practice"])
        self.assertEqual(child["room"]["parent_room_id"], rid)
        self.assertEqual(child["room"]["steps"], 0)
        self.assertEqual(child["own"]["orders"], [])
        self.assertEqual(child["review"]["events"], [])
        self.assertEqual(self.world(child_id, account=self.outsider)[0], 403)
        self.assertEqual(self.action(child_id, "start")[0], 200)
        before_rows = deepcopy(server.ROOMS[child_id].physical.rows)
        status, changed = self.action(child_id, "plan", {"battery_mw": 1}, self.alice)
        self.assertEqual(status, 200, changed)
        self.assertEqual(changed["own"]["plan"]["battery_mw"], 1)
        # A plan changes future storage dispatch, never already committed rows.
        self.assertEqual(server.ROOMS[child_id].physical.rows[:40], before_rows[:40])
        for _ in range(3):
            self.action(child_id, "advance", {"steps": 96})
        _, completed = self.world(child_id, account=self.alice)
        self.assertTrue(completed["room"]["completed"])
        self.assertEqual(completed["review"]["comparison"]["parent_room_id"], rid)
        source_rows = server.ROOMS[rid].physical.rows
        child_rows = server.ROOMS[child_id].physical.rows
        self.assertEqual([(r["cloud"], r["wind_factor"]) for r in source_rows],
                         [(r["cloud"], r["wind_factor"]) for r in child_rows])

    def test_failed_order_save_keeps_order_and_decision_log_atomic(self):
        rid, room = self.create_room(npc_enabled=True)
        self.start(rid)
        _, view = self.world(rid, account=self.alice, view="trade")
        with patch("arena.server.save_room", side_effect=OSError("disk unavailable")):
            status, _ = self.world(rid, "orders", {"revision": view["room"]["revision"],
                "side": "buy", "hour": 0, "quantity_mwh": .01,
                "price_yuan_per_mwh": 200,
                "observation_version": view["observation_version"]}, self.alice,
                method="POST")
        self.assertEqual(status, 503)
        _, unchanged = self.world(rid, account=self.alice)
        self.assertEqual(unchanged["review"]["events"], [])
        self.assertEqual(unchanged["own"]["trades"], [])
        self.assertEqual(unchanged["room"]["revision"], view["room"]["revision"])


if __name__ == "__main__":
    import unittest
    unittest.main()
