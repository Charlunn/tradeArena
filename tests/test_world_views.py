"""HTTP view privacy boundaries, dated publications, and legacy archive coverage."""
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest

from worldpilot.web import _stores, handle_request


class WorldViewTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.data = Path(self.temp.name) / "world"
        _stores.clear()
        self.admin = {"username": "host", "role": "admin"}
        self.factory = {"username": "alice", "role": "member"}
        self.hydro = {"username": "bob", "role": "member"}
        self.outsider = {"username": "outsider", "role": "member", "actor": "factory", "room_id": "spoof"}

    def tearDown(self):
        _stores.clear()
        self.temp.cleanup()

    def call(self, method, rid=None, action=None, body=None, account=None, view=None, root=False):
        path = ["api", "world"] if root else ["api", "world", "rooms"]
        if rid and not root: path.append(rid)
        if action: path.append(action)
        query = {"view": view} if view is not None else {}
        if root and rid: query["room_id"] = rid
        return handle_request(method, path, query, body or {}, account or self.admin, self.data)

    def action(self, rid, action, body=None, account=None, view=None):
        revision = self.call("GET", rid, account=account)[1]["room"]["revision"]
        return self.call("POST", rid, action, {"revision": revision, **(body or {})}, account, view)

    def room(self, **options):
        status, value = self.call("POST", body={"seed": 53, "scripted_opponent": False, **options})
        self.assertEqual(status, 201, value)
        rid = value["room"]["id"]
        self.assertEqual(self.action(rid, "claim", {"actor": "factory"}, self.factory)[0], 200)
        self.assertEqual(self.action(rid, "claim", {"actor": "hydro"}, self.hydro)[0], 200)
        self.assertEqual(self.action(rid, "start")[0], 200)
        return rid

    def assert_private_fields_absent(self, value):
        if isinstance(value, dict):
            forbidden = {"seed", "scenario", "created_order", "private_factory", "available_mw", "generation_mw",
                         "requested_mw", "unserved_mw", "meters_mwh", "before", "after", "controls", "claims",
                         "plans", "rows", "config", "audit", "accounts", "factory_task_units"}
            self.assertFalse(forbidden & value.keys(), forbidden & value.keys())
            if isinstance(value.get("state"), dict): self.fail("raw state leaked")
            for item in value.values(): self.assert_private_fields_absent(item)
        elif isinstance(value, list):
            for item in value: self.assert_private_fields_absent(item)

    def test_nested_scopes_for_every_member_legacy_and_post_projection(self):
        rid = self.room(scenario="light_load")
        self.action(rid, "plan", {"factory_mw": 12}, self.factory)
        self.action(rid, "advance", {"steps": 4})
        for account in (self.factory, self.hydro, self.admin):
            for view in (None, "public", "trade", "enterprise"):
                status, snap = self.call("GET", rid, account=account, view=view)
                self.assertEqual(status, 200, snap)
                self.assert_private_fields_absent(snap)
                self.assertTrue({"rules_version", "clock", "practice", "completed"} <= snap["room"].keys())
                self.assertNotIn("480", snap["actors"][0]["description"])
                self.assertNotIn("1680", snap["actors"][0]["description"])
                self.assertEqual(snap["viewer"]["organizer"], account is self.admin)
                if view == "public":
                    self.assertFalse({"own", "review", "result", "book"} & snap.keys())
                elif view == "trade":
                    self.assertFalse({"forecast", "history", "review", "result"} & snap.keys())
                    self.assertEqual(set(snap["own"]), {"actor", "name", "side", "orders", "trades", "hourly", "actions_used", "actions_remaining"})
                    self.assertTrue(all(set(h) == {"hour", "available_mwh", "contract_mwh"} for h in snap["own"]["hourly"]))
                elif view == "enterprise":
                    self.assertNotIn("book", snap)
                if account is self.hydro and "own" in snap:
                    self.assertNotIn("production", snap["own"])
                    self.assertNotIn("factory_mw", str(snap["own"]))
        status, post = self.action(rid, "plan", {"factory_mw": 10}, self.factory, "enterprise")
        self.assertEqual(status, 200, post)
        self.assertEqual(post["own"]["production"]["task_units"], 480)
        self.assertNotIn("book", post)
        self.assert_private_fields_absent(post)
        status, post = self.action(rid, "clock-pause", view="trade")
        self.assertEqual(status, 200)
        self.assertNotIn("ledger", post["own"])

    def test_organizer_is_explicit_and_forbidden_requests_cannot_mutate(self):
        rid = self.room()
        status, privileged = self.call("GET", rid, view="organizer")
        self.assertEqual(status, 200)
        self.assertEqual(privileged["organizer"]["config"]["seed"], 53)
        self.assertEqual(privileged["organizer"]["claims"], {"alice": "factory", "bob": "hydro"})
        self.assertEqual(privileged["organizer"]["plans"]["factory"]["factory_mw"], 70)
        self.assertIn("production_remaining", privileged["organizer"]["state"])
        self.assertFalse({"own", "review", "result"} & privileged.keys())
        before = deepcopy(_stores[str(self.data.resolve())].rooms[rid]["session"].export())
        for account in (self.factory, self.hydro, self.outsider):
            for root in (False, True):
                self.assertEqual(self.call("GET", rid, account=account, view="organizer", root=root)[0], 403)
        revision = privileged["room"]["revision"]
        self.assertEqual(self.call("POST", rid, "plan", {"revision": revision, "factory_mw": 5}, self.factory, "organizer")[0], 403)
        self.assertEqual(self.call("GET", rid, view="peer")[0], 400)
        self.assertEqual(before, _stores[str(self.data.resolve())].rooms[rid]["session"].export())

    def test_trade_observation_contains_exact_delivered_scope_and_public_is_private_free(self):
        rid = self.room()
        _, trade = self.call("GET", rid, account=self.factory, view="trade")
        version = trade["observation_version"]
        status, after = self.action(rid, "orders", {"side": "buy", "hour": 0, "quantity_mwh": 1,
                                   "price_yuan_per_mwh": 200, "observation_version": version}, self.factory, "trade")
        self.assertEqual(status, 200, after)
        _, enterprise = self.call("GET", rid, account=self.factory, view="enterprise")
        event = enterprise["review"]["events"][0]
        self.assertEqual(event["observation_ref"]["source"], "published_snapshot")
        observed = event["observation"]
        self.assertEqual(set(observed), {"revision", "step", "public_world", "book", "own_state"})
        self.assertEqual(observed["own_state"], trade["own"])
        self.assertIsNone(event["exposure_before"])
        _, public = self.call("GET", rid, account=self.factory, view="public")
        entry = _stores[str(self.data.resolve())].rooms[rid]
        observed = entry["_observation_cache"][public["observation_version"]]["observation"]
        self.assertFalse({"own_state", "own_exposure", "book"} & observed.keys())
        self.assertNotEqual(public["observation_version"], version)
        _, foreign = self.call("GET", rid, account=self.hydro, view="trade")
        self.action(rid, "orders", {"side": "buy", "hour": 1, "quantity_mwh": 1,
                    "price_yuan_per_mwh": 200, "observation_version": foreign["observation_version"]}, self.factory)
        _, latest = self.call("GET", rid, account=self.factory, view="enterprise")
        self.assertEqual(latest["review"]["events"][-1]["observation_ref"]["source"], "server_reconstructed")

    def test_internal_exposure_snapshots_are_never_cached_as_published_views(self):
        rid = self.room()
        entry = _stores[str(self.data.resolve())].rooms[rid]
        entry["_observation_cache"].clear()
        _, buyer = self.call("GET", rid, account=self.factory, view="trade")
        revision = buyer["room"]["revision"]
        status, seller = self.call("POST", rid, "orders", {"revision": revision, "side": "sell", "hour": 0,
                                     "quantity_mwh": 1, "price_yuan_per_mwh": 280}, self.hydro, "trade")
        self.assertEqual(status, 200, seller)
        status, filled = self.call("POST", rid, "orders", {"revision": seller["room"]["revision"], "side": "buy", "hour": 0,
                                     "quantity_mwh": 1, "price_yuan_per_mwh": 280,
                                     "observation_version": buyer["observation_version"]}, self.factory, "trade")
        self.assertEqual(status, 200, filled)
        cache = _stores[str(self.data.resolve())].rooms[rid]["_observation_cache"]
        self.assertEqual(set(cache), {buyer["observation_version"], seller["observation_version"], filled["observation_version"]})
        for record in cache.values():
            self.assertEqual(set(record["observation"]), {"revision", "step", "public_world", "book", "own_state"})
            self.assertNotIn("plan", record["observation"]["own_state"])
            self.assertNotIn("ledger", record["observation"]["own_state"])
        entry = _stores[str(self.data.resolve())].rooms[rid]
        passive = next(event for event in entry["audit"] if event.get("action_context") == "passive_fill")
        self.assertEqual(passive["observation_ref"]["version"], seller["observation_version"])
        self.assertNotIn("plan", passive["observation"]["own_state"])

    def test_aggregate_history_forecast_is_issued_and_notices_obey_release_cutoff(self):
        rid = self.room(scenario="outage")
        _, initial = self.call("GET", rid, account=self.factory, view="public")
        issued = initial["forecast"]
        self.assertEqual(issued["issued_step"], 0)
        self.assertEqual(issued["kind"], "uncalibrated_conditional_mean")
        self.assertEqual(issued["issued_time"], "2026-10-03T00:00:00+08:00")
        self.assertEqual(initial["history"], [])
        for _ in range(10): self.action(rid, "advance", {"steps": 4})
        _, at40 = self.call("GET", rid, account=self.factory, view="public")
        self.assertFalse(any(n["id"] == "teacher-thermal-outage" for n in at40["public_world"]["public_notices"]))
        self.action(rid, "advance", {"steps": 1})
        _, at41 = self.call("GET", rid, account=self.factory, view="public")
        self.assertEqual(issued, at41["forecast"])
        self.assertTrue(any(n["id"] == "teacher-thermal-outage" for n in at41["public_world"]["public_notices"]))
        rows = _stores[str(self.data.resolve())].rooms[rid]["session"].world.rows
        self.assertEqual(len(at41["history"]), 41)
        for summary, row in zip(at41["history"], rows):
            self.assertEqual(set(summary), {"step", "total_supply_mw", "total_requested_mw", "total_unserved_mwh", "prices_yuan_per_mwh"})
            self.assertLess(summary["step"], at41["room"]["steps"])
            self.assertAlmostEqual(summary["total_supply_mw"], sum(row["generation_mw"].values()))
            self.assertAlmostEqual(summary["total_requested_mw"], sum(row["requested_mw"].values()))
            self.assertAlmostEqual(summary["total_unserved_mwh"], sum(row["unserved_mw"].values()) * .25)
        _, organizer = self.call("GET", rid, view="organizer")
        self.assertEqual(rows, organizer["organizer"]["rows"])
        self.assertTrue(all(n["published_step"] <= 41 for n in at41["public_world"]["public_notices"]))

    def test_restored_historical_audit_scrubs_old_nested_hidden_state(self):
        rid = self.room()
        self.action(rid, "plan", {"factory_mw": 40}, self.factory)
        self.action(rid, "plan", {}, self.hydro)  # rejected; creates no peer event
        store = _stores[str(self.data.resolve())]
        entry = store.rooms[rid]
        event = entry["audit"][0]
        event["observation"]["public_world"]["private_factory"] = {"produced": 999, "seed": 53}
        event["observation"]["public_world"]["public_notices"].append({"id": "future", "published_step": 41})
        event["observation"]["public_world"]["raw"] = {"controls": {"factory_mw": 99}}
        event["observation"]["seed"] = 53
        event["observation"]["own_state"]["resources"] = {"reservoir_m3": 123}
        event["observation"]["own_exposure"]["peer_resource"] = {"reservoir_m3": 999}
        event["exposure_after"]["peer_plan"] = {"factory_mw": 999}
        event["observation"]["own_state"]["plans"] = {"hydro": {"private": 1}}
        event["observation"]["own_state"]["orders"].append({"actor": "hydro", "id": "peer-secret"})
        event["private_factory"] = {"production_remaining": 999}
        event["observation"]["own_state"]["totals"]["accounts"] = {"hydro": {"cash_yuan": 999}}
        peer = deepcopy(event); peer.update(username="bob", actor="hydro", id="peer-event")
        entry["audit"].append(peer)
        raw_event = deepcopy(event)
        before = entry["session"].export()
        store.save(rid, entry)
        _stores.clear()
        for view in (None, "enterprise"):
            status, restored = self.call("GET", rid, account=self.factory, view=view)
            self.assertEqual(status, 200, restored)
            events = restored["review"]["events"]
            self.assertEqual(len(events), 1)
            self.assert_private_fields_absent(events)
            self.assertNotIn("peer-secret", str(events))
            self.assertNotIn("future", str(events))
            self.assertNotIn("reservoir_m3", str(events))
        _, organizer = self.call("GET", rid, view="organizer")
        self.assertEqual(organizer["organizer"]["audit"][0], raw_event)
        self.assertEqual(before, _stores[str(self.data.resolve())].rooms[rid]["session"].export())
        # The saved raw replay/audit is preserved; HTTP projection alone is sanitized.
        archived = json.loads((self.data / f"{rid}.json").read_text())
        self.assertEqual(archived["audit"][0], raw_event)

    def test_latest_resolution_uses_claims_exact_room_and_cross_room_token_is_reconstructed(self):
        first = self.room()
        _, first_trade = self.call("GET", first, account=self.factory, view="trade")
        first_token = first_trade["observation_version"]
        self.action(first, "advance", {"steps": 96})
        status, second = self.call("POST", body={"seed": 53, "scripted_opponent": False})
        self.assertEqual(status, 201)
        second_id = second["room"]["id"]
        _, latest = self.call("GET", root=True, account=self.factory, view="enterprise")
        self.assertEqual(latest["room"]["id"], first)
        _, join = self.call("GET", root=True, account=self.outsider, view="public")
        self.assertEqual(join["room"]["id"], second_id)
        self.action(second_id, "claim", {"actor": "factory"}, self.outsider)
        self.action(second_id, "start")
        stranger = {"username": "unknown", "role": "member", "actor": "factory", "room_id": first}
        self.assertEqual(self.call("GET", root=True, account=stranger)[0], 403)
        for view in (None, "public", "trade", "enterprise"):
            self.assertEqual(self.call("GET", second_id, account=self.factory, view=view)[0], 403)
        _, latest = self.call("GET", root=True, account=self.factory)
        self.assertEqual(latest["room"]["id"], first)
        _, explicit = self.call("GET", first, account=self.factory, root=True)
        self.assertEqual(explicit["room"]["id"], first)
        self.action(second_id, "orders", {"side": "buy", "hour": 0, "quantity_mwh": 1,
                    "price_yuan_per_mwh": 200, "observation_version": first_token}, self.outsider)
        _, latest = self.call("GET", second_id, account=self.outsider)
        self.assertEqual(latest["review"]["events"][0]["observation_ref"]["source"], "server_reconstructed")
        self.assertEqual(latest["review"]["events"][0]["observation"]["own_state"]["actor"], "factory")

    def test_view_reads_and_pause_preserve_economics_replay_and_context(self):
        rid = self.room(clock={"mode": "manual", "trading_seconds": 60})
        self.action(rid, "advance", {"steps": 4})
        store = _stores[str(self.data.resolve())]
        before = store.rooms[rid]["session"].export()
        _, company = self.call("GET", rid, account=self.factory, view="enterprise")
        revision = company["room"]["revision"]
        for view in ("public", "trade", "enterprise", "organizer", None):
            _, view_snapshot = self.call("GET", rid, view=view)
            self.assertEqual(view_snapshot["room"]["id"], rid)
            self.assertEqual(view_snapshot["room"]["revision"], revision)
        self.action(rid, "clock-pause", view="organizer")
        self.assertEqual(before, store.rooms[rid]["session"].export())
        _stores.clear()
        _, restored = self.call("GET", rid, account=self.factory, view="enterprise")
        self.assertEqual(restored["own"], company["own"])
        self.assertEqual(before, _stores[str(self.data.resolve())].rooms[rid]["session"].export())
        self.assertEqual(restored["room"]["clock"]["phase"], "delivery")
        self.assertFalse(restored["room"]["clock"]["running"])


if __name__ == "__main__":
    unittest.main()
