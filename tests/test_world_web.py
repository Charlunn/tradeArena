"""Focused permission, isolation, and atomicity checks for world web adapter."""
import tempfile
import unittest
from pathlib import Path

from worldpilot.web import handle_request, _stores


class WorldWebTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.data = Path(self.temp.name) / "world"
        _stores.clear()
        self.admin = {"username": "admin", "name": "Admin", "role": "admin"}
        self.alice = {"username": "alice", "name": "Alice", "role": "member"}
        self.bob = {"username": "bob", "name": "Bob", "role": "member"}

    def tearDown(self): self.temp.cleanup(); _stores.clear()

    def call(self, method, parts, body=None, account=None, query=None):
        return handle_request(method, parts, query or {}, body or {}, account or self.admin, self.data)

    def create(self, scripted=False, scenario="normal"):
        status, value = self.call("POST", ["api", "world", "rooms"],
                                  {"seed": 20, "scenario": scenario, "scripted_opponent": scripted})
        self.assertEqual(status, 201, value)
        return value["room"]["id"], value

    def mutate(self, rid, action, actor, body, account):
        b = {"revision": self.call("GET", ["api", "world", "rooms", rid], account=account)[1]["room"]["revision"], **body}
        return self.call("POST", ["api", "world", "rooms", rid, action], b, account)

    def test_claim_role_ownership_and_private_snapshot(self):
        rid, _ = self.create()
        self.assertEqual(self.mutate(rid, "claim", "alice", {"actor": "factory"}, self.alice)[0], 200)
        status, _ = self.mutate(rid, "claim", "bob", {"actor": "factory"}, self.bob)
        self.assertEqual(status, 409)
        _, response = self.call("GET", ["api", "world", "rooms", rid], account=self.bob)
        self.assertIsNone(response["own"]["actor"])
        self.assertNotIn("private_factory", response["public_world"])
        _, factory_view = self.call("GET", ["api", "world", "rooms", rid], account=self.alice)
        self.assertNotIn("private_factory", factory_view["public_world"])
        self.assertEqual(factory_view["own"]["production"]["task_units"], 1680)
        self.mutate(rid, "start", None, {}, self.admin)
        self.assertEqual(self.call("GET", ["api", "world", "rooms", rid], account=self.bob)[0], 403)
        self.assertEqual(self.call("POST", ["api", "world", "rooms", rid, "advance"],
                                   {"revision": 2, "steps": 1}, self.alice)[0], 403)

    def test_revision_quantity_and_no_actor_spoof(self):
        rid, _ = self.create(scripted=True)
        self.assertEqual(self.mutate(rid, "claim", None, {"actor": "factory"}, self.alice)[0], 200)
        self.assertEqual(self.mutate(rid, "start", None, {}, self.admin)[0], 200)
        status, _ = self.call("POST", ["api", "world", "rooms", rid, "orders"],
                              {"revision": 2, "actor": "hydro", "side": "buy", "hour": 11,
                               "quantity_mwh": 1, "price_yuan_per_mwh": 284}, self.alice)
        self.assertEqual(status, 400)
        status, _ = self.call("POST", ["api", "world", "rooms", rid, "orders"],
                              {"revision": 2, "side": "buy", "hour": 11,
                               "quantity_mwh": 1000, "price_yuan_per_mwh": 284}, self.alice)
        self.assertEqual(status, 400)
        status, _ = self.call("POST", ["api", "world", "rooms", rid, "orders"],
                              {"revision": 1, "side": "buy", "hour": 11,
                               "quantity_mwh": 1, "price_yuan_per_mwh": 284}, self.alice)
        self.assertEqual(status, 409)

    def test_scripted_counterparty_real_match_and_restart_replay(self):
        rid, _ = self.create(scripted=True)
        self.mutate(rid, "claim", None, {"actor": "factory"}, self.alice)
        self.mutate(rid, "start", None, {}, self.admin)
        status, snap = self.mutate(rid, "orders", None, {"side": "buy", "hour": 0,
                      "quantity_mwh": 5, "price_yuan_per_mwh": 284}, self.alice)
        self.assertEqual(status, 200)
        self.assertTrue(snap["own"]["trades"])
        _stores.clear()
        status, again = self.call("GET", ["api", "world", "rooms", rid], account=self.alice)
        self.assertEqual(status, 200)
        self.assertEqual(again["own"]["trades"], snap["own"]["trades"])

    def test_failed_physics_does_not_publish_candidate(self):
        rid, _ = self.create()
        self.mutate(rid, "claim", None, {"actor": "factory"}, self.alice)
        self.mutate(rid, "start", None, {}, self.admin)
        import worldpilot.web as web
        original = web.WorldTrainingSession.advance
        def fail(*args, **kwargs): raise RuntimeError("solver failed")
        web.WorldTrainingSession.advance = fail
        try:
            status, _ = self.call("POST", ["api", "world", "rooms", rid, "advance"],
                                  {"revision": 2, "steps": 1}, self.admin)
        finally: web.WorldTrainingSession.advance = original
        self.assertEqual(status, 503)
        _, snap = self.call("GET", ["api", "world", "rooms", rid])
        self.assertEqual(snap["room"]["steps"], 0)
        self.assertEqual(snap["room"]["revision"], 2)

    def test_96_step_completion_and_stage_enforcement(self):
        rid, _ = self.create()
        self.assertEqual(self.mutate(rid, "advance", None, {"steps": 96}, self.admin)[0], 400)
        self.mutate(rid, "claim", None, {"actor": "factory"}, self.alice)
        self.mutate(rid, "start", None, {}, self.admin)
        status, snap = self.mutate(rid, "advance", None, {"steps": 96}, self.admin)
        self.assertEqual(status, 200)
        self.assertTrue(snap["room"]["completed"])
        self.assertIn("result", snap)
        self.assertAlmostEqual(snap["result"]["public_balance_yuan"], 0, places=6)
        _, member_view = self.call("GET", ["api", "world", "rooms", rid], account=self.alice)
        self.assertEqual(len(member_view["own"]["ledger"]), 96)
        for row in member_view["own"]["ledger"]:
            expected = row["meter_mwh"] * row["price_yuan_per_mwh"] - row["contract_mwh"] * row["reference_price_yuan_per_mwh"]
            self.assertAlmostEqual(row["spot_cash_yuan"], expected, places=6)
        self.assertTrue(member_view["result"]["counterfactual"]["available"])
        self.assertNotIn("account_payments_yuan", member_view["result"])
        totals = member_view["own"]["totals"]
        self.assertAlmostEqual(totals["cash_yuan"], totals["contract_cash_yuan"] + totals["spot_cash_yuan"], places=5)
        self.assertIn("undelivered_penalty_yuan", member_view["result"]["own"])

    def test_outage_is_a_replayable_teacher_input_with_private_causal_summary(self):
        rid, _ = self.create(scenario="outage")
        self.mutate(rid, "claim", None, {"actor": "factory"}, self.alice)
        self.mutate(rid, "start", None, {}, self.admin)
        status, _ = self.mutate(rid, "advance", None, {"steps": 96}, self.admin)
        self.assertEqual(status, 200)
        _, view = self.call("GET", ["api", "world", "rooms", rid], account=self.alice)
        self.assertTrue(all(row["controls"]["thermal_available"] is False
                            for row in _stores[str(self.data.resolve())].rooms[rid]["session"].world.rows[40:64]))
        cf = view["result"]["counterfactual"]
        self.assertTrue(cf["available"])
        self.assertEqual(set(k for k in cf if k.endswith("cash_yuan")),
                         {"normal_cash_yuan", "actual_cash_yuan", "difference_cash_yuan"})
        self.assertIn("normal_produced", cf)
        self.assertNotIn("account_payments_yuan", view["result"])

    def test_admin_single_player_closed_window_plan_and_finish(self):
        rid, _ = self.create(scripted=False)
        self.assertEqual(self.call("POST", ["api", "world", "rooms", rid, "claim"],
                                   {"revision": 0, "actor": "factory"}, self.admin)[0], 200)
        self.mutate(rid, "start", None, {}, self.admin)
        status, snap = self.mutate(rid, "orders", None, {"side": "buy", "hour": 0,
                                  "quantity_mwh": 100, "price_yuan_per_mwh": 200}, self.admin)
        self.assertEqual(status, 200)
        self.assertEqual(snap["own"]["hourly"][0]["available_mwh"], 5.)
        used = snap["own"]["actions_used"]
        status, _ = self.mutate(rid, "orders", None, {"side": "buy", "hour": 0,
                            "quantity_mwh": 6, "price_yuan_per_mwh": 200}, self.admin)
        self.assertEqual(status, 400)  # the open 100 MWh is already reserved
        _, snap = self.call("GET", ["api", "world", "rooms", rid], account=self.admin)
        self.assertEqual(snap["own"]["actions_used"], used)
        _, tick = self.mutate(rid, "advance", None, {"steps": 1}, self.admin)
        self.assertEqual(tick["own"]["orders"][0]["status"], "expired")
        _stores.clear()
        _, restored = self.call("GET", ["api", "world", "rooms", rid], account=self.admin)
        self.assertEqual(restored["own"]["orders"][0]["status"], "expired")
        # Continue from the restored, replayed state.
        status, snap = self.mutate(rid, "plan", None, {"factory_mw": 65}, self.admin)
        self.assertEqual(status, 200)
        self.assertTrue(snap["room"]["closed"])  # contract window closed after physical tick
        self.assertFalse(snap["room"]["completed"])
        status, snap = self.mutate(rid, "advance", None, {"steps": 96}, self.admin)
        self.assertEqual(status, 200)
        self.assertTrue(snap["room"]["completed"])
        self.assertEqual(snap["room"]["steps"], 96)
        self.assertEqual(self.mutate(rid, "orders", None, {"side": "buy", "hour": 1,
                                  "quantity_mwh": 1, "price_yuan_per_mwh": 200}, self.admin)[0], 409)

    def test_start_requires_at_least_one_claim(self):
        rid, _ = self.create()
        self.assertEqual(self.call("POST", ["api", "world", "rooms"], {}, self.admin)[0], 409)
        status, _ = self.mutate(rid, "start", None, {}, self.admin)
        self.assertEqual(status, 409)
        _, current = self.call("GET", ["api", "world", "rooms", rid])
        self.assertFalse(current["room"]["started"])

    def test_two_human_public_book_and_private_trade_view(self):
        rid, _ = self.create()
        self.mutate(rid, "claim", None, {"actor": "factory"}, self.alice)
        self.mutate(rid, "claim", None, {"actor": "hydro"}, self.bob)
        self.mutate(rid, "start", None, {}, self.admin)
        self.mutate(rid, "orders", None, {"side": "sell", "hour": 0, "quantity_mwh": 5,
                                           "price_yuan_per_mwh": 280}, self.bob)
        self.mutate(rid, "orders", None, {"side": "buy", "hour": 0, "quantity_mwh": 5,
                                           "price_yuan_per_mwh": 200}, self.alice)
        self.mutate(rid, "orders", None, {"side": "sell", "hour": 1, "quantity_mwh": 2,
                                           "price_yuan_per_mwh": 280}, self.bob)
        self.mutate(rid, "orders", None, {"side": "buy", "hour": 1, "quantity_mwh": 2,
                                           "price_yuan_per_mwh": 280}, self.alice)
        _, alice_view = self.call("GET", ["api", "world", "rooms", rid], account=self.alice)
        _, bob_view = self.call("GET", ["api", "world", "rooms", rid], account=self.bob)
        self.assertEqual(len(alice_view["book"]), 2)
        self.assertEqual(len(alice_view["own"]["orders"]), 2)
        self.assertEqual(len(bob_view["own"]["orders"]), 2)
        self.assertEqual(sum(o["status"] == "open" for o in alice_view["own"]["orders"]), 1)
        self.assertNotIn("alice", str(alice_view["book"]).lower())
        self.assertNotIn("bob", str(alice_view["book"]).lower())
        self.assertEqual(alice_view["actors"][0]["side"], "buy")
        self.assertEqual(alice_view["actors"][5]["side"], "both")
        trade = alice_view["own"]["trades"][0]
        self.assertTrue({"hour", "price_yuan_per_mwh", "counterparty"} <= trade.keys())
        self.assertNotIn("bob", str(trade).lower())

    def test_save_failure_does_not_publish_and_restart_preserves_latest(self):
        rid, _ = self.create()
        self.mutate(rid, "claim", None, {"actor": "factory"}, self.alice)
        store = _stores[str(self.data.resolve())]
        original = store.save
        store.save = lambda *args: (_ for _ in ()).throw(OSError("disk unavailable"))
        try:
            status, _ = self.call("POST", ["api", "world", "rooms", rid, "start"],
                                  {"revision": 1}, self.admin)
        finally:
            store.save = original
        self.assertEqual(status, 503)
        _, unchanged = self.call("GET", ["api", "world", "rooms", rid])
        self.assertFalse(unchanged["room"]["started"])
        self.assertEqual(unchanged["room"]["revision"], 1)
        self.mutate(rid, "start", None, {}, self.admin)
        self.mutate(rid, "advance", None, {"steps": 96}, self.admin)
        newer, _ = self.create()
        _stores.clear()
        status, latest = self.call("GET", ["api", "world"], account=self.admin)
        self.assertEqual(status, 200)
        self.assertEqual(latest["room"]["id"], newer)

    def test_tight_teacher_scenario_reduces_factory_delivery_vs_same_seed_normal(self):
        actual_id, _ = self.create(scenario="tight")
        self.mutate(actual_id, "claim", None, {"actor": "factory"}, self.alice)
        self.mutate(actual_id, "start", None, {}, self.admin)
        _, pre_notice = self.call("GET", ["api", "world", "rooms", actual_id], account=self.alice)
        self.assertFalse(any(n.get("id") == "teacher-thermal-outage" for n in pre_notice["public_world"]["public_notices"]))
        self.mutate(actual_id, "advance", None, {"steps": 96}, self.admin)
        _, actual = self.call("GET", ["api", "world", "rooms", actual_id], account=self.alice)
        actual_rowset = _stores[str(self.data.resolve())].rooms[actual_id]["session"].world.rows
        self.assertTrue(any(sum(row["unserved_mw"].values()) > 1e-6 for row in actual_rowset))
        self.assertLess(actual["result"]["own"]["produced"], 1680)
        self.assertGreater(actual["result"]["own"]["undelivered_penalty_yuan"], 0)
        cf = actual["result"]["counterfactual"]
        self.assertTrue(cf["available"])
        self.assertEqual(cf["actual_produced"], actual["result"]["own"]["produced"])
        self.assertGreater(cf["normal_produced"], cf["actual_produced"])

        normal_id, _ = self.create(scenario="normal")
        self.mutate(normal_id, "claim", None, {"actor": "factory"}, self.alice)
        self.mutate(normal_id, "start", None, {}, self.admin)
        self.mutate(normal_id, "advance", None, {"steps": 96}, self.admin)
        _, normal = self.call("GET", ["api", "world", "rooms", normal_id], account=self.alice)
        self.assertEqual(normal["result"]["own"]["produced"], cf["normal_produced"])

    def test_empty_snapshot_has_public_account_and_action_fields_are_scoped(self):
        status, payload = self.call("GET", ["api", "world"])
        self.assertEqual(status, 200)
        self.assertEqual(payload["room"], None)
        self.assertEqual(payload["account"]["username"], "admin")
        rid, _ = self.create()
        self.mutate(rid, "claim", None, {"actor": "factory"}, self.alice)
        self.mutate(rid, "start", None, {}, self.admin)
        status, _ = self.call("POST", ["api", "world", "rooms", rid, "orders"],
                              {"revision": 2, "side": "buy", "hour": 0, "quantity_mwh": 1,
                               "price_yuan_per_mwh": 200, "steps": 4}, self.alice)
        self.assertEqual(status, 400)

    def test_unreadable_archive_is_preserved_and_does_not_block_valid_room(self):
        rid, _ = self.create()
        broken = self.data / "broken-room.json"
        broken.write_text("{truncated")
        malformed = self.data / "malformed-room.json"
        malformed.write_text('{"room":{"id":"malformed-room","created_order":"bad"}}')
        _stores.clear()
        status, valid = self.call("GET", ["api", "world", "rooms", rid])
        self.assertEqual(status, 200)
        self.assertEqual(valid["room"]["id"], rid)
        status, bad = self.call("GET", ["api", "world", "rooms", "broken-room"])
        self.assertEqual(status, 503)
        self.assertEqual(broken.read_text(), "{truncated")
        _, admin_view = self.call("GET", ["api", "world"])
        self.assertEqual(admin_view["unavailable_rooms"], ["broken-room", "malformed-room"])
        _, member_view = self.call("GET", ["api", "world"], account=self.alice)
        self.assertEqual(member_view["unavailable_rooms"], [])

    def test_owner_resource_state_is_not_shared(self):
        rid, _ = self.create()
        self.mutate(rid, "claim", None, {"actor": "battery"}, self.alice)
        self.mutate(rid, "claim", None, {"actor": "hydro"}, self.bob)
        _, battery = self.call("GET", ["api", "world", "rooms", rid], account=self.alice)
        _, hydro = self.call("GET", ["api", "world", "rooms", rid], account=self.bob)
        self.assertEqual(battery["own"]["resources"]["stored_mwh"], 20)
        self.assertNotIn("reservoir_m3", battery["own"]["resources"])
        self.assertIn("reservoir_m3", hydro["own"]["resources"])
        self.assertNotIn("stored_mwh", hydro["own"]["resources"])

    def test_signed_plan_exposure_keeps_open_quotes_out_of_hedge(self):
        rid, _ = self.create(scripted=True)
        self.mutate(rid, "claim", None, {"actor": "factory"}, self.alice)
        self.mutate(rid, "claim", None, {"actor": "battery"}, self.bob)
        self.mutate(rid, "start", None, {}, self.admin)
        self.mutate(rid, "plan", None, {"factory_mw": 30}, self.alice)
        _, snap = self.mutate(rid, "orders", None, {"side": "buy", "hour": 0,
                              "quantity_mwh": 40, "price_yuan_per_mwh": 284}, self.alice)
        self.assertEqual(snap["own"]["hourly"][0]["uncovered_mwh"], -10)
        _, snap = self.mutate(rid, "orders", None, {"side": "buy", "hour": 0,
                              "quantity_mwh": 5, "price_yuan_per_mwh": 80}, self.alice)
        hour = snap["own"]["hourly"][0]
        self.assertEqual((hour["contract_mwh"], hour["open_quantity_mwh"], hour["uncovered_mwh"]), (40, 5, -10))
        _, battery = self.mutate(rid, "plan", None, {"battery_mw": -2}, self.bob)
        self.assertEqual(battery["own"]["hourly"][0]["uncovered_mwh"], -2)
        self.assertFalse(snap["own"]["ledger"])
        self.assertNotIn("result", snap)

    def test_low_demand_task_replays_and_makes_full_hedge_more_expensive(self):
        rid, _ = self.create(scripted=True, scenario="light_load")
        self.mutate(rid, "claim", None, {"actor": "factory"}, self.alice)
        _, snap = self.mutate(rid, "start", None, {}, self.admin)
        self.assertEqual(snap["room"]["steps"], 0)
        self.assertEqual(snap["own"]["hourly"], [])  # admin has no claimed asset
        for h in range(24):
            status, member = self.mutate(rid, "orders", None, {"side": "buy", "hour": h,
                                        "quantity_mwh": 20, "price_yuan_per_mwh": 284}, self.alice)
            self.assertEqual(status, 200)
        self.assertEqual(member["own"]["hourly"][0]["forecast_mwh"], 20)
        self.assertEqual(member["own"]["hourly"][0]["uncovered_mwh"], 0)
        self.mutate(rid, "advance", None, {"steps": 96}, self.admin)
        _, member = self.call("GET", ["api", "world", "rooms", rid], account=self.alice)
        totals = member["own"]["totals"]
        self.assertEqual(member["result"]["own"]["produced"], 480)
        self.assertEqual(member["result"]["own"]["remaining"], 0)
        self.assertGreater(totals["contract_effect_yuan"], 0)
        self.assertAlmostEqual(totals["physical_cash_yuan"] + totals["contract_effect_yuan"], totals["cash_yuan"], places=6)
        self.assertEqual(member["result"]["counterfactual"]["normal_produced"], 480)
        _stores.clear()
        _, restored = self.call("GET", ["api", "world", "rooms", rid], account=self.alice)
        self.assertEqual(restored["own"], member["own"])

    def test_contract_cash_effect_is_symmetric_without_phantom_physics(self):
        rid, _ = self.create()
        self.mutate(rid, "claim", None, {"actor": "factory"}, self.alice)
        self.mutate(rid, "claim", None, {"actor": "hydro"}, self.bob)
        self.mutate(rid, "start", None, {}, self.admin)
        self.mutate(rid, "orders", None, {"side": "sell", "hour": 0,
                   "quantity_mwh": 1, "price_yuan_per_mwh": 180}, self.bob)
        self.mutate(rid, "orders", None, {"side": "buy", "hour": 0,
                   "quantity_mwh": 1, "price_yuan_per_mwh": 200}, self.alice)
        self.mutate(rid, "advance", None, {"steps": 1}, self.admin)
        totals = []
        for account in (self.alice, self.bob):
            _, view = self.call("GET", ["api", "world", "rooms", rid], account=account)
            t = view["own"]["totals"]
            self.assertAlmostEqual(t["physical_cash_yuan"] + t["contract_effect_yuan"], t["cash_yuan"], places=6)
            totals.append(t)
        self.assertLess(totals[0]["contract_effect_yuan"], 0)
        self.assertAlmostEqual(totals[0]["contract_effect_yuan"], -totals[1]["contract_effect_yuan"], places=6)


if __name__ == "__main__": unittest.main()
