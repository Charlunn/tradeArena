"""Management workflow permissions through the real HTTP handler."""

from http.server import ThreadingHTTPServer
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
import time
from zipfile import ZipFile
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from arena import server as arena_server
from arena.management import Management


class ManagementWorkflowTest(unittest.TestCase):
    def test_existing_first_admin_becomes_super_admin(self):
        with TemporaryDirectory() as folder:
            management = Management(Path(folder) / "management.json")
            data = management.read()
            management.create_account(data, "firstadmin", "first-pass-123", "首任", "admin")
            management.create_account(data, "secondadmin", "second-pass-123", "后任", "admin")
            migrated = management.read()
            self.assertEqual(migrated["accounts"]["firstadmin"]["role"], "super_admin")
            self.assertEqual(migrated["accounts"]["secondadmin"]["role"], "admin")

    def test_super_admin_can_manage_admins_and_revoke_access(self):
        with TemporaryDirectory() as folder:
            previous = arena_server.MANAGEMENT, arena_server.ROOM_DATA, arena_server.ROOMS
            arena_server.MANAGEMENT = Management(Path(folder) / "management.json")
            arena_server.ROOM_DATA = Path(folder) / "rooms"
            arena_server.ROOMS = {}
            server = ThreadingHTTPServer(("127.0.0.1", 0), arena_server.ArenaHandler)
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            base = f"http://127.0.0.1:{server.server_port}"

            def call(path, body=None, token=None):
                headers = {"Content-Type": "application/json"}
                if token:
                    headers["Authorization"] = f"Bearer {token}"
                request = Request(base + path, data=json.dumps(body).encode() if body is not None else None,
                                  headers=headers)
                for _ in range(200):
                    with urlopen(request) as response:
                        payload = json.load(response)
                        if response.status != 202 or body is not None:
                            return payload
                    time.sleep(.05)
                raise AssertionError("room restoration did not finish")

            try:
                root = call("/api/manage/bootstrap", {"username": "founder", "password": "initial-pass-123"})["token"]
                self.assertEqual(call("/api/manage/overview", token=root)["account"]["role"], "super_admin")
                call("/api/manage/administrator", {"username": "operator", "name": "组织员", "password": "admin-pass-123"}, root)
                operator = call("/api/manage/login", {"username": "operator", "password": "admin-pass-123"})["token"]
                call("/api/manage/member", {"username": "trainee", "name": "成员", "password": "member-pass-123"}, operator)
                room_id = call("/api/manage/room", {"start_day": "2026-10-28", "seed": 13, "clock": {"mode": "manual"}}, root)["room"]["id"]
                call("/api/manage/assign", {"username": "trainee", "seat_id": "load_cement_002"}, operator)
                trainee = call("/api/manage/login", {"username": "trainee", "password": "member-pass-123"})["token"]
                trainee_room_token = call("/api/manage/overview", token=trainee)["room_session"]["token"]
                self.assertEqual(call(f"/api/rooms/{room_id}", token=trainee_room_token)["viewer"]["seat_id"], "load_cement_002")
                call("/api/manage/account-password", {"username": "trainee", "password": "new-member-pass-123"}, root)
                with self.assertRaises(HTTPError) as old_trainee_room_access:
                    call(f"/api/rooms/{room_id}", token=trainee_room_token)
                self.assertEqual(old_trainee_room_access.exception.code, 403)
                old_trainee_room_access.exception.close()
                trainee = call("/api/manage/login", {"username": "trainee", "password": "new-member-pass-123"})["token"]
                trainee_room_token = call("/api/manage/overview", token=trainee)["room_session"]["token"]
                arena_server.ROOMS = {}
                self.assertEqual(call(f"/api/rooms/{room_id}", token=trainee_room_token)["viewer"]["seat_id"], "load_cement_002")
                operator_room_token = call("/api/manage/overview", token=operator)["room_session"]["token"]
                self.assertTrue(call(f"/api/rooms/{room_id}", token=operator_room_token)["viewer"]["host"])
                with self.assertRaises(HTTPError) as denied:
                    call("/api/manage/administrator", {"username": "other", "name": "其他", "password": "admin-pass-123"}, operator)
                self.assertEqual(denied.exception.code, 403)
                denied.exception.close()
                call("/api/manage/account-password", {"username": "operator", "password": "changed-pass-123"}, root)
                with self.assertRaises(HTTPError) as old_room_access:
                    call(f"/api/rooms/{room_id}", token=operator_room_token)
                self.assertEqual(old_room_access.exception.code, 403)
                old_room_access.exception.close()
                with self.assertRaises(HTTPError) as stale:
                    call("/api/manage/overview", token=operator)
                self.assertEqual(stale.exception.code, 403)
                stale.exception.close()
                operator = call("/api/manage/login", {"username": "operator", "password": "changed-pass-123"})["token"]
                operator_room_token = call("/api/manage/overview", token=operator)["room_session"]["token"]
                self.assertTrue(call(f"/api/rooms/{room_id}", token=operator_room_token)["viewer"]["host"])
                call("/api/manage/account-status", {"username": "operator", "enabled": False}, root)
                with self.assertRaises(HTTPError) as disabled_room_access:
                    call(f"/api/rooms/{room_id}", token=operator_room_token)
                self.assertEqual(disabled_room_access.exception.code, 403)
                disabled_room_access.exception.close()
                with self.assertRaises(HTTPError) as disabled:
                    call("/api/manage/overview", token=operator)
                self.assertEqual(disabled.exception.code, 403)
                disabled.exception.close()
                with self.assertRaises(HTTPError) as no_login:
                    call("/api/manage/login", {"username": "operator", "password": "changed-pass-123"})
                self.assertEqual(no_login.exception.code, 403)
                no_login.exception.close()
                call("/api/manage/account-status", {"username": "operator", "enabled": True}, root)
                self.assertEqual(call("/api/manage/login", {"username": "operator", "password": "changed-pass-123"})["account"]["role"], "admin")
            finally:
                server.shutdown(); server.server_close(); thread.join(timeout=2)
                arena_server.MANAGEMENT, arena_server.ROOM_DATA, arena_server.ROOMS = previous

    def test_bulk_creation_and_assignment_validate_entire_batch(self):
        with TemporaryDirectory() as folder:
            previous = arena_server.MANAGEMENT, arena_server.ROOM_DATA, arena_server.ROOMS
            arena_server.MANAGEMENT = Management(Path(folder) / "management.json")
            arena_server.ROOM_DATA = Path(folder) / "rooms"
            arena_server.ROOMS = {}
            server = ThreadingHTTPServer(("127.0.0.1", 0), arena_server.ArenaHandler)
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            base = f"http://127.0.0.1:{server.server_port}"

            def call(path, body=None, token=None):
                headers = {"Content-Type": "application/json"}
                if token:
                    headers["Authorization"] = f"Bearer {token}"
                request = Request(base + path, data=json.dumps(body).encode() if body is not None else None,
                                  headers=headers)
                for _ in range(200):
                    with urlopen(request) as response:
                        payload = json.load(response)
                        if response.status != 202 or body is not None:
                            return payload
                    time.sleep(.05)
                raise AssertionError("room restoration did not finish")

            try:
                admin = call("/api/manage/bootstrap", {"username": "trainer", "password": "admin-pass-123"})["token"]
                created = call("/api/manage/members-bulk", {"prefix": "team", "name_prefix": "学员",
                    "start": 1, "count": 3, "mode": "assigned"}, admin)["created"]
                self.assertEqual([row["username"] for row in created], ["team001", "team002", "team003"])
                self.assertEqual(len({row["password"] for row in created}), 3)
                self.assertEqual(call("/api/manage/login", {"username": "team001",
                    "password": created[0]["password"]})["account"]["role"], "member")
                with self.assertRaises(HTTPError) as duplicate:
                    call("/api/manage/members-bulk", {"prefix": "team", "name_prefix": "学员",
                        "start": 3, "count": 2}, admin)
                self.assertEqual(duplicate.exception.code, 400)
                duplicate.exception.close()
                self.assertNotIn("team004", [row["username"] for row in call("/api/manage/overview", token=admin)["members"]])
                call("/api/manage/room", {"start_day": "2026-10-28", "seed": 13, "clock": {"mode": "manual"}}, admin)
                assignments = [{"username": "team001", "seat_id": "load_cement_002"},
                               {"username": "team002", "seat_id": "gen_thermal_001"}]
                with self.assertRaises(HTTPError) as duplicate_seat:
                    call("/api/manage/assign-bulk", {"assignments": [assignments[0],
                        {"username": "team002", "seat_id": "load_cement_002"}]}, admin)
                self.assertEqual(duplicate_seat.exception.code, 400)
                duplicate_seat.exception.close()
                self.assertFalse(any(row["seat_id"] for row in call("/api/manage/overview", token=admin)["members"]))
                self.assertEqual(call("/api/manage/assign-bulk", {"assignments": assignments}, admin)["count"], 2)
                overview = call("/api/manage/overview", token=admin)
                self.assertEqual({row["username"]: row["seat_id"] for row in overview["members"]}["team002"], "gen_thermal_001")
                with self.assertRaises(HTTPError) as member_denied:
                    member_token = call("/api/manage/login", {"username": "team003",
                        "password": created[2]["password"]})["token"]
                    call("/api/manage/assign-bulk", {"assignments": [
                        {"username": "team003", "seat_id": "load_cement_003"}]}, member_token)
                self.assertEqual(member_denied.exception.code, 403)
                member_denied.exception.close()
            finally:
                server.shutdown(); server.server_close(); thread.join(timeout=2)
                arena_server.MANAGEMENT, arena_server.ROOM_DATA, arena_server.ROOMS = previous

    def test_admin_assignment_and_member_self_selection(self):
        with TemporaryDirectory() as folder:
            previous = arena_server.MANAGEMENT, arena_server.ROOM_DATA, arena_server.ROOMS
            arena_server.MANAGEMENT = Management(Path(folder) / "management.json")
            arena_server.ROOM_DATA = Path(folder) / "rooms"
            arena_server.ROOMS = {}
            server = ThreadingHTTPServer(("127.0.0.1", 0), arena_server.ArenaHandler)
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            base = f"http://127.0.0.1:{server.server_port}"

            def call(path, body=None, token=None):
                headers = {"Content-Type": "application/json"}
                if token:
                    headers["Authorization"] = f"Bearer {token}"
                request = Request(base + path, data=json.dumps(body).encode() if body is not None else None,
                                  headers=headers)
                for _ in range(200):
                    with urlopen(request) as response:
                        payload = json.load(response)
                        if response.status != 202 or body is not None:
                            return payload
                    time.sleep(.05)
                raise AssertionError("room restoration did not finish")

            try:
                self.assertTrue(call("/api/manage/bootstrap")["required"])
                admin = call("/api/manage/bootstrap", {"username": "trainer", "password": "admin-pass-123"})["token"]
                self.assertFalse(call("/api/manage/bootstrap")["required"])
                call("/api/manage/member", {"username": "member01", "password": "member-pass-1",
                                            "name": "成员甲", "mode": "assigned"}, admin)
                call("/api/manage/member", {"username": "member02", "password": "member-pass-2",
                                            "name": "成员乙", "mode": "self"}, admin)
                room = call("/api/manage/room", {"start_day": "2026-10-28", "seed": 13, "clock": {"mode": "manual"}}, admin)
                member1 = call("/api/manage/login", {"username": "member01", "password": "member-pass-1"})["token"]
                member2 = call("/api/manage/login", {"username": "member02", "password": "member-pass-2"})["token"]
                with self.assertRaises(HTTPError) as denied:
                    call("/api/manage/claim", {"seat_id": "load_cement_002"}, member1)
                self.assertEqual(denied.exception.code, 403)
                denied.exception.close()
                call("/api/manage/assign", {"username": "member01", "seat_id": "load_cement_002"}, admin)
                selected = call("/api/manage/claim", {"seat_id": "gen_thermal_001"}, member2)
                self.assertEqual(selected["seat"]["id"], "gen_thermal_001")
                first = call("/api/manage/overview", token=member1)
                self.assertEqual(first["seat"]["id"], "load_cement_002")
                self.assertEqual(call(f"/api/rooms/{room['room']['id']}", token=first["room_session"]["token"])
                                 ["viewer"]["seat_id"], "load_cement_002")
                call("/api/manage/start", {}, admin)
                self.assertTrue(call("/api/manage/overview", token=admin)["room"]["started"])
                day_view = call(f"/api/rooms/{room['room']['id']}?delivery_day=2026-10-31",
                                token=first["room_session"]["token"])
                self.assertEqual(len(day_view["own"]["available_buy_mwh"]), 24)
                self.assertEqual(len(day_view["own"]["available_sell_mwh"]), 24)
                self.assertTrue(all(value >= 0 for value in day_view["own"]["available_buy_mwh"]))
                with self.assertRaises(HTTPError) as invalid_day:
                    call(f"/api/rooms/{room['room']['id']}?delivery_day=2026-11-01",
                         token=first["room_session"]["token"])
                self.assertEqual(invalid_day.exception.code, 400)
                invalid_day.exception.close()
                current = arena_server.ROOMS[room['room']['id']]
                self.assertEqual(current.physical_options['npc_attention_protocol'],
                                 'staggered-baseline-v1')
                before = (current.current_point, len(current.commands), len(current.market.events))
                with self.assertRaises(HTTPError) as extra_round:
                    call(f"/api/rooms/{room['room']['id']}/ai-round", {}, room["room_session"]["token"])
                self.assertEqual(extra_round.exception.code, 400)
                extra_round.exception.close()
                current = arena_server.ROOMS[room['room']['id']]
                self.assertEqual((current.current_point, len(current.commands),
                                  len(current.market.events)), before)
                call(f"/api/rooms/{room['room']['id']}/clock-step",
                     {'expected_cursor': current.clock_cursor()}, room["room_session"]["token"])
                report = call("/api/manage/decision-report", token=admin)
                self.assertGreater(report["summary"]["by_controller"].get("ai", 0), 0)
                self.assertGreaterEqual(report["summary"]["by_controller"].get("organizer", 0), 1)
                with self.assertRaises(HTTPError) as rejected:
                    call(f"/api/rooms/{room['room']['id']}/orders",
                         {"side": "buy", "delivery_day": "2026-10-30", "period": 0,
                          "price": 999, "quantity_mwh": 1}, first["room_session"]["token"])
                self.assertEqual(rejected.exception.code, 400)
                rejected.exception.close()
                call(f"/api/rooms/{room['room']['id']}/orders",
                     {"side": "buy", "delivery_day": "2026-10-30", "period": 0,
                      "price": 0.2, "quantity_mwh": 0.01}, first["room_session"]["token"])
                report = call(f"/api/manage/decision-report?seat_id=load_cement_002", token=admin)
                self.assertTrue(any(row["controller"] == "human" and row["outcome"]["accepted"] is True
                                    for row in report["recent"]))
                human = next(row for row in report["recent"]
                             if row["controller"] == "human" and row["outcome"]["accepted"] is False)
                annotation = call("/api/manage/annotate-decision", {
                    "decision_id": human["id"], "label_key": "decision_quality",
                    "label_value": "poor", "confidence": 0.9,
                    "rationale": "报价超出本场上限"}, admin)
                self.assertGreater(annotation["id"], 0)
                exported = call("/api/manage/decision-export", token=admin)
                self.assertEqual(exported["manifest"]["source"], "synthetic_training_room")
                self.assertEqual(len(exported["expert_annotations"]), 1)
                self.assertNotIn("token_digest", json.dumps(exported))
                request = Request(base + "/api/manage/decision-archive",
                                  headers={"Authorization": f"Bearer {admin}"})
                with urlopen(request) as response, ZipFile(BytesIO(response.read())) as archive:
                    self.assertIn("decisions.jsonl", archive.namelist())
                    self.assertIn("expert_annotations.jsonl", archive.namelist())
                    self.assertNotIn("token_digest", archive.read("commands.jsonl").decode())
                before_restart = call("/api/manage/decision-report", token=admin)["summary"]
                arena_server.ROOMS = {}
                self.assertEqual(call("/api/manage/decision-report", token=admin)["summary"], before_restart)
            finally:
                server.shutdown(); server.server_close(); thread.join(timeout=2)
                arena_server.MANAGEMENT, arena_server.ROOM_DATA, arena_server.ROOMS = previous


if __name__ == "__main__":
    unittest.main()
