import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
import unittest
from unittest.mock import patch

from worldpilot.web import handle_request, _stores, tick_clocks


class WorldClockTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.directory = Path(self.temp.name)
        self.admin = {"username": "host", "role": "admin"}
        self.member = {"username": "buyer", "role": "member"}
        self.member2 = {"username": "seller", "role": "member"}
        _stores.clear()
        status, data = self.call("POST", ["api", "world", "rooms"],
                                 {"clock": {"mode": "timed", "trading_seconds": 60}, "scripted_opponent": True})
        self.assertEqual(status, 201)
        self.rid = data["room"]["id"]
        self.path = ["api", "world", "rooms", self.rid]
        self.action("claim", {"actor": "factory"}, self.member)
        self.action("claim", {"actor": "hydro"}, self.member2)
        self.action("start")

    def tearDown(self):
        _stores.clear(); self.temp.cleanup()

    def call(self, method, path, body=None, account=None):
        return handle_request(method, path, {}, body or {}, account or self.admin, self.directory)

    def action(self, name, body=None, account=None):
        _, current = self.call("GET", self.path, account=account)
        return self.call("POST", self.path + [name], {"revision": current["room"]["revision"], **(body or {})}, account)

    def entry(self):
        return _stores[str(self.directory.resolve())].rooms[self.rid]

    def test_deadline_precedes_order_and_only_one_step(self):
        entry = self.entry(); clock = entry["clock"]
        clock.sync("trading", 19)
        clock._anchor -= 1000
        revision = entry["room"]["revision"]
        status, _ = self.call("POST", self.path + ["orders"], {"revision": revision, "side": "buy", "hour": 0,
                            "quantity_mwh": 1, "price_yuan_per_mwh": 284}, self.member)
        self.assertEqual(status, 409)
        entry = self.entry()
        self.assertEqual(entry["clock"].phase, "delivery")
        self.assertFalse(entry["clock"].running)
        self.assertEqual(entry["room"]["steps"], 0)
        self.assertEqual(entry["room"]["revision"], revision + 1)
        self.assertEqual(entry["session"].market.actions_used("factory"), 0)
        status, response = self.call("POST", self.path + ["orders"],
                            {"revision": entry["room"]["revision"], "side": "buy", "hour": 0,
                             "quantity_mwh": 1, "price_yuan_per_mwh": 100}, self.member)
        self.assertEqual(status, 409)
        self.assertEqual(response["error"], "trading is closed")
        self.assertEqual(entry["session"].market.actions_used("factory"), 0)

    def test_old_revision_survives_multiple_pure_trading_clock_steps(self):
        entry = self.entry()
        revision = entry["room"]["revision"]
        for expected_step in range(1, 6):
            entry["clock"]._anchor = monotonic() - 100
            tick_clocks(self.directory)
            entry = self.entry()
            self.assertEqual(entry["clock"].trade_step, expected_step)
            self.assertEqual(entry["room"]["revision"], revision)
            self.assertEqual(entry["room"]["steps"], 0)

        status, _ = self.call("POST", self.path + ["orders"],
                              {"revision": revision, "side": "buy", "hour": 0,
                               "quantity_mwh": 1, "price_yuan_per_mwh": 100}, self.member)
        self.assertEqual(status, 200)
        self.assertEqual(self.entry()["session"].market.actions_used("factory"), 1)

    def test_other_participant_economic_mutation_still_rejects_old_revision(self):
        revision = self.entry()["room"]["revision"]
        status, _ = self.call("POST", self.path + ["orders"],
                              {"revision": revision, "side": "buy", "hour": 0,
                               "quantity_mwh": 1, "price_yuan_per_mwh": 100}, self.member)
        self.assertEqual(status, 200)
        status, response = self.call("POST", self.path + ["orders"],
                              {"revision": revision, "side": "sell", "hour": 0,
                               "quantity_mwh": 1, "price_yuan_per_mwh": 500}, self.member2)
        self.assertEqual(status, 409)
        self.assertEqual(response["error"], "stale revision")
        self.assertEqual(self.entry()["session"].market.actions_used("factory"), 1)
        self.assertEqual(self.entry()["session"].market.actions_used("hydro"), 0)

    def test_physical_delivery_step_still_invalidates_old_revision(self):
        self.action("clock-pause")
        self.action("clock-end-trading")
        revision = self.entry()["room"]["revision"]
        self.action("clock-resume")
        self.entry()["clock"]._anchor = monotonic() - 100
        tick_clocks(self.directory)
        entry = self.entry()
        self.assertEqual(entry["room"]["steps"], 1)
        self.assertEqual(entry["room"]["revision"], revision + 1)
        status, response = self.call("POST", self.path + ["plan"],
                            {"revision": revision, "factory_mw": 69}, self.member)
        self.assertEqual(status, 409)
        self.assertEqual(response["error"], "stale revision")

    def test_preparation_is_not_physical_delivery_and_restart_pauses(self):
        self.action("clock-pause")
        for _ in range(20):
            self.assertEqual(self.action("clock-step")[0], 200)
        entry = self.entry()
        self.assertEqual(entry["room"]["steps"], 0)
        self.assertEqual(len(entry["session"].ledger), 0)
        self.assertEqual(self.action("clock-resume")[0], 200)
        _stores.clear()
        status, data = self.call("GET", self.path)
        self.assertEqual(status, 200)
        self.assertFalse(data["room"]["clock"]["running"])
        tick_clocks(self.directory)
        self.assertEqual(self.entry()["room"]["steps"], 0)

    def test_full_96_delivery_and_member_clock_denied(self):
        self.action("clock-pause")
        self.assertEqual(self.action("clock-end-trading", account=self.member)[0], 403)
        self.action("clock-end-trading")
        self.assertEqual(self.action("advance", {"steps": 96})[0], 200)
        entry = self.entry()
        self.assertEqual(len(entry["session"].ledger), 96)
        self.assertEqual(entry["clock"].phase, "review")
        self.assertFalse(entry["clock"].running)

    def test_failed_background_step_does_not_publish_economics(self):
        self.action("clock-pause"); self.action("clock-end-trading"); self.action("clock-resume")
        self.entry()["clock"]._anchor -= 100
        with patch("worldpilot.web.WorldTrainingSession.advance", side_effect=RuntimeError("failed")):
            tick_clocks(self.directory)
        self.assertEqual(self.entry()["room"]["steps"], 0)
        self.assertFalse(self.entry()["clock"].running)
        self.assertEqual(self.entry()["clock"].error, "RuntimeError")

    def test_failed_deadline_save_blocks_new_order(self):
        entry = self.entry()
        entry["clock"].sync("trading", 19)
        entry["clock"]._anchor -= 100
        from worldpilot.web import Store
        with patch.object(Store, "save", side_effect=OSError("disk full")):
            tick_clocks(self.directory)
        status, _ = self.action("orders", {"side": "buy", "hour": 0,
                                "quantity_mwh": 1, "price_yuan_per_mwh": 284}, self.member)
        self.assertEqual(status, 503)
        self.assertEqual(self.entry()["session"].market.actions_used("factory"), 0)

    def test_mismatched_cursor_is_rejected(self):
        path = self.directory / (self.rid + ".json")
        raw = json.loads(path.read_text()); raw["clock_cursor"]["steps"] = 90
        path.write_text(json.dumps(raw)); _stores.clear()
        self.assertEqual(self.call("GET", self.path)[0], 503)

    def test_changed_preparation_cursor_is_rejected(self):
        path = self.directory / (self.rid + ".json")
        raw = json.loads(path.read_text()); raw["clock"]["trade_step"] = 19
        path.write_text(json.dumps(raw)); _stores.clear()
        self.assertEqual(self.call("GET", self.path)[0], 503)

    def test_claimed_completion_must_match_replayed_physics(self):
        path = self.directory / (self.rid + ".json")
        raw = json.loads(path.read_text())
        raw["room"].update(steps=96, closed=True)
        raw["clock"].update(phase="review", trade_step=20, running=False, remaining_seconds=None)
        raw["clock_cursor"].update(steps=96, closed=True, trade_step=20, physical_step=96)
        path.write_text(json.dumps(raw)); _stores.clear()
        self.assertEqual(self.call("GET", self.path)[0], 503)


if __name__ == "__main__":
    unittest.main()
