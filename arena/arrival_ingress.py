"""Bounded server-owned admission tickets, independent of economic execution.

Admit only after a complete validated request body. Callers must not hold a
room or management lock while waiting for their turn. The short publication
lock also protects reads of a room's current clock frame; it is never held
through simulation, persistence, response encoding or socket writes.

This primitive does not grant permissions and is not an idempotency receipt.
The HTTP adapter must still authenticate, validate and commit each request.
"""
from collections import deque
from dataclasses import dataclass
from math import isfinite
from threading import Condition, RLock
from time import monotonic


class AdmissionExpired(ValueError):
    pass


class AdmissionBusy(ValueError):
    pass


@dataclass(frozen=True)
class Ticket:
    room_id: str
    sequence: int
    received_at: float
    expires_at: float
    frame: tuple


class IngressGate:
    def __init__(self, *, per_room=64, total=512, lifetime=120., clock=monotonic):
        if type(per_room) is not int or type(total) is not int or not 1 <= per_room <= total:
            raise ValueError("invalid admission capacity")
        if type(lifetime) not in (int, float) or not isfinite(lifetime) or not 0 < lifetime <= 3600:
            raise ValueError("invalid admission lifetime")
        self.lock = RLock()
        self.changed = Condition(self.lock)
        self._rooms = {}
        self._claimed = set()
        self._count = self._sequence = 0
        self.per_room, self.total, self.lifetime = per_room, total, lifetime
        self.clock = clock

    def _expire(self, now):
        expired = False
        for room_id in list(self._rooms):
            queue = self._rooms[room_id]
            kept = deque(item for item in queue if
                         item.sequence in self._claimed or item.expires_at > now)
            self._count -= len(queue) - len(kept)
            expired = expired or len(queue) != len(kept)
            if kept:
                self._rooms[room_id] = kept
            else:
                del self._rooms[room_id]
        if expired:
            self.changed.notify_all()

    def admit(self, room_id, capture):
        """Capture immutable server clock data before waiting for economic locks.

        capture(now) runs inside the short publication lock and returns a tuple.
        No token, account or request payload is retained in the registry.
        """
        if not isinstance(room_id, str) or not 1 <= len(room_id) <= 128:
            raise ValueError("invalid room identity")
        with self.changed:
            now = self.clock()
            self._expire(now)
            queue = self._rooms.get(room_id, ())
            if len(queue) >= self.per_room or self._count >= self.total:
                raise AdmissionBusy("trading admission queue is full; no operation executed")
            frame = capture(now)
            if type(frame) is not tuple or any(type(v) not in (str, int, float, bool, type(None)) for v in frame):
                raise ValueError("admission frame must contain immutable scalars")
            self._sequence += 1
            ticket = Ticket(room_id, self._sequence, now, now + self.lifetime, frame)
            self._rooms.setdefault(room_id, deque()).append(ticket)
            self._count += 1
            self.changed.notify_all()
            return ticket

    def blocks_clock(self, room_id, day, point):
        """Only authenticated pre-deadline frames may delay that boundary."""
        with self.changed:
            self._expire(self.clock())
            return any(t.frame and t.frame[0] == day and t.frame[1] == point
                       and t.frame[4] == "trading" for t in self._rooms.get(room_id, ()))

    def first(self, room_id):
        with self.changed:
            self._expire(self.clock())
            queue = self._rooms.get(room_id)
            return queue[0] if queue else None

    def validate(self, ticket, *, require_first=True):
        """Recheck after acquiring the room lock, including expiry during waits."""
        with self.changed:
            self._expire(self.clock())
            queue = self._rooms.get(ticket.room_id, ())
            # Identity, not merely equal user-constructible values, owns admission.
            if not any(item is ticket for item in queue):
                raise AdmissionExpired("admission expired or released; no operation executed")
            if require_first and queue[0] is not ticket:
                raise AdmissionBusy("an earlier request is still pending")
            return ticket

    def claim(self, ticket):
        """Pin the head after obtaining economic locks, until commit/cleanup.

        Expiry only cancels requests that have not begun execution. A transaction
        already saving must keep its barrier until it either commits or fails.
        """
        with self.changed:
            self.validate(ticket)
            self._claimed.add(ticket.sequence)
            return ticket

    def wait_turn(self, ticket):
        """Wait outside economic locks; expires rather than backdating a retry."""
        with self.changed:
            while True:
                self.validate(ticket, require_first=False)
                if self._rooms[ticket.room_id][0] is ticket:
                    return ticket
                queue = self._rooms[ticket.room_id]
                deadline = min(item.expires_at for item in queue
                               if item.sequence not in self._claimed)
                self.changed.wait(max(.001, deadline - self.clock()))

    def release(self, ticket):
        """Idempotent cleanup; call before writing a response to a slow client."""
        if ticket is None:
            return
        with self.changed:
            queue = self._rooms.get(ticket.room_id)
            if queue and any(item is ticket for item in queue):
                self._claimed.discard(ticket.sequence)
            if queue:
                kept = deque(item for item in queue if item is not ticket)
                self._count -= len(queue) - len(kept)
                if kept:
                    self._rooms[ticket.room_id] = kept
                else:
                    del self._rooms[ticket.room_id]
            self.changed.notify_all()
