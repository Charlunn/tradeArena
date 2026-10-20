"""World clock deadlines, physical ticks, permissions, and replay cursor checks."""
import json
from time import monotonic
from unittest.mock import patch

import arena.server as server
from arena.room import TrainingRoom
from tests.unified_fixture import WorldAPITestCase


class WorldClockTests(WorldAPITestCase):
    def setUp(self):
        super().setUp()
        self.rid, self.room = self.create_room(
            clock={"mode": "timed", "trading_seconds": 60})
        self.room_path = ["api", "world", "rooms", self.rid]
        self.action(self.rid, "start")
        self.room.clock.pause()
        server.save_room(self.rid, self.room)

    def deadline(self, seconds_ago=1000):
        clock = self.room.clock
        clock.sync("trading", 19)
        clock.resume()
        clock._anchor = monotonic() - seconds_ago

    def test_expired_trading_deadline_advances_physics_before_rejecting_order(self):
        for _ in range(19):
            self.assertEqual(self.action(self.rid, "advance", {"steps": 1})[0], 200)
        self.deadline()
        before_revision = len(self.room.commands) + len(self.room.market.events)
        before_physical = self.room.physical.step
        status, response = self.world(self.rid, "orders", {
            "revision": before_revision, "side": "buy", "hour": 0,
            "quantity_mwh": .01, "price_yuan_per_mwh": 284}, self.alice,
            method="POST")
        self.assertEqual(status, 400)
        self.assertIn("not open for trading", response["error"])
        self.assertEqual(server.ROOMS[self.rid].clock.phase, "delivery")
        self.assertFalse(server.ROOMS[self.rid].clock.running)
        self.assertEqual(server.ROOMS[self.rid].physical.step, before_physical + 1)
        self.assertEqual(server.ROOMS[self.rid].market.actions_used("load_cement_002"), 0)
        status, response = self.action(self.rid, "orders", {
            "side": "buy", "hour": 0, "quantity_mwh": .01,
            "price_yuan_per_mwh": 100}, self.alice)
        self.assertEqual(status, 400)
        self.assertIn("not open for trading", response["error"])

    def test_clock_tick_changes_physical_revision_and_is_not_a_free_prep_step(self):
        before_revision = len(self.room.commands) + len(self.room.market.events)
        before_physical = self.room.physical.step
        self.assertEqual(self.action(self.rid, "clock-step")[0], 200)
        self.assertEqual(self.room.physical.step, before_physical + 1)
        self.assertEqual(len(self.room.commands) + len(self.room.market.events),
                         before_revision + 1)
        self.assertEqual(self.room.current_point, 41)

    def test_live_trade_accepts_stale_revision_but_plan_rejects_it(self):
        revision = len(self.room.commands) + len(self.room.market.events)
        status, _ = self.world(self.rid, "orders", {"revision": revision,
            "side": "buy", "hour": 0, "quantity_mwh": .01,
            "price_yuan_per_mwh": 200}, self.alice, method="POST")
        self.assertEqual(status, 200)
        status, response = self.world(self.rid, "orders", {"revision": revision,
            "side": "sell", "hour": 0, "quantity_mwh": .01,
            "price_yuan_per_mwh": 200}, self.bob, method="POST")
        self.assertEqual(status, 200, response)
        self.assertEqual(self.room.market.actions_used("load_cement_002"), 1)
        self.assertEqual(self.room.market.actions_used("gen_hydro_001"), 1)
        before = len(self.room.commands)
        status, response = self.world(self.rid, "plan", {"revision": revision,
            "available_fraction": .5}, self.bob, method="POST")
        self.assertEqual(status, 409)
        self.assertEqual(response["error"], "stale revision")
        self.assertEqual(len(self.room.commands), before)

    def test_physical_delivery_tick_invalidates_old_revision_and_member_cannot_control_phase(self):
        self.assertEqual(self.action(self.rid, "clock-end-trading", account=self.alice)[0], 403)
        self.assertEqual(self.action(self.rid, "clock-end-trading")[0], 200)
        revision = len(self.room.commands) + len(self.room.market.events)
        self.assertEqual(self.room.clock.phase, "delivery")
        self.assertEqual(self.action(self.rid, "clock-step")[0], 200)
        self.assertEqual(self.room.physical.step, 61)
        status, response = self.world(self.rid, "plan", {"revision": revision,
            "available_fraction": .5}, self.alice, method="POST")
        self.assertEqual(status, 409)
        self.assertEqual(response["error"], "stale revision")

    def test_restore_pauses_clock_and_replays_physical_cursor(self):
        before = self.room.physical.step
        self.assertEqual(self.action(self.rid, "clock-step")[0], 200)
        self.room.clock.resume()
        server.save_room(self.rid, self.room)
        restored = server.load_room(self.rid)
        self.assertFalse(restored.clock.running)
        self.assertEqual(restored.physical.step, before + 1)
        self.assertEqual(restored.physical.rows, self.room.physical.rows)

    def test_failed_background_physical_step_does_not_publish(self):
        self.action(self.rid, "clock-end-trading")
        before_rows = list(self.room.physical.rows)
        before_point = self.room.current_point
        with patch.object(TrainingRoom, "advance_tick", side_effect=RuntimeError("failed")):
            status, _ = self.action(self.rid, "clock-step")
        self.assertEqual(status, 503)
        self.assertEqual(self.room.current_point, before_point)
        self.assertEqual(self.room.physical.rows, before_rows)
        self.assertFalse(self.room.clock.running)
        self.assertEqual(self.room.clock.error, "RuntimeError")

    def test_deadline_save_failure_blocks_order_without_consuming_action(self):
        self.deadline()
        with patch("arena.server.save_room", side_effect=OSError("disk full")):
            status, _ = self.world(self.rid, "orders", {
                "revision": len(self.room.commands) + len(self.room.market.events),
                "side": "buy", "hour": 0, "quantity_mwh": .01,
                "price_yuan_per_mwh": 284}, self.alice, method="POST")
        self.assertEqual(status, 503)
        self.assertEqual(self.room.market.actions_used("load_cement_002"), 0)

    def test_mismatched_clock_cursor_is_rejected_on_replay(self):
        path = server.ROOM_DATA / f"{self.rid}.json"
        raw = json.loads(path.read_text(encoding="utf-8"))
        raw["clock_cursor"]["current_point"] = 90
        path.write_text(json.dumps(raw), encoding="utf-8")
        with self.assertRaises((ValueError, RuntimeError)):
            server.load_room(self.rid)

    def test_archived_claimed_completion_must_match_replayed_physics(self):
        path = server.ROOM_DATA / f"{self.rid}.json"
        raw = json.loads(path.read_text(encoding="utf-8"))
        raw["clock_cursor"]["current_point"] = 96
        raw["clock_cursor"]["finished"] = True
        path.write_text(json.dumps(raw), encoding="utf-8")
        with self.assertRaises((ValueError, RuntimeError)):
            server.load_room(self.rid)


if __name__ == "__main__":
    import unittest
    unittest.main()
