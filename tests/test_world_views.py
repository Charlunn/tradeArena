"""Privacy scopes, dated projections, and decision observation coverage."""
from copy import deepcopy

import arena.server as server
from tests.unified_fixture import WorldAPITestCase


class WorldViewTests(WorldAPITestCase):
    def assert_no_internal_physics(self, value):
        forbidden = {"seed", "scenario", "created_order", "private_factory",
                     "available_mw", "generation_mw", "requested_mw",
                     "unserved_mw", "meters_mwh", "before", "after",
                     "controls", "claims", "plans", "rows", "config",
                     "audit", "accounts", "factory_task_units"}
        if isinstance(value, dict):
            self.assertFalse(forbidden & value.keys(), forbidden & value.keys())
            for child in value.values():
                self.assert_no_internal_physics(child)
        elif isinstance(value, list):
            for child in value:
                self.assert_no_internal_physics(child)

    def test_nested_member_projections_keep_economic_fields_in_enterprise_only(self):
        rid, _ = self.create_room()
        self.start(rid)
        self.action(rid, "advance", {"steps": 1})
        for account in (self.alice, self.bob, self.admin):
            snapshots = {}
            for view in ("public", "trade", "enterprise", None):
                status, value = self.world(rid, account=account, view=view)
                self.assertEqual(status, 200, value)
                self.assert_no_internal_physics(value)
                self.assertTrue({"rules_version", "clock", "practice", "completed"}
                                <= value["room"].keys())
                self.assertEqual(value["account"]["role"] in {"admin", "super_admin"},
                                 account is self.admin)
                snapshots[view] = value
            self.assertFalse({"own", "review", "result", "book"} & snapshots["public"].keys())
            trade = snapshots["trade"]
            if account is self.admin:
                self.assertNotIn("own", trade)
                self.assertNotIn("own", snapshots["enterprise"])
            else:
                self.assertEqual(set(trade["own"]), {"actor", "name", "side", "kind",
                    "archetype", "actions_used", "actions_remaining", "orders", "trades"})
                self.assertFalse({"resources", "production", "ledger", "plan", "totals"}
                                 & trade["own"].keys())
                self.assertNotIn("book", snapshots["enterprise"])
                if account is self.bob:
                    self.assertIsNone(snapshots["enterprise"]["own"]["production"])
                    self.assertNotIn("factory_mw", str(snapshots["enterprise"]["own"]))
        status, projected = self.action(rid, "plan", {"mode": "avoid_peak"},
                                        self.alice, view="enterprise")
        self.assertEqual(status, 200, projected)
        self.assertIn("production", projected["own"])
        self.assertNotIn("book", projected)

    def test_organizer_view_is_explicit_and_denial_cannot_mutate(self):
        rid, room = self.create_room()
        status, privileged = self.world(rid, view="organizer")
        self.assertEqual(status, 200)
        self.assertEqual(privileged["organizer"]["config"]["seed"], 73)
        self.assertEqual(privileged["organizer"]["claims"], {
            "alice": "load_cement_002", "bob": "gen_hydro_001"})
        self.assertIn("production", privileged["organizer"]["state"])
        before_commands = deepcopy(room.commands)
        before_rows = deepcopy(room.physical.rows)
        for account in (self.alice, self.bob, self.outsider):
            self.assertEqual(self.world(rid, account=account, view="organizer")[0], 403)
        self.assertEqual(self.world(rid, account=self.alice, view="peer")[0], 400)
        self.assertEqual(before_commands, server.ROOMS[rid].commands)
        self.assertEqual(before_rows, server.ROOMS[rid].physical.rows)

    def test_client_observations_are_account_bound_and_reconstructed_when_foreign(self):
        rid, room = self.create_room()
        self.start(rid)
        _, buyer = self.world(rid, account=self.alice, view="trade")
        status, ordered = self.action(rid, "orders", {"side": "buy", "hour": 0,
            "quantity_mwh": .01, "price_yuan_per_mwh": 200,
            "observation_version": buyer["observation_version"]}, self.alice,
            view="trade")
        self.assertEqual(status, 200, ordered)
        _, enterprise = self.world(rid, account=self.alice, view="enterprise")
        event = enterprise["review"]["events"][-1]
        self.assertEqual(event["kind"], "orders")
        observed = event["observation"]
        self.assertEqual(observed["visibility"], "client_referenced_server_snapshot")
        self.assertNotIn("client_snapshot", observed)
        self.assertEqual(event["observation_ref"]["version"], buyer["observation_version"])
        status, exported = self.world(rid, "review-export", account=self.alice, view="enterprise")
        self.assertEqual(status, 200, exported)
        original = next(row for row in exported["review"]["events"] if row["id"] == event["id"])
        self.assertEqual(original["observation"]["client_snapshot"],
                         {key: value for key, value in buyer.items()
                          if key != "observation_version"})
        self.assertEqual(event["intent"]["side"], "buy")
        _, public = self.world(rid, account=self.alice, view="public")
        # Public snapshots carry no account state and no terminal observation
        # token. The source test above verifies the exact member-specific view.
        self.assertNotEqual(public.get("observation_version"), buyer["observation_version"])
        status, _ = self.action(rid, "orders", {"side": "sell", "hour": 1,
            "quantity_mwh": .01, "price_yuan_per_mwh": 180,
            "observation_version": buyer["observation_version"]}, self.bob)
        self.assertEqual(status, 200)
        _, latest = self.world(rid, account=self.bob, view="enterprise")
        self.assertEqual(latest["review"]["events"][-1]["observation"]["visibility"],
                         "server_reconstructed_client_snapshot_unavailable")

    def test_forecast_is_issued_snapshot_and_public_history_uses_only_committed_rows(self):
        rid, room = self.create_room(scenario="outage")
        self.start(rid)
        _, initial = self.world(rid, account=self.alice, view="public")
        issued = initial["forecast"]
        self.assertEqual(issued["kind"], "uncalibrated_noiseless_weather_drift")
        start_step = initial["public_world"]["step"]
        self.assertEqual(start_step, 40)
        before_rows = deepcopy(room.physical.rows)
        self.assertTrue(all(point["step"] >= issued["issued_step"]
                            for point in issued["points"]))
        for _ in range(2):
            self.action(rid, "advance", {"steps": 96})
        _, later = self.world(rid, account=self.alice, view="public")
        self.assertEqual(later["forecast"]["issued_step"], later["public_world"]["step"])
        self.assertEqual(later["public_world"]["step"], room.physical.step)
        self.assertLessEqual(len(later["history"]), room.physical.step)
        self.assertGreater(len(room.physical.rows), len(before_rows))
        self.assertTrue(all(row["published_step"] <= room.physical.step
                            for row in later["public_world"]["public_notices"]))
        organizer = self.world(rid, view="organizer")[1]
        self.assertEqual(organizer["organizer"]["row_count"], room.physical.step)
        self.assertEqual(organizer["organizer"]["rows"], room.physical.rows[-4:])

    def test_reading_views_and_pausing_clock_leave_economics_replayable(self):
        rid, room = self.create_room(clock={"mode": "manual", "trading_seconds": 60})
        self.start(rid)
        self.action(rid, "advance", {"steps": 1})
        before_commands = deepcopy(server.ROOMS[rid].commands)
        before_rows = deepcopy(server.ROOMS[rid].physical.rows)
        _, company = self.world(rid, account=self.alice, view="enterprise")
        revision = company["room"]["revision"]
        for view in ("public", "trade", "enterprise", "organizer", None):
            status, value = self.world(rid, view=view)
            self.assertEqual(status, 200)
            self.assertEqual(value["room"]["revision"], revision)
        self.action(rid, "clock-pause", view="organizer")
        self.assertEqual(before_commands, server.ROOMS[rid].commands)
        self.assertEqual(before_rows, server.ROOMS[rid].physical.rows)
        restored = server.load_room(rid)
        self.assertEqual(restored.physical.rows, room.physical.rows)
        self.assertEqual(restored.clock.phase, "trading")
        self.assertFalse(restored.clock.running)


if __name__ == "__main__":
    import unittest
    unittest.main()
