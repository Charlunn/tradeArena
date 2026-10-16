"""Pure projection of published pacing into server-owned admission frames."""
from hashlib import sha256
from .npc_arrivals import POINT, CLOSE


def capture_frame(room, now, reserved=None):
    """Call under the admission/publication lock, without economic work.

    The optional reservation is a frontier already selected by the single room
    executor but not yet published. Equal-time new requests follow that work;
    waiting for persistence cannot backdate them in front of it.
    """
    if not room.uses_enterprise_arrivals or not room.started or room.finished:
        phase = room.clock.phase
        if phase == "trading" and room.clock.running and room.clock._remaining(now) <= 0:
            phase = "transition"
        return (room.trading_day.isoformat(), room.current_point, 0, "", phase)
    day = room.trading_day.isoformat()
    point = room.current_point
    if room.clock.phase != "trading" or not 40 <= point < 60:
        return (day, point, CLOSE, "f" * 64, room.clock.phase)
    base = (point - 40) * POINT
    target = max(base, room.npc_arrival_cursor)
    clock = room.clock
    if clock.running:
        remaining = clock._remaining(now)
        elapsed = max(0., min(1., 1. - remaining / clock.step_seconds))
        target = max(target, base + int(elapsed * POINT))
    # Human requests sharing a simulated microsecond use server receipt order.
    # Their position relative to NPC ties varies deterministically by instant.
    tie = sha256(f"{room.seed}:{day}:human-slot:{target}".encode()).hexdigest()
    queue = room.npc_arrival_queue
    if queue._sealed_through >= target:
        tie = "f" * 64
    elif queue._last_key is not None and queue._last_key[0] == target:
        tie = max(tie, queue._last_key[1])
    if reserved and reserved[0] == day and reserved[1] == target:
        tie = max(tie, reserved[2] or "f" * 64)
    return (day, point, target, tie, clock.phase)


def is_due(clock, now):
    """Read only: never consume a deadline before the admission gate allows it."""
    return (clock.running and clock.phase in {"preparation", "trading", "delivery"} and
            clock._remaining(now) <= 0)
