"""Real HTTP coverage of the teacher's management room configuration entry."""
from copy import deepcopy
from http.server import ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from unittest.mock import patch

from arena import server as api
from arena.management import Management
from arena.roster import make_roster
from test_shared_physical import tiny_room
import test_world_http_views as fixtures


class ManagementRoomConfigurationTests(unittest.TestCase):
    request = fixtures.WorldHttpViewTests.request

    def setUp(self):
        self.temp = TemporaryDirectory()
        self.old = api.MANAGEMENT, api.ROOM_DATA, api.ROOMS
        api.MANAGEMENT = Management(Path(self.temp.name) / "management.json")
        api.ROOM_DATA = Path(self.temp.name) / "rooms"
        api.ROOMS = {}
        template = tiny_room()
        self.roster_patch = patch("arena.room.make_roster", side_effect=lambda saved=None: make_roster(saved) if saved else template.roster)
        self.config_patch = patch("arena.room.roster_config", return_value=template.roster_settings)
        self.roster_patch.start()
        self.config_patch.start()
        self.http = ThreadingHTTPServer(("127.0.0.1", 0), api.ArenaHandler)
        self.thread = Thread(target=self.http.serve_forever, daemon=True)
        self.thread.start()
        self.base = "http://127.0.0.1:" + str(self.http.server_port)
        status, result = self.request("/api/manage/bootstrap", {
            "username": "teacher", "password": "LocalOnly-Pr8-379a", "name": "Teacher"})
        self.assertEqual(status, 201)
        self.admin = result["token"]

    def tearDown(self):
        self.http.shutdown()
        self.http.server_close()
        self.thread.join()
        api.MANAGEMENT, api.ROOM_DATA, api.ROOMS = self.old
        self.roster_patch.stop()
        self.config_patch.stop()
        self.temp.cleanup()

    def create(self, **options):
        return self.request("/api/manage/room", {
            "start_day": "2026-10-29", "seed": 42,
            "horizon_days": None, "clock": {"mode": "manual"}, **options}, self.admin)

    def organizer(self, rid):
        status, result = self.request("/api/world/rooms/" + rid + "?view=organizer", token=self.admin)
        self.assertEqual(status, 200)
        return result

    def test_crossmonth_options_assignment_and_start_use_same_authority(self):
        status, result = self.create(training_end_day="2026-11-05",
                                     physical_options={"scenario": "outage", "npc_enabled": False})
        self.assertEqual(status, 201)
        rid = result["room"]["id"]
        snapshot = self.organizer(rid)
        self.assertEqual(snapshot["room"]["id"], rid)
        self.assertEqual(snapshot["room"]["training_end_day"], "2026-11-05")
        self.assertEqual(snapshot["room"]["total_physical_steps"], 768)
        self.assertEqual(snapshot["organizer"]["config"]["start_day"], "2026-10-29")
        self.assertEqual(snapshot["organizer"]["config"]["end_day"], "2026-11-05")
        self.assertEqual(snapshot["organizer"]["config"]["scenario"], {
            "scenario": "outage", "npc_enabled": False, "synthetic_mixed_generation": True,
            "generation_portfolios": []})
        self.assertFalse(snapshot["room"]["scripted_opponent"])
        self.assertEqual(snapshot["room"]["clock"]["mode"], "manual")
        self.assertEqual(self.request("/api/manage/member", {
            "username": "buyer", "password": "LocalOnly-Pr8-379a", "name": "Buyer"}, self.admin)[0], 201)
        self.assertEqual(self.request("/api/manage/assign", {
            "username": "buyer", "seat_id": "load_cement_002"}, self.admin)[0], 200)
        login_status, login = self.request("/api/manage/login", {
            "username": "buyer", "password": "LocalOnly-Pr8-379a"})
        self.assertEqual(login_status, 200)
        token = login["token"]
        status, overview = self.request("/api/manage/overview", token=token)
        self.assertEqual(status, 200)
        self.assertEqual(overview["room_session"]["id"], rid)
        self.assertEqual(self.request("/api/manage/start", {}, self.admin)[0], 200)
        status, own = self.request("/api/world/rooms/" + rid + "?view=enterprise", token=token)
        self.assertEqual(status, 200)
        self.assertEqual(own["room"]["id"], rid)
        self.assertTrue(own["room"]["started"])
        self.assertEqual(own["own"]["actor"], "load_cement_002")
        self.assertEqual(list(api.ROOMS), [rid])

    def test_legacy_missing_options_preserve_month_end(self):
        status, result = self.request("/api/manage/room", {"start_day": "2026-10-29", "seed": 42}, self.admin)
        self.assertEqual(status, 201)
        snapshot = self.organizer(result["room"]["id"])
        self.assertEqual(snapshot["room"]["training_end_day"], "2026-10-31")
        self.assertEqual(snapshot["room"]["total_physical_steps"], 288)

    def test_invalid_explicit_options_do_not_create_or_change_management(self):
        invalid = (
            {"training_end_day": "2026-10-30"},
            {"training_end_day": "2027-10-31"},
            {"physical_options": {"scenario": "unknownscenario"}},
            {"physical_options": {"npc_enabled": "false"}},
            {"physical_options": []},
            {"physical_options": False},
        )
        for options in invalid:
            with self.subTest(options=options):
                before = deepcopy(api.MANAGEMENT.read())
                status, _ = self.create(**options)
                self.assertEqual(status, 400)
                self.assertEqual(api.MANAGEMENT.read(), before)
                self.assertEqual(api.ROOMS, {})
                self.assertFalse(api.ROOM_DATA.exists() and any(api.ROOM_DATA.iterdir()))


if __name__ == "__main__":
    unittest.main()
