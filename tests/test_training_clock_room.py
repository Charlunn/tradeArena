import json
import sqlite3
from datetime import date
from http.server import ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from time import monotonic
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from arena.config import load_rules_for_date
from arena.decision_data import DecisionStore, new_record
from arena.management import Management
from arena.room import TrainingRoom, token_hash
from arena.training_clock import TrainingClock
import arena.server as arena_server


def make_room(*, clock=None, seed=13):
    day = date(2026, 10, 28)
    return TrainingRoom(load_rules_for_date(day), day, seed,
                        token_hash("organizer-token"), token_hash("INVITE42"),
                        clock_options=clock)


class TrainingClockRoomTests(unittest.TestCase):
    def test_ordinary_commit_does_not_postpone_current_clock_deadline(self):
        clock = TrainingClock("timed", 60)
        with patch("arena.training_clock.monotonic", return_value=100):
            clock.begin()
        room = SimpleNamespace(clock=clock, physical=SimpleNamespace(step=40))
        with patch("arena.training_clock.monotonic", return_value=102), \
                patch.object(arena_server, "save_room"):
            arena_server._clock_candidate(room, "clockroom001", lambda candidate: None)
        self.assertEqual(room.clock._remaining(102), 1)
        self.assertTrue(room.clock.due(103))

    def test_physical_commit_keeps_full_window_after_slow_save(self):
        clock = TrainingClock("timed", 60)
        with patch("arena.training_clock.monotonic", return_value=100):
            clock.begin()
        room = SimpleNamespace(clock=clock, physical=SimpleNamespace(step=40))
        def advance(candidate):
            candidate.physical.step += 1
            candidate.clock.sync("trading", 1)
            candidate.clock.reset_interval(103)
        with patch("arena.training_clock.monotonic", return_value=105), \
                patch.object(arena_server, "save_room"):
            arena_server._clock_candidate(room, "clockroom001", advance)
        self.assertFalse(room.clock.due(107))
        self.assertTrue(room.clock.due(108))

    def test_resume_commit_preserves_paused_remainder_after_saving(self):
        clock = TrainingClock("timed", 60)
        with patch("arena.training_clock.monotonic", return_value=100):
            clock.begin()
        clock.pause(101)
        room = SimpleNamespace(clock=clock, physical=SimpleNamespace(step=40))
        with patch("arena.training_clock.monotonic", return_value=205), \
                patch.object(arena_server, "save_room"):
            arena_server._clock_candidate(room, "clockroom001", lambda candidate: candidate.clock.resume(200))
        self.assertEqual(room.clock._remaining(205), 2)
        self.assertTrue(room.clock.due(207))

    def test_clock_options_validate_bounds_and_default_to_manual(self):
        self.assertEqual(TrainingClock.from_options().mode, "manual")
        self.assertEqual(TrainingClock.from_options({"mode": "timed"}).trading_seconds, 300)
        for options in ({"mode": "fast"}, {"mode": "timed", "trading_seconds": 59},
                        {"mode": "timed", "trading_seconds": True},
                        {"mode": "timed", "delivery_seconds_per_step": 3601},
                        {"mode": "timed", "unknown": 1}):
            with self.subTest(options=options), self.assertRaises(ValueError):
                TrainingClock.from_options(options)

    def test_full_day_ticks_match_advance_day_and_stop_post_cutoff_ai(self):
        legacy, adapted = make_room(seed=77), make_room(seed=77)
        legacy.start()
        adapted.start()
        legacy.advance_day()
        for _ in range(20):
            adapted.advance_tick()
        self.assertEqual(adapted.current_point, 60)
        self.assertEqual(adapted.clock.phase, "delivery")
        self.assertEqual(adapted.clock.trade_step, 20)
        ai_at_cutoff = adapted.ai_rounds_today
        self.assertEqual(ai_at_cutoff, 3)
        for _ in range(4):
            adapted.advance_tick()
        self.assertEqual(adapted.ai_rounds_today, ai_at_cutoff)
        for _ in range(32):
            adapted.advance_tick()
        self.assertEqual(adapted.trading_day, legacy.trading_day)
        self.assertEqual(adapted.current_point, legacy.current_point)
        self.assertEqual(adapted.clock.phase, "trading")
        self.assertEqual(adapted.clock.trade_step, 0)
        self.assertEqual(adapted.market.events, legacy.market.events)
        self.assertEqual(adapted.public_spot, legacy.public_spot)
        self.assertEqual(adapted.settlements, legacy.settlements)
        self.assertEqual(adapted.ai_rounds_today, legacy.ai_rounds_today)
        self.assertEqual(adapted.ai_rounds_today, legacy.ai_rounds_today)

    def test_manual_point20_and_delivery_steps_map_to_existing_ticks(self):
        room = make_room()
        room.start()
        self.assertEqual(room.clock.simulated_trading_time, "10:00")
        for _ in range(20):
            room.advance_tick()
        self.assertEqual(room.current_point, 60)
        self.assertEqual(room.clock.simulated_trading_time, "15:00")
        self.assertFalse(room.clock_can_trade())
        before = room.ai_rounds_today
        for _ in range(4):
            room.advance_tick()
        self.assertEqual(room.current_point, 64)
        self.assertEqual(room.ai_rounds_today, before)

    def test_restart_restores_clock_paused_and_checks_economic_cursor(self):
        room = make_room(clock={"mode": "timed", "trading_seconds": 60,
                                "delivery_seconds_per_step": 2})
        room.start()
        room.advance_tick()
        with TemporaryDirectory() as folder:
            data = Path(folder)
            arena_server.save_room("clockroom001", room, directory=data)
            restored = arena_server.load_room("clockroom001", directory=data,
                                               management=Management(data / "management.json"))
            self.assertEqual(restored.clock.phase, "trading")
            self.assertEqual(restored.clock.trade_step, 1)
            self.assertFalse(restored.clock.running)
            payload_path = data / "clockroom001.json"
            payload = json.loads(payload_path.read_text(encoding="utf-8"))
            payload["clock_cursor"]["current_point"] += 1
            payload_path.write_text(json.dumps(payload), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "cursor"):
                arena_server.load_room("clockroom001", directory=data,
                                       management=Management(data / "management.json"))

    def test_due_consumes_one_step_and_http_closes_trades_at_15(self):
        room = make_room(clock={"mode": "timed", "trading_seconds": 60,
                                "delivery_seconds_per_step": 2})
        room.start()
        # The scheduler and a request racing at the same deadline both use this
        # room-level due gate, and a late scheduler consumes only one point.
        room.clock._anchor = monotonic() - 100
        self.assertTrue(room.clock.due())
        old_data = arena_server.ROOM_DATA
        with TemporaryDirectory() as folder:
            arena_server.ROOM_DATA = Path(folder)
            try:
                arena_server._advance_clock_once(room, "clockroom002")
            finally:
                arena_server.ROOM_DATA = old_data
        self.assertEqual(room.current_point, 41)
        self.assertFalse(room.clock.due())

        with TemporaryDirectory() as folder:
            old_data, old_rooms = arena_server.ROOM_DATA, arena_server.ROOMS
            arena_server.ROOM_DATA, arena_server.ROOMS = Path(folder), {}
            server = ThreadingHTTPServer(("127.0.0.1", 0), arena_server.ArenaHandler)
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            base = f"http://127.0.0.1:{server.server_port}"

            def call(path, body=None, token=None):
                data = json.dumps(body).encode() if body is not None else None
                headers = {"Content-Type": "application/json"}
                if token:
                    headers["Authorization"] = f"Bearer {token}"
                request = Request(base + path, data=data, headers=headers)
                with urlopen(request) as response:
                    return json.load(response)

            try:
                created = call("/api/rooms", {"start_day": "2026-10-28", "seed": 13,
                                               "clock": {"mode": "timed", "trading_seconds": 60,
                                                         "delivery_seconds_per_step": 2}})
                path = f"/api/rooms/{created['id']}"
                joined = call(path + "/join", {"invite_code": created["invite_code"],
                                                "seat_id": "load_cement_002", "name": "成员"})
                call(path + "/start", {}, created["host_token"])
                call(path + "/clock-pause", {}, created["host_token"])
                call(path + "/clock-end-trading", {}, created["host_token"])
                current = arena_server.ROOMS[created["id"]]
                self.assertEqual(current.current_point, 60)
                self.assertEqual(current.clock.phase, "delivery")
                ai_before = current.ai_rounds_today
                with self.assertRaises(HTTPError) as closed:
                    call(path + "/orders", {"side": "buy", "delivery_day": "2026-10-30",
                                              "period": 0, "price": .08,
                                              "quantity_mwh": .001}, joined["seat_token"])
                self.assertEqual(closed.exception.code, 400)
                closed.exception.close()
                for _ in range(4):
                    call(path + "/clock-step", {}, created["host_token"])
                self.assertEqual(current.current_point, 64)
                self.assertEqual(current.ai_rounds_today, ai_before)
            finally:
                server.shutdown()
                server.server_close()
                thread.join(timeout=2)
                arena_server.ROOM_DATA, arena_server.ROOMS = old_data, old_rooms

    def test_save_failure_discards_candidate_and_stops_automatic_retry(self):
        room = make_room(clock={"mode": "timed", "trading_seconds": 60,
                                "delivery_seconds_per_step": 2})
        room.start()
        before = (room.current_point, list(room.commands), list(room.market.events),
                  dict(room.public_spot))
        room.clock._anchor = monotonic() - 10
        with patch.object(arena_server, "save_room", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                arena_server._drain_room_clock("clockroom003", room)
        self.assertEqual((room.current_point, room.commands, room.market.events,
                          room.public_spot), before)
        self.assertFalse(room.clock.running)
        self.assertEqual(room.clock.error, "OSError")
        self.assertFalse(room.clock.due())
        with self.assertRaisesRegex(ValueError, "stopped after an error"):
            arena_server._advance_clock_once(room, "clockroom003")

    def test_decision_index_failure_keeps_committed_clock_and_retries_from_archive(self):
        room = make_room(clock={"mode": "timed", "trading_seconds": 60,
                                "delivery_seconds_per_step": 2})
        room.start()
        room_id = "clockroom006"
        room.room_id = room_id
        room.record_decisions = True
        record = new_record(room_id, None, "organizer", "clock_review",
                            {"trading_day": room.trading_day.isoformat(), "point": 40,
                             "market_event_index": len(room.market.events)},
                            {"action": "test"}, {"accepted": True})

        with TemporaryDirectory() as folder:
            directory = Path(folder)
            old_data = arena_server.ROOM_DATA
            arena_server.ROOM_DATA = directory
            try:
                arena_server.save_room(room_id, room)
                room.pending_decisions.append(record)
                room.clock._anchor = monotonic() - 10
                with patch.object(DecisionStore, "append",
                                  side_effect=OSError("sqlite unavailable")):
                    self.assertTrue(arena_server._drain_room_clock(room_id, room))

                self.assertEqual(room.current_point, 41)
                self.assertEqual(room.clock.trade_step, 1)
                self.assertIsNone(room.clock.error)
                self.assertIn(record, room.pending_decisions)
                with patch.object(DecisionStore, "append",
                                  side_effect=sqlite3.OperationalError("database locked")):
                    arena_server.save_room(room_id, room)
                self.assertIn(record, room.pending_decisions)
                archive = json.loads((directory / f"{room_id}.json").read_text(encoding="utf-8"))
                self.assertEqual(archive["clock_cursor"]["current_point"], 41)
                self.assertIn(record["id"], {row["id"] for row in archive["pending_decisions"]})

                restored = arena_server.load_room(
                    room_id, directory=directory,
                    management=Management(directory / "management.json"))
                self.assertEqual(restored.current_point, 41)
                self.assertEqual(restored.clock.trade_step, 1)
                indexed = DecisionStore(directory / "decisions.sqlite3").decisions(room_id)
                self.assertIn(record["id"], {row["id"] for row in indexed})
            finally:
                arena_server.ROOM_DATA = old_data

    def test_tick_failure_discards_partial_ai_tick(self):
        room = make_room()
        room.start()
        before = (room.current_point, list(room.commands), list(room.market.events),
                  dict(room.public_spot))

        def fail_ai(_self, _round_number):
            raise RuntimeError("synthetic AI failure")

        with patch.object(TrainingRoom, "_ai_orders", fail_ai):
            with self.assertRaisesRegex(RuntimeError, "synthetic AI failure"):
                arena_server._advance_clock_once(room, "clockroom004")
        self.assertEqual((room.current_point, room.commands, room.market.events,
                          room.public_spot), before)
        self.assertFalse(room.clock.running)
        self.assertEqual(room.clock.error, "RuntimeError")
        with self.assertRaisesRegex(ValueError, "stopped after an error"):
            arena_server._advance_clock_once(room, "clockroom004")

    def test_start_save_failure_does_not_publish_a_running_room(self):
        room = make_room(clock={"mode": "timed", "trading_seconds": 60,
                                "delivery_seconds_per_step": 2})
        before_commands = list(room.commands)
        with patch.object(arena_server, "save_room", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                arena_server._start_room_clock(room, "clockroom005", {"point": 0})
        self.assertFalse(room.started)
        self.assertEqual(room.clock.phase, "waiting")
        self.assertFalse(room.clock.running)
        self.assertEqual(room.clock.error, "OSError")
        self.assertEqual(room.commands, before_commands)
        self.assertFalse(room.clock.due())


if __name__ == "__main__":
    unittest.main()
