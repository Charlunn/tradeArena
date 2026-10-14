"""Real room clock/frontier integration on a bounded synthetic roster."""
from datetime import date
from unittest.mock import patch
import arena.server as server
from arena.arrival_runtime import capture_frame
from arena.arrival_ingress import IngressGate, AdmissionExpired
from arena.npc_arrivals import POINT
from tests.unified_fixture import WorldAPITestCase


class ArrivalRuntimeTests(WorldAPITestCase):
    def setUp(self):
        super().setUp()
        self.old_gate = server.ARRIVAL_GATE
        self.old_reserved = server.ARRIVAL_RESERVED
        server.ARRIVAL_GATE = IngressGate()
        server.ARRIVAL_RESERVED = {}
        self.rid, self.room = self.create_room(clock={"mode": "timed", "trading_seconds": 60}, npc_enabled=True)
        self.room.physical_options.update(npc_policy="enterprise-reconstruction-v1", npc_arrivals=True)
        server._start_room_clock(self.room, self.rid, {})
        self.assertEqual(len(self.room.market.orders), 0)

    def tearDown(self):
        server.ARRIVAL_GATE = self.old_gate
        server.ARRIVAL_RESERVED = self.old_reserved
        super().tearDown()

    def admit_at(self, target):
        return server.ARRIVAL_GATE.admit(self.rid,
            lambda now: (self.room.trading_day.isoformat(), self.room.current_point,
                         target, "8" * 64, "trading"))

    def test_waiting_human_stops_scheduler_at_original_frontier(self):
        ticket = self.admit_at(1000)
        self.room.clock._anchor -= 100
        anchor = self.room.clock._anchor
        server._drain_room_clock(self.rid, self.room)
        self.assertEqual(self.room.current_point, 40)
        self.assertEqual(self.room.npc_arrival_cursor, 1000)
        self.assertEqual(self.room.clock._anchor, anchor)
        self.assertEqual(len(self.room.market.orders), 0)
        context = server.ARRIVAL_REQUEST.set(ticket)
        try:
            server._drain_room_clock(self.rid, self.room)
            server._clock_candidate(self.room, self.rid, lambda room:
                room.submit("load_cement_002", "buy", date(2026, 10, 30), 12, .284, .1),
                freeze_on_operation_error=False)
            self.assertEqual(next(iter(self.room.market.orders.values())).agent_id, "load_cement_002")
        finally:
            server.ARRIVAL_GATE.release(ticket); server.ARRIVAL_REQUEST.reset(context)
        server._drain_room_clock(self.rid, self.room)
        self.assertEqual(self.room.current_point, 41)
        self.assertGreater(len(self.room.market.orders), 1)
        restored = server.load_room(self.rid)
        self.assertEqual(list(restored.market.events), list(self.room.market.events))
        self.assertEqual(restored.npc_arrival_queue.export(), self.room.npc_arrival_queue.export())

    def test_pause_does_not_advance_arrivals_on_poll(self):
        self.room.clock.pause()
        before = self.room.npc_arrival_queue.export()
        for _ in range(3): self.assertFalse(server._drain_room_clock(self.rid, self.room))
        self.assertEqual(before, self.room.npc_arrival_queue.export())

    def test_processing_error_freezes_pending_later_arrival(self):
        ticket = self.admit_at(100_000_000)
        self.room.clock.pause()
        self.room.clock.error = "SyntheticPersistenceFailure"
        before = self.room.npc_arrival_queue.export()
        context = server.ARRIVAL_REQUEST.set(ticket)
        try:
            self.assertFalse(server._drain_room_clock(self.rid, self.room))
            self.assertEqual(before, self.room.npc_arrival_queue.export())
            self.assertEqual(len(self.room.market.orders), 0)
        finally:
            server.ARRIVAL_GATE.release(ticket); server.ARRIVAL_REQUEST.reset(context)

    def test_world_trade_rejects_processing_failure_but_allows_deliberate_pause(self):
        self.room.clock.pause()
        self.room.clock.error = "SyntheticPersistenceFailure"
        body = {"revision": -1, "side": "buy", "hour": 12,
                "quantity_mwh": .1, "price_yuan_per_mwh": 284,
                "delivery_day": "2026-10-30"}
        status, payload = self.world(self.rid, "orders", body, self.alice, method="POST")
        self.assertEqual(status, 400)
        self.assertIn("processing error", payload["error"])
        self.assertEqual(len(self.room.market.orders), 0)
        self.room.clock.error = None
        status, payload = self.world(self.rid, "orders", body, self.alice, method="POST")
        self.assertEqual(status, 200)
        self.assertEqual(self.room.market.actions_used("load_cement_002"), 1)

    def test_clock_projection_and_reserved_equal_time(self):
        self.room.clock._anchor = 100.
        self.room.clock.remaining_seconds = 3.
        frame = capture_frame(self.room, 101.5)
        self.assertEqual(frame[2], POINT // 2)
        after = capture_frame(self.room, 101.5, (frame[0], frame[2], None))
        self.assertEqual(after[3], "f" * 64)

    def test_deadline_admission_advances_once_before_trade(self):
        ticket = self.admit_at(POINT)
        self.room.clock._anchor -= 100
        # A GET does not overtake the waiting command at the next boundary.
        server._drain_room_clock(self.rid, self.room)
        self.assertEqual(self.room.current_point, 40)
        context = server.ARRIVAL_REQUEST.set(ticket)
        try:
            server._drain_room_clock(self.rid, self.room)
            self.assertEqual(self.room.current_point, 41)
            self.assertEqual(self.room.npc_arrival_cursor, POINT)
        finally:
            server.ARRIVAL_GATE.release(ticket); server.ARRIVAL_REQUEST.reset(context)
