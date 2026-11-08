"""Bounded clock attendance for the unchanged baseline economic policy.

Each actor retains three logical rounds and the original eight hourly
observations per round. Only the attendance point changes. The schedule is
derived from frozen room inputs, so tick/advance command replay reconstructs
it without a mutable queue or additional journal commands.
"""

from datetime import date
from hashlib import sha256


PROTOCOL = "staggered-baseline-v1"
WINDOWS = ((41, 46), (47, 53), (54, 59))


def attention_point(seed: int, trading_day: date, actor_id: str, logical_round: int) -> int:
    """One stable SHA-derived point in this actor's logical-round window."""
    if type(logical_round) is not int or not 1 <= logical_round <= len(WINDOWS):
        raise ValueError("baseline attention round must be 1 through 3")
    first, last = WINDOWS[logical_round-1]
    identity = f"{PROTOCOL}:{seed}:{trading_day.isoformat()}:{actor_id}:{logical_round}"
    value = int.from_bytes(sha256(identity.encode("utf-8")).digest()[:8], "big")
    return first + value % (last-first+1)


def round_at_point(point: int) -> int | None:
    """No attendance at the opening barrier, preparation, or after cutoff."""
    for logical_round, (first, last) in enumerate(WINDOWS, 1):
        if first <= point <= last:
            return logical_round
    return None
