"""Actual HTTP permission regression with two seven-row small rosters.

Focused D45 regression. HTTP success is not browser login-flow acceptance.
"""
import json
from http.server import ThreadingHTTPServer
from threading import Thread, Event
from unittest.mock import patch
import time
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from arena import server
from tests.unified_fixture import WorldAPITestCase


class MemberImplicitRoomHTTPTests(WorldAPITestCase):
    def setUp(self):
        super().setUp()
        self.room_a, _ = self.create_room(assignments={"alice": "load_cement_002"})
        self.room_b, _ = self.create_room(assignments={"bob": "gen_hydro_001"})
        # The canonical fixture intentionally reassigns accounts on create.
        # Restore the explicit disjoint memberships for this regression.
        self.alice.update(room_id=self.room_a, seat_id="load_cement_002")
        self.bob.update(room_id=self.room_b, seat_id="gen_hydro_001")
        self.selfie.update(room_id=self.room_b, seat_id=None)
        self.outsider.update(room_id=None, seat_id=None)
        self.data["room_id"] = self.room_a
        self.manager.save(self.data)
        self.assertEqual(self.start(self.room_a)[0], 200)
        self.assertEqual(self.start(self.room_b)[0], 200)
        self.http = ThreadingHTTPServer(("127.0.0.1", 0), server.ArenaHandler)
        self.thread = Thread(target=self.http.serve_forever, daemon=True)
        self.thread.start()
        self.origin = f"http://127.0.0.1:{self.http.server_port}"

    def tearDown(self):
        if hasattr(self, "http"):
            self.http.shutdown()
            self.http.server_close()
            self.thread.join(timeout=2)
        super().tearDown()

    def request(self, path, body=None, token=None):
        request = Request(self.origin + path,
            data=None if body is None else json.dumps(body).encode(),
            headers={"Content-Type": "application/json",
                     **({"Authorization": "Bearer " + token} if token else {})})
        try:
            with urlopen(request, timeout=15) as response:
                return response.status, json.load(response)
        except HTTPError as error:
            with error:
                return error.code, json.load(error)

    def login(self, username):
        status, payload = self.request("/api/manage/login",
            {"username": username, "password": "test-password-123"})
        self.assertEqual(status, 200)
        self.assertEqual(payload["account"]["username"], username)
        return payload["token"]

    def test_disjoint_members_use_their_own_implicit_room_without_weakening_explicit_scope(self):
        for username, rid, other, seat in [
            ("alice", self.room_a, self.room_b, "load_cement_002"),
            ("bob", self.room_b, self.room_a, "gen_hydro_001"),
        ]:
            with self.subTest(username=username):
                token = self.login(username)
                status, overview = self.request("/api/manage/overview", token=token)
                self.assertEqual(status, 200)
                self.assertEqual(overview["room"]["id"], rid)
                self.assertEqual(overview["seat"]["id"], seat)
                self.assertEqual(overview["seat"]["kind"], server.ROOMS[rid].seats[seat].kind)
                self.assertEqual(overview["seat"]["side"], server.ROOMS[rid].seats[seat].side)
                self.assertEqual(overview["room_session"]["id"], rid)
                status, world = self.request("/api/world?view=enterprise", token=token)
                self.assertEqual(status, 200)
                self.assertEqual(world["room"]["id"], rid)
                self.assertEqual(world["own"]["actor"], seat)
                self.assertNotIn("organizer", world)
                before = [(room.current_point, len(room.market.events), len(room.commands))
                          for room in server.ROOMS.values()]
                for path in ["/api/manage/overview?room_id=" + other,
                             "/api/world?view=enterprise&room_id=" + other,
                             "/api/world/rooms/" + other + "?view=enterprise",
                             "/api/world?view=organizer"]:
                    status, denied = self.request(path, token=token)
                    self.assertEqual(status, 403, path)
                    self.assertNotIn("own", denied)
                    self.assertNotIn("organizer", denied)
                    self.assertNotIn("room_session", denied)
                self.assertEqual(before, [(room.current_point, len(room.market.events), len(room.commands))
                                          for room in server.ROOMS.values()])

    def test_teacher_default_and_unclaimed_member_do_not_inherit_another_identity(self):
        teacher = self.login("admin")
        status, overview = self.request("/api/manage/overview", token=teacher)
        self.assertEqual(status, 200)
        self.assertEqual(overview["room"]["id"], self.room_a)
        status, world = self.request("/api/world?view=organizer", token=teacher)
        self.assertEqual(status, 200)
        self.assertEqual(world["room"]["id"], self.room_a)
        unclaimed = self.login("selfie")
        for path in ["/api/manage/overview", "/api/world?view=enterprise"]:
            status, payload = self.request(path, token=unclaimed)
            self.assertEqual(status, 403)
            self.assertNotIn("own", payload)
            self.assertNotIn("room_session", payload)
        outsider = self.login("outsider")
        for path in ["/api/manage/overview", "/api/world?view=enterprise"]:
            status, payload = self.request(path, token=outsider)
            self.assertEqual(status, 200)
            self.assertIsNone(payload["room"])
            self.assertNotIn("own", payload)

    def test_cold_overview_202_contains_only_public_account_and_the_authenticated_target(self):
        token = self.login("bob")
        del server.ROOMS[self.room_b]
        entered, release = Event(), Event()
        original = server.load_room

        def paused_load(*args, **kwargs):
            entered.set()
            if not release.wait(10):
                raise AssertionError("cold fixture was not released")
            return original(*args, **kwargs)

        with patch.object(server, "load_room", side_effect=paused_load):
            try:
                status, pending = self.request("/api/manage/overview?room_id=" + self.room_b, token=token)
                self.assertEqual(status, 202)
                self.assertTrue(entered.wait(2))
                self.assertEqual(set(pending), {"code", "restoring", "error", "account", "room_id"})
                self.assertEqual(pending["room_id"], self.room_b)
                self.assertEqual(pending["restoring"]["room_id"], self.room_b)
                self.assertGreaterEqual(pending["restoring"]["elapsed_seconds"], 0)
                self.assertEqual(set(pending["account"]), {"username", "name", "role", "mode", "seat_id", "room_id", "enabled", "portfolio_id"})
                self.assertIsNone(pending["account"]["portfolio_id"])
                self.assertEqual(pending["account"]["username"], "bob")
                self.assertNotIn("token", pending)
                self.assertNotIn("room_session", pending)
                self.assertNotIn("room", pending)
                self.assertNotIn("own", pending)
                self.assertEqual(self.request("/api/manage/overview?room_id=" + self.room_a, token=token)[0], 403)
                status, implicit = self.request("/api/manage/overview", token=token)
                self.assertEqual(status, 202)
                self.assertEqual(implicit["room_id"], self.room_b)
                self.assertGreaterEqual(implicit["restoring"]["elapsed_seconds"],
                                        pending["restoring"]["elapsed_seconds"])
            finally:
                release.set()
            for _ in range(200):
                status, ready = self.request("/api/manage/overview?room_id=" + self.room_b, token=token)
                if status != 202:
                    break
                time.sleep(.05)
            self.assertEqual(status, 200)
            self.assertEqual(ready["room"]["id"], self.room_b)
            self.assertEqual(ready["seat"]["id"], "gen_hydro_001")
