"""World projection and pre-mutation validation through the real HTTP adapter."""
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from arena import server as arena_server
from arena.management import Management
from worldpilot.web import _stores


class WorldHttpViewTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.previous = arena_server.MANAGEMENT, arena_server.ROOM_DATA, arena_server.ROOMS
        self.previous_stores = dict(_stores)
        arena_server.MANAGEMENT = Management(Path(self.temp.name) / "management.json")
        arena_server.ROOM_DATA = Path(self.temp.name) / "rooms"
        arena_server.ROOMS = {}
        _stores.clear()
        self.addCleanup(self.restore)
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), arena_server.ArenaHandler)
        self.thread = Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.close_server)
        self.base = f"http://127.0.0.1:{self.server.server_port}"
        status, root = self.call("/api/manage/bootstrap", {"username": "host", "password": "root-pass-123"})
        self.assertEqual(status, 201, root)
        self.root_token = root["token"]
        status, member = self.call("/api/manage/member", {"username": "alice", "name": "Member", "password": "member-pass-123"}, self.root_token)
        self.assertEqual(status, 201, member)
        status, login = self.call("/api/manage/login", {"username": "alice", "password": "member-pass-123"})
        self.assertEqual(status, 200, login)
        self.member_token = login["token"]

    def close_server(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)

    def restore(self):
        arena_server.MANAGEMENT, arena_server.ROOM_DATA, arena_server.ROOMS = self.previous
        _stores.clear()
        _stores.update(self.previous_stores)
        self.temp.cleanup()

    def call(self, path, body=None, token=None):
        headers = {"Content-Type": "application/json"}
        if token: headers["Authorization"] = f"Bearer {token}"
        request = Request(self.base + path, data=json.dumps(body).encode() if body is not None else None, headers=headers)
        try:
            with urlopen(request, timeout=5) as response:
                return response.status, json.load(response)
        except HTTPError as response:
            with response:
                return response.code, json.load(response)

    def test_real_post_query_scopes_and_forbidden_views_do_not_mutate(self):
        status, created = self.call("/api/world/rooms?view=organizer", {"seed": 67, "scenario": "light_load", "scripted_opponent": True}, self.root_token)
        self.assertEqual(status, 201, created)
        self.assertEqual(created["view"], "organizer")
        self.assertEqual(created["organizer"]["config"]["seed"], 67)
        self.assertEqual(created["organizer"]["config"]["scenario"], "light_load")
        self.assertNotIn("own", created)
        rid = created["room"]["id"]
        path = f"/api/world/rooms/{rid}"
        status, claimed = self.call(path + "/claim?view=enterprise", {"revision": created["room"]["revision"], "actor": "factory"}, self.member_token)
        self.assertEqual(status, 200, claimed)
        self.assertEqual(claimed["view"], "enterprise")
        self.assertEqual(claimed["own"]["production"]["task_units"], 480)
        self.assertNotIn("book", claimed)
        self.assertNotIn("organizer", claimed)
        status, started = self.call(path + "/start?view=organizer", {"revision": claimed["room"]["revision"]}, self.root_token)
        self.assertEqual(status, 200, started)
        self.assertEqual(started["view"], "organizer")
        status, trade = self.call(path + "?view=trade", token=self.member_token)
        self.assertEqual(status, 200, trade)
        status, ordered = self.call(path + "/orders?view=trade", {"revision": trade["room"]["revision"], "side": "buy", "hour": 0,
                                   "quantity_mwh": 1, "price_yuan_per_mwh": 284, "observation_version": trade["observation_version"]}, self.member_token)
        self.assertEqual(status, 200, ordered)
        self.assertEqual(ordered["view"], "trade")
        self.assertEqual(len(ordered["own"]["trades"]), 1)
        self.assertFalse({"plan", "ledger", "totals", "production", "resources"} & ordered["own"].keys())
        self.assertFalse({"review", "result", "forecast", "history", "organizer"} & ordered.keys())
        self.assertEqual(set(ordered["own"]["hourly"][0]), {"hour", "available_mwh", "contract_mwh"})
        _, before = self.call(path + "?view=enterprise", token=self.member_token)
        _, privileged_before = self.call(path + "?view=organizer", token=self.root_token)
        revision = before["room"]["revision"]
        attempts = [
            ("/plan?view=organizer", {"revision": revision, "factory_mw": 5}, 403),
            ("/orders?view=organizer", {"revision": revision, "side": "buy", "hour": 1, "quantity_mwh": 1, "price_yuan_per_mwh": 284}, 403),
            ("/plan?view=unknown", {"revision": revision, "factory_mw": 5}, 400),
        ]
        for suffix, body, expected_status in attempts:
            with self.subTest(suffix=suffix):
                status, denied = self.call(path + suffix, body, self.member_token)
                self.assertEqual(status, expected_status, denied)
                _, after = self.call(path + "?view=enterprise", token=self.member_token)
                self.assertEqual(after["room"]["revision"], revision)
                self.assertEqual(after["own"], before["own"])
                self.assertEqual(after["review"]["events"], before["review"]["events"])
        _, privileged_after = self.call(path + "?view=organizer", token=self.root_token)
        self.assertEqual(privileged_after["organizer"], privileged_before["organizer"])
        _, legacy = self.call(path, token=self.member_token)
        self.assertNotIn("scenario", legacy["room"])
        self.assertNotIn("seed", legacy["room"])
        self.assertNotIn("created_order", legacy["room"])
        self.assertNotIn("private_factory", legacy["public_world"])


if __name__ == "__main__":
    unittest.main()
