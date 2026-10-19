"""Deterministic sub-interval attendance primitives for opt-in room execution.

Times are integer simulated microseconds after 10:00. This module owns no
threads, wall clock, market, credentials or cross-participant decision memory.
The eventual room transaction must own execution, ingress admission and replay.
"""
from dataclasses import dataclass, field
from datetime import date
from hashlib import sha256
from heapq import heappush, heappop
import json

POLICY_VERSION = "enterprise-arrivals-v1"
SECOND = 1_000_000
POINT = 900 * SECOND
CLOSE = 20 * POINT


def _fraction(seed, day, actor, purpose):
    digest = sha256(f"{POLICY_VERSION}:{seed}:{day}:{actor}:{purpose}".encode()).digest()
    return int.from_bytes(digest[:8], "big")


def attendance_times(seed: int, day: date, actor_id: str, profile) -> tuple[int, ...]:
    """Synthetic response offsets, not fitted Qinghai participation statistics.

    Opening reactions occupy 0.2–120 simulated seconds, with more observations
    near open. Later attendance retains the existing bounded profile windows.
    The server must not turn these into pre-start synchronous declarations.
    """
    if type(seed) is not int or not isinstance(day, date) or not isinstance(actor_id, str) or not actor_id:
        raise ValueError("invalid attendance identity")
    raw = _fraction(seed, day.isoformat(), actor_id, "opening")
    # Integer-square weighting avoids platform-dependent PRNG/float rounding.
    offset = 200_000 + (119_800_000 * raw * raw // ((2**64 - 1) ** 2))
    times = [offset]
    if profile.attention not in {"opening", "periodic", "active"}:
        raise ValueError("invalid attention policy")
    if profile.attention != "opening":
        if type(profile.interval_points) is not int or profile.interval_points < 1:
            raise ValueError("invalid attention interval")
        for point in range(1, 20):
            if (point - profile.phase) % profile.interval_points == 0:
                jitter = 200_000 + _fraction(seed, day.isoformat(), actor_id, f"attention:{point}") % 119_800_001
                times.append(point * POINT + jitter)
    return tuple(times)


def preparation_delay(seed: int, day: date, actor_id: str, intent_id: str) -> int:
    """A synthetic positive delay per batch, independent of other actors."""
    return 200_000 + _fraction(seed, day.isoformat(), actor_id, "submit:" + intent_id) % 4_800_001


@dataclass(order=True, frozen=True)
class Arrival:
    at: int
    tie: str
    event_id: str = field(compare=False)
    actor_id: str = field(compare=False)
    kind: str = field(compare=False)
    payload_json: str = field(compare=False)

    def __deepcopy__(self, memo):
        # Values are immutable; the queue heap/index/cursor still copy normally.
        expected = {"at": int, "tie": str, "event_id": str, "actor_id": str,
                    "kind": str, "payload_json": str}
        if (type(self) is Arrival and self.__dict__.keys() == expected.keys()
                and all(type(getattr(self, key)) is cls for key, cls in expected.items())):
            memo[id(self)] = self
            return self
        # Do not accidentally share subclasses or future mutable extensions.
        from copy import deepcopy
        result = object.__new__(type(self))
        memo[id(self)] = result
        for key, value in self.__dict__.items():
            object.__setattr__(result, key, deepcopy(value, memo))
        for cls in type(self).__mro__:
            slots = getattr(cls, "__slots__", ())
            for key in (slots,) if isinstance(slots, str) else slots:
                if key.startswith("__") and not key.endswith("__"):
                    key = "_" + cls.__name__.lstrip("_") + key
                if key not in {"__dict__", "__weakref__"} and hasattr(self, key):
                    object.__setattr__(result, key, deepcopy(getattr(self, key), memo))
        return result

    def payload(self):
        return json.loads(self.payload_json)


class ArrivalQueue:
    """Replayable data queue for one day and one transactional room candidate.

    Ties use a type-neutral stable digest. A frozen ingress boundary is still
    required in the server: this container alone does not establish human/NPC
    fairness. Work newly received at an already-consumed instant must be assigned
    its authoritative later logical arrival by that gate, never backdated here.
    """
    MAX_EVENTS = 100_000
    KINDS = frozenset({"attention", "plan_day", "submit_batch", "amend"})

    def __init__(self, seed: int, day: date):
        if type(seed) is not int or not isinstance(day, date):
            raise ValueError("invalid queue identity")
        self.seed, self.day = seed, day.isoformat()
        self.cursor = 0
        self._sealed_through = -1
        self._heap = []
        self._seen = {}
        self._last_key = None

    def __deepcopy__(self, memo):
        # The admission index maps immutable event IDs to immutable digests.
        # Copy its container directly; keep general deepcopy for extensions.
        from copy import deepcopy, _reconstruct
        if type(self) is not ArrivalQueue:
            reduced = self.__reduce_ex__(4)
            return self if isinstance(reduced, str) else _reconstruct(self, memo, *reduced)
        result = object.__new__(type(self))
        memo[id(self)] = result
        memo[id(self.__dict__)] = result.__dict__
        for key, value in self.__dict__.items():
            if (key == "_seen" and type(value) is dict and
                    all(type(k) is str and type(v) is str for k, v in value.items())):
                copied = memo.get(id(value))
                if copied is None:
                    copied = value.copy(); memo[id(value)] = copied
                result.__dict__[key] = copied
            else:
                result.__dict__[key] = deepcopy(value, memo)
        for cls in type(self).__mro__:
            slots = getattr(cls, "__slots__", ())
            for key in (slots,) if isinstance(slots, str) else slots:
                if key.startswith("__") and not key.endswith("__"):
                    key = "_" + cls.__name__.lstrip("_") + key
                if key not in {"__dict__", "__weakref__"} and hasattr(self, key):
                    object.__setattr__(result, key, deepcopy(getattr(self, key), memo))
        return result

    def push(self, at: int, event_id: str, actor_id: str, kind: str, payload=None):
        if type(at) is not int or not 0 <= at < CLOSE:
            raise ValueError("arrival outside trading hours")
        if any(not isinstance(value, str) or not 1 <= len(value) <= 256 for value in (event_id, actor_id)):
            raise ValueError("invalid event identity")
        if kind not in self.KINDS:
            raise ValueError("unknown arrival kind")
        encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False)
        if len(encoded.encode()) > 65_536:
            raise ValueError("arrival payload too large")
        signature = sha256(f"{at}:{actor_id}:{kind}:{encoded}".encode()).hexdigest()
        prior = self._seen.get(event_id)
        if prior is not None:
            if prior != signature:
                raise ValueError("arrival identity conflicts with existing payload")
            return False
        if len(self._seen) >= self.MAX_EVENTS:
            raise ValueError("arrival admission limit reached")
        tie = sha256(f"{self.seed}:{self.day}:{event_id}".encode()).hexdigest()
        if (at <= self._sealed_through or at < self.cursor or
                (self._last_key is not None and (at, tie) <= self._last_key)):
            raise ValueError("arrival cannot be backdated")
        self._seen[event_id] = signature
        heappush(self._heap, Arrival(at, tie, event_id, actor_id, kind, encoded))
        return True

    def next_time(self):
        return self._heap[0].at if self._heap else None

    def pop_due(self, target: int, before_tie: str | None = None):
        self._validate_target(target)
        self._validate_tie(before_tie)
        if (not self._heap or self._heap[0].at > target or
                (before_tie is not None and self._heap[0].at == target and
                 self._heap[0].tie >= before_tie)):
            return None
        item = heappop(self._heap)
        self.cursor, self._last_key = item.at, (item.at, item.tie)
        return item

    def seal(self, target: int, before_tie: str | None = None):
        """Publish a consumed frontier only after every ready event was handled."""
        self._validate_target(target)
        self._validate_tie(before_tie)
        if self._heap and (self._heap[0].at < target or
                (self._heap[0].at == target and
                 (before_tie is None or self._heap[0].tie < before_tie))):
            raise ValueError("ready arrivals remain unprocessed")
        if before_tie is not None:
            key = (target, before_tie)
            if self._sealed_through >= target or (self._last_key is not None and key < self._last_key):
                raise ValueError("arrival tie frontier cannot move backwards")
            self._last_key = key
            self._sealed_through = max(self._sealed_through, target - 1)
        else:
            self._sealed_through = target
        self.cursor = target

    @staticmethod
    def _validate_tie(tie):
        if tie is not None and (type(tie) is not str or len(tie) != 64 or
                                any(c not in "0123456789abcdef" for c in tie)):
            raise ValueError("invalid arrival tie frontier")

    def _validate_target(self, target):
        if type(target) is not int or not self.cursor <= target <= CLOSE:
            raise ValueError("invalid arrival frontier")

    def export(self):
        return {"policy": POLICY_VERSION, "seed": self.seed, "day": self.day,
                "cursor": self.cursor, "sealed_through": self._sealed_through,
                "last_key": self._last_key,
                "seen": dict(sorted(self._seen.items())),
                "pending": [{"at": item.at, "tie": item.tie,
                             "event_id": item.event_id, "actor_id": item.actor_id,
                             "kind": item.kind, "payload": item.payload()}
                            for item in sorted(self._heap)]}
