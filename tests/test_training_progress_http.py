"""Small isolated HTTP regressions, not visual or first-use acceptance."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from http.client import IncompleteRead
from http.server import ThreadingHTTPServer
from threading import Thread
import json
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from arena import server
from tests.unified_fixture import WorldAPITestCase


class TrainingProgressHTTPTests(WorldAPITestCase):
    def setUp(self):
        super().setUp()
        self.rid, self.room = self.create_room()
        self.assertEqual(self.start()[0], 200)
        self.host = self.manager.room_token(self.data, self.rid, "admin")
        self.member = self.manager.room_token(self.data, self.rid, "alice")
        self.http = ThreadingHTTPServer(("127.0.0.1", 0), server.ArenaHandler)
        self.thread = Thread(target=self.http.serve_forever, daemon=True)
        self.thread.start()
        self.origin = f"http://127.0.0.1:{self.http.server_port}"

    def tearDown(self):
        self.http.shutdown()
        self.http.server_close()
        self.thread.join(timeout=2)
        super().tearDown()

    def request(self, action, body, token=None):
        request = Request(self.origin + f"/api/rooms/{self.rid}/{action}",
            data=None if body is None else json.dumps(body).encode(),
            headers={"Content-Type": "application/json",
                     "Authorization": "Bearer " + (token or self.host)})
        try:
            with urlopen(request, timeout=15) as response:
                return response.status, json.load(response)
        except HTTPError as error:
            with error:
                return error.code, json.load(error)

    def payload(self):
        return {"expected_cursor": self.room.clock_cursor(), "response_view": "cursor"}

    def test_two_same_cursor_requests_commit_one_tick_and_skip_unused_full_snapshot(self):
        before = len(self.room.commands)
        payload = self.payload()
        with patch.object(type(self.room), "snapshot", side_effect=AssertionError("unused host snapshot")), ThreadPoolExecutor(2) as pool:
            futures = [pool.submit(self.request, "clock-step", payload) for _ in range(2)]
            results = [future.result() for future in futures]
        self.assertEqual(sorted(status for status, _ in results), [200, 409])
        success = next(body for status, body in results if status == 200)
        rejected = next(body for status, body in results if status == 409)
        self.assertEqual(set(success), {"clock", "clock_cursor"})
        self.assertEqual(success["clock_cursor"]["current_point"], 41)
        self.assertEqual(rejected["code"], "progress_cursor_changed")
        self.assertEqual(len(self.room.commands), before + 1)
        self.assertEqual(self.room.current_point, 41)
        # The normal detailed read still supplies its original query data.
        self.assertIn("query_data", self.request("", None)[1])

    def test_lost_advance_response_rejects_original_cursor_without_second_day(self):
        before = deepcopy(self.room)
        before.advance_day()
        payload = self.payload()
        original = server.ArenaHandler._write

        def disconnected(handler, data):
            if handler.path.endswith("/advance"):
                with patch.object(handler.wfile, "write", side_effect=BrokenPipeError("synthetic disconnect")):
                    return original(handler, data)
            return original(handler, data)

        with patch.object(server.ArenaHandler, "_write", disconnected):
            with self.assertRaises(IncompleteRead):
                self.request("advance", payload)
        archived = json.loads((server.ROOM_DATA / (self.rid + ".json")).read_text(encoding="utf-8"))
        self.assertEqual(archived["clock_cursor"], self.room.clock_cursor())
        self.assertEqual(self.request("advance", payload)[0], 409)
        self.assertEqual(self.room.commands, before.commands)
        self.assertEqual(self.room.physical.rows, before.physical.rows)
        self.assertEqual(self.room.interval_ledger, before.interval_ledger)
        self.assertEqual(self.room.settlements, before.settlements)
        self.assertEqual(self.room.market.events, before.market.events)
        self.assertEqual(self.room.clock_cursor(), before.clock_cursor())

    def test_missing_malformed_cursor_and_member_progression_do_not_mutate(self):
        before = (self.room.clock_cursor(), len(self.room.commands), len(self.room.physical.rows))
        bad = self.payload()
        bad["expected_cursor"]["current_point"] = True
        for body in ({}, bad):
            self.assertEqual(self.request("advance", body)[0], 400)
        self.assertEqual(self.request("advance", self.payload(), self.member)[0], 403)
        self.assertEqual(before, (self.room.clock_cursor(), len(self.room.commands), len(self.room.physical.rows)))

    def test_save_failure_retains_original_cursor_and_existing_clock_error(self):
        payload = self.payload()
        before = (self.room.clock_cursor(), list(self.room.commands))
        with patch.object(server, "save_room", side_effect=OSError("synthetic disk failure")):
            self.assertEqual(self.request("clock-step", payload)[0], 503)
        self.assertEqual(before, (self.room.clock_cursor(), self.room.commands))
        # Existing persistence failure pause/error behavior is retained.
        self.assertEqual(self.room.clock.error, "OSError")
        self.assertEqual(self.request("clock-step", payload)[0], 400)

    def test_world_fresh_revision_cannot_reuse_old_progress_cursor(self):
        login = Request(self.origin + "/api/manage/login",
                        data=json.dumps({"username": "admin", "password": "test-password-123"}).encode(),
                        headers={"Content-Type": "application/json"})
        with urlopen(login, timeout=15) as response:
            token = json.load(response)["token"]
        original = self.room.clock_cursor()

        def progress():
            body = {"revision": len(self.room.commands) + len(self.room.market.events),
                    "expected_cursor": original}
            request = Request(self.origin + f"/api/world/rooms/{self.rid}/clock-step?view=organizer",
                data=json.dumps(body).encode(), headers={"Content-Type": "application/json",
                                                       "Authorization": "Bearer " + token})
            try:
                with urlopen(request, timeout=15) as response:
                    return response.status, json.load(response)
            except HTTPError as error:
                with error:
                    return error.code, json.load(error)

        self.assertEqual(progress()[0], 200)
        status, rejected = progress()
        self.assertEqual(status, 409)
        self.assertEqual(rejected["code"], "progress_cursor_changed")
        self.assertEqual(self.room.current_point, 41)

    def test_lost_start_response_keeps_one_start_and_rejects_old_state_or_wrong_room(self):
        self.rid, self.room = self.create_room()

        def managed(path, body=None, token=None):
            request = Request(self.origin + path,
                data=None if body is None else json.dumps(body).encode(),
                headers={"Content-Type": "application/json", **({"Authorization": "Bearer " + token} if token else {})})
            try:
                with urlopen(request, timeout=15) as response:
                    return response.status, json.load(response)
            except HTTPError as error:
                with error:
                    return error.code, json.load(error)

        admin = managed("/api/manage/login", {"username": "admin", "password": "test-password-123"})[1]["token"]
        member = managed("/api/manage/login", {"username": "alice", "password": "test-password-123"})[1]["token"]
        body = {"room_id": self.rid, "expected_cursor": self.room.clock_cursor()}
        before = deepcopy(self.room.commands)
        self.assertEqual(managed("/api/manage/start", {**body, "room_id": "wrong-room"}, admin)[0], 409)
        self.assertEqual(managed("/api/manage/start", body, member)[0], 403)
        malformed = deepcopy(body)
        malformed["expected_cursor"]["current_point"] = False
        self.assertEqual(managed("/api/manage/start", malformed, admin)[0], 400)
        self.assertEqual(self.room.commands, before)
        original = server.ArenaHandler._write

        def disconnected(handler, data):
            if handler.path == "/api/manage/start":
                with patch.object(handler.wfile, "write", side_effect=BrokenPipeError("synthetic start disconnect")):
                    return original(handler, data)
            return original(handler, data)

        with patch.object(server.ArenaHandler, "_write", disconnected):
            with self.assertRaises(IncompleteRead):
                managed("/api/manage/start", body, admin)
        self.assertTrue(self.room.started)
        self.assertEqual(len(self.room.commands), len(before) + 1)
        committed = deepcopy(self.room.commands)
        archived = json.loads((server.ROOM_DATA / (self.rid + ".json")).read_text(encoding="utf-8"))
        self.assertEqual(archived["clock_cursor"], self.room.clock_cursor())
        self.assertEqual(managed("/api/manage/start", body, admin)[0], 409)
        self.assertEqual(managed("/api/manage/start", {}, admin)[0], 400)
        status, overview = managed("/api/manage/overview", token=admin)
        self.assertEqual(status, 200)
        self.assertTrue(overview["room"]["started"])
        self.assertEqual(overview["room"]["clock_cursor"], self.room.clock_cursor())
        status, _ = managed(f"/api/world/rooms/{self.rid}/start?view=organizer",
            {"revision": len(self.room.commands) + len(self.room.market.events), "expected_cursor": body["expected_cursor"]}, admin)
        self.assertEqual(status, 409)
        self.assertEqual(self.room.commands, committed)
