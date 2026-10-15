"""Focused regression for the new gate's concurrency and expiry contract."""
from dataclasses import replace
from threading import Event, Thread
from time import sleep
import unittest

from arena.arrival_ingress import IngressGate, AdmissionBusy, AdmissionExpired


class AdmissionTests(unittest.TestCase):
    def setUp(self):
        self.now = 10.
        self.gate = IngressGate(per_room=2, total=3, lifetime=2, clock=lambda: self.now)

    def admit(self, room="a"):
        return self.gate.admit(room, lambda now: ("2026-10-28", 40, int(now * 1000)))

    def test_arrival_order_and_room_independence(self):
        a, b, other = self.admit(), self.admit(), self.admit("b")
        self.assertLess(a.sequence, b.sequence)
        self.assertIs(self.gate.first("a"), a)
        self.assertIs(self.gate.validate(other), other)
        with self.assertRaises(AdmissionBusy): self.gate.validate(b)
        self.gate.release(a)
        self.assertIs(self.gate.validate(b), b)

    def test_capacity_and_idempotent_release(self):
        a, b = self.admit(), self.admit()
        with self.assertRaises(AdmissionBusy): self.admit()
        c = self.admit("b")
        with self.assertRaises(AdmissionBusy): self.admit("c")
        self.gate.release(a); self.gate.release(a)
        self.assertEqual(self.gate._count, 2)
        self.gate.release(b); self.gate.release(c)
        self.assertEqual(self.gate._rooms, {})

    def test_expired_priority_cannot_be_reused(self):
        a = self.admit()
        self.now = 13.
        self.assertIsNone(self.gate.first("a"))
        with self.assertRaises(AdmissionExpired): self.gate.validate(a)
        b = self.admit()
        self.assertGreater(b.received_at, a.received_at)
        self.assertGreater(b.sequence, a.sequence)
        with self.assertRaises(AdmissionExpired): self.gate.validate(replace(b))

    def test_waiter_wakes_after_release(self):
        a, b = self.admit(), self.admit()
        entered, done = Event(), Event()
        def wait():
            entered.set(); self.gate.wait_turn(b); done.set()
        thread = Thread(target=wait, daemon=True); thread.start()
        self.assertTrue(entered.wait(1)); self.assertFalse(done.wait(.02))
        self.gate.release(a)
        self.assertTrue(done.wait(1)); thread.join(1)
        self.gate.release(b)

    def test_inflight_commit_keeps_barrier_but_waiters_expire(self):
        a, b = self.admit(), self.admit()
        self.gate.claim(a)
        self.now = 13.
        self.assertIs(self.gate.first("a"), a)
        with self.assertRaises(AdmissionExpired): self.gate.validate(b)
        self.gate.release(replace(a))
        self.assertIs(self.gate.validate(a), a)
        self.gate.release(a)
        self.assertIsNone(self.gate.first("a"))

    def test_abandoned_head_expiry_wakes_valid_later_waiter(self):
        gate = IngressGate(lifetime=.25)
        a = gate.admit("a", lambda now: ())
        sleep(.12)
        b = gate.admit("a", lambda now: ())
        self.assertIs(gate.wait_turn(b), b)
        self.assertLess(gate.clock(), b.expires_at)
        with self.assertRaises(AdmissionExpired): gate.validate(a)
        gate.release(b)

    def test_capture_failure_does_not_reserve_priority(self):
        with self.assertRaises(ValueError):
            self.gate.admit("a", lambda now: ({"mutable": True},))
        self.assertEqual(self.gate._count, 0)
        self.assertIsNone(self.gate.first("a"))


if __name__ == "__main__": unittest.main()
