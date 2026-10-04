"""Managed world API permission, replay, atomicity and lifecycle coverage."""
from copy import deepcopy
from unittest.mock import patch

import arena.server as server
from arena.physical_world import PhysicalWorld
from tests.unified_fixture import WorldAPITestCase


class WorldWebTests(WorldAPITestCase):
    def test_managed_start_requires_a_claim_without_publishing_physics(self):
        rid, room = self.create_room(assignments={})
        commands = deepcopy(room.commands)
        status, _ = self.action(rid, "start")
        self.assertEqual(status, 400)
        self.assertFalse(room.started)
        self.assertEqual(room.commands, commands)
        self.assertEqual(room.physical.rows, [])
        self.assertEqual(room.interval_ledger, [])
        self.assertFalse(server.load_room(rid).started)
        # The rejected start leaves self-selection available, then the same
        # managed room can start normally with its claimed participant.
        self.assertEqual(self.action(rid, "claim", {"actor": "vpp_001"}, self.selfie)[0], 200)
        self.assertEqual(self.action(rid, "start")[0], 200)
        self.assertTrue(room.started)
        self.assertEqual(len(room.physical.rows), 40)

    def test_assigned_seats_are_account_scoped_and_private_state_is_projected(self):
        rid, room = self.create_room()
        status, alice = self.world(rid, account=self.alice)
        self.assertEqual(status, 200)
        self.assertEqual(alice["viewer"]["actor"], "load_cement_002")
        self.assertIn("production", alice["own"])
        self.assertNotIn("private_factory", alice["public_world"])
        self.assertEqual(self.action(rid, "start")[0], 200)
        self.assertEqual(self.world(rid, account=self.outsider)[0], 403)
        # A member cannot control physical time, even when it sends an admin
        # looking actor identifier in the request.
        self.assertEqual(self.action(rid, "advance", {"steps": 1}, self.alice)[0], 403)
        self.assertEqual(room.current_point, 40)

    def test_self_selection_requires_self_mode_and_uses_real_seat_id(self):
        rid, _ = self.create_room(assignments={})
        self.assertEqual(self.action(rid, "claim", {"actor": "factory"}, self.alice)[0], 403)
        status, view = self.action(rid, "claim", {"actor": "vpp_001"}, self.selfie)
        self.assertEqual(status, 200, view)
        self.assertEqual(view["viewer"]["actor"], "vpp_001")

    def test_unknown_action_fields_and_actor_spoof_are_rejected(self):
        rid, _ = self.create_room()
        self.start(rid)
        status, before = self.world(rid, account=self.alice)
        self.assertEqual(status, 200)
        body = {"revision": before["room"]["revision"], "side": "buy",
                "hour": 0, "quantity_mwh": 1,
                "price_yuan_per_mwh": 200, "actor": "gen_hydro_001"}
        status, _ = self.world(rid, "orders", body, self.alice, method="POST")
        self.assertEqual(status, 400)
        self.assertEqual(self.store().market.actions_used("load_cement_002"), 0)
        self.assertEqual(self.store().market.actions_used("gen_hydro_001"), 0)
        status, _ = self.world(rid, "orders", {**body, "actor": None, "unknown": 1},
                               self.alice, method="POST")
        self.assertEqual(status, 400)

    def test_stale_revision_quantity_limits_and_atomic_cross_seat_match_replay(self):
        rid, room = self.create_room()
        self.start(rid)
        before = self.world(rid, account=self.alice)[1]
        version = before["observation_version"]
        status, _ = self.action(rid, "orders", {"side": "sell", "hour": 11,
                              "quantity_mwh": 1, "price_yuan_per_mwh": 284}, self.alice)
        self.assertEqual(status, 400)  # assigned industrial seat is a buyer
        status, _ = self.action(rid, "orders", {"side": "buy", "hour": 11,
                              "quantity_mwh": 1000, "price_yuan_per_mwh": 284}, self.alice)
        self.assertEqual(status, 400)
        status, _ = self.world(rid, "orders", {"revision": before["room"]["revision"] - 1,
                              "side": "buy", "hour": 11, "quantity_mwh": 1,
                              "price_yuan_per_mwh": 284}, self.alice, method="POST")
        self.assertEqual(status, 409)

        status, _ = self.action(rid, "orders", {"side": "sell", "hour": 11,
                              "quantity_mwh": .01, "price_yuan_per_mwh": 200}, self.bob)
        self.assertEqual(status, 200)
        status, filled = self.action(rid, "orders", {"side": "buy", "hour": 11,
                                 "quantity_mwh": .01, "price_yuan_per_mwh": 220,
                                 "observation_version": version}, self.alice)
        self.assertEqual(status, 200)
        self.assertTrue(filled["own"]["trades"])
        self.assertEqual(filled["own"]["trades"][0]["period"], 11)
        restored = server.load_room(rid)
        self.assertEqual(restored.market.events, room.market.events)
        self.assertEqual(restored.market.trades, room.market.trades)
        server.ROOMS[rid] = restored
        self.assertEqual(self.world(rid, account=self.alice)[1]["own"]["trades"],
                         filled["own"]["trades"])

    def test_failed_physics_keeps_physical_candidate_unpublished(self):
        rid, room = self.create_room()
        self.start(rid)
        rows_before = deepcopy(room.physical.rows)
        state_before = deepcopy(room.physical.generator_state)
        with patch.object(PhysicalWorld, "commit", side_effect=RuntimeError("solver failed")):
            status, _ = self.action(rid, "advance", {"steps": 1})
        self.assertEqual(status, 503)
        current = server.ROOMS[rid]
        self.assertEqual(current.current_point, 40)
        self.assertEqual(current.physical.rows, rows_before)
        self.assertEqual(current.physical.generator_state, state_before)
        self.assertEqual(current.clock.error, "RuntimeError")

    def test_delivery_settlement_and_scenario_inputs_are_replayable(self):
        rid, room = self.create_room(scenario="outage")
        self.start(rid)
        self.assertEqual(room.physical.step, 40)
        # A one-day horizon spans the 40-point lead-in plus three 96-interval
        # physical days through the assigned delivery date.
        for _ in range(3):
            status, _ = self.action(rid, "advance", {"steps": 96})
            self.assertEqual(status, 200)
        self.assertTrue(room.finished)
        self.assertEqual(len(room.physical.rows), 288)
        self.assertEqual(len(room.settlements["load_cement_002"]), 3)
        self.assertTrue(all(row["generation_bounds"]["gen_thermal_001"][1] == 0
                            for row in room.physical.rows[40:64]))
        _, view = self.world(rid, account=self.alice)
        self.assertEqual(len(view["own"]["ledger"]), 288)
        self.assertIn("cash_yuan", view["own"]["totals"])
        replay = server.load_room(rid)
        self.assertEqual(replay.physical.rows, room.physical.rows)
        self.assertEqual(replay.settlements, room.settlements)

    def test_failed_save_does_not_publish_started_room(self):
        rid, room = self.create_room()
        before_commands = deepcopy(room.commands)
        before_rows = deepcopy(room.physical.rows)
        with patch("arena.server.save_room", side_effect=OSError("disk unavailable")):
            status, _ = self.action(rid, "start")
        self.assertEqual(status, 503)
        self.assertEqual(room.commands, before_commands)
        self.assertEqual(room.physical.rows, before_rows)
        self.assertFalse(room.started)
        self.assertEqual(self.world(rid)[1]["room"]["revision"], 2)


if __name__ == "__main__":
    import unittest
    unittest.main()
