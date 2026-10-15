"""Archive bytes and failure boundaries for streamed room persistence."""
from contextlib import contextmanager
from copy import deepcopy
from datetime import date
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from arena import server
from arena.config import load_rules_for_date
from arena.decision_data import DecisionStore, new_record
from arena.management import Management
from arena.room import TrainingRoom, token_hash
from tests.unified_fixture import WorldAPITestCase


class RoomStreamSaveTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.directory = Path(self.temp.name)
        self.rid = "streamtest01"
        start = date(2026, 10, 12)
        self.room = TrainingRoom(load_rules_for_date(start), start, 73,
            token_hash("synthetic-host"), token_hash("synthetic-invite"),
            roster_saved=WorldAPITestCase.small_roster(), horizon_days=1,
            physical_options={"scenario": "normal", "npc_enabled": False})
        server.save_room(self.rid, self.room, directory=self.directory)
        self.target = self.directory / f"{self.rid}.json"
        self.before = self.target.read_bytes()

    def evidence(self):
        return new_record(self.rid, None, "organizer", "review",
            {"point": 0}, {"text": "合成训练🧪", "values": [0., -0., 1e-12, 1e20]},
            {"accepted": True})

    def test_streamed_archive_matches_legacy_bytes_and_field_order(self):
        self.room.pending_decisions.append(self.evidence())
        original_dump = json.dump
        expected = []

        def compare(payload, stream, **options):
            expected.append(json.dumps(payload, **options).encode("utf-8"))
            return original_dump(payload, stream, **options)

        with patch.object(json, "dump", side_effect=compare):
            server.save_room(self.rid, self.room, directory=self.directory)
        self.assertEqual(len(expected), 1)
        self.assertEqual(self.target.read_bytes(), expected[0])
        payload = json.loads(expected[0])
        self.assertEqual(payload["pending_decisions"][0]["intent"]["text"], "合成训练🧪")
        self.assertEqual(payload["clock_cursor"], self.room.clock_cursor())
        self.assertFalse((self.directory / f"{self.rid}.tmp").exists())

    def test_partial_write_close_and_replace_failures_keep_old_archive_and_live_state(self):
        original_open, original_replace = Path.open, Path.replace
        old_commands = deepcopy(self.room.commands)
        old_cursor = self.room.clock_cursor()

        for failure in ("write", "close", "replace"):
            with self.subTest(failure=failure):
                self.room.clock.error = None

                class Writer:
                    def __init__(self, stream):
                        self.stream, self.writes = stream, 0
                    def write(self, text):
                        self.writes += 1
                        if failure == "write" and self.writes == 4:
                            raise OSError("synthetic partial write")
                        return self.stream.write(text)

                @contextmanager
                def opened(path, *args, **kwargs):
                    with original_open(path, *args, **kwargs) as stream:
                        yield Writer(stream)
                    if failure == "close":
                        raise OSError("synthetic close failure")

                def replace(path, target):
                    if failure == "replace":
                        raise OSError("synthetic rename failure")
                    return original_replace(path, target)

                def change(candidate):
                    candidate.current_point += 1
                    candidate.commands.append({"type": "uncommitted-synthetic-probe"})

                with patch.object(server, "ROOM_DATA", self.directory), \
                     patch.object(Path, "open", opened), \
                     patch.object(Path, "replace", replace):
                    with self.assertRaises(server.RoomCommitError):
                        server._clock_candidate(self.room, self.rid, change)
                self.assertEqual(self.target.read_bytes(), self.before)
                self.assertEqual(self.room.commands, old_commands)
                self.assertEqual(self.room.clock_cursor(), old_cursor)
                self.assertFalse(self.room.clock.running)
                self.assertEqual(self.room.clock.error, "OSError")
                restored = server.load_room(self.rid, directory=self.directory,
                    management=Management(self.directory / "management.json"))
                self.assertEqual(restored.clock_cursor(), old_cursor)

    def test_encoding_failure_does_not_replace_or_publish_candidate(self):
        old_cursor = self.room.clock_cursor()

        def change(candidate):
            candidate.current_point += 1
            candidate.pending_decisions.append({"intent": "\ud800"})

        with patch.object(server, "ROOM_DATA", self.directory):
            with self.assertRaises(server.RoomCommitError):
                server._clock_candidate(self.room, self.rid, change)
        self.assertEqual(self.target.read_bytes(), self.before)
        self.assertEqual(self.room.clock_cursor(), old_cursor)
        self.assertEqual(self.room.pending_decisions, [])

    def test_decision_index_runs_after_archive_commit_and_failure_keeps_evidence(self):
        record = self.evidence()
        self.room.pending_decisions.append(record)

        def failed_index(records):
            payload = json.loads(self.target.read_text(encoding="utf-8"))
            self.assertEqual(payload["pending_decisions"], records)
            self.assertFalse((self.directory / f"{self.rid}.tmp").exists())
            raise OSError("synthetic index failure")

        with patch.object(DecisionStore, "append", side_effect=failed_index):
            server.save_room(self.rid, self.room, directory=self.directory)
        self.assertEqual(self.room.pending_decisions, [record])
        self.assertNotEqual(self.target.read_bytes(), self.before)
        server.save_room(self.rid, self.room, directory=self.directory)
        self.assertEqual(self.room.pending_decisions, [])
        indexed = DecisionStore(self.directory / "decisions.sqlite3").decisions(self.rid)
        self.assertEqual([row["id"] for row in indexed], [record["id"]])


if __name__ == "__main__":
    unittest.main()
