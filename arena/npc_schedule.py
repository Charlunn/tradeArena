"""Participant-local attention and bounded declaration plans.

The distribution is an explicit synthetic training assumption. It is not an
empirical claim about Qinghai. Shared policy code holds no shared actor memory.
"""
from dataclasses import asdict, dataclass, field
from datetime import date
from hashlib import sha256
import json
from random import Random


@dataclass(frozen=True)
class EnterpriseProfile:
    attention: str
    risk_aversion: float
    reserve_actions: int
    interval_points: int
    phase: int


def profile_for(seed: int, actor_id: str, kind: str) -> EnterpriseProfile:
    rng = Random(int.from_bytes(sha256(f"{seed}:{actor_id}:enterprise-v1".encode()).digest()[:8], "big"))
    sample = rng.random()
    active_share = .25 if kind in {"retailer", "retail"} else .08
    attention = "active" if sample < active_share else "periodic" if sample < .40 else "opening"
    return EnterpriseProfile(attention, rng.uniform(.05, .95), rng.randint(8, 24),
                             4 if attention == "active" else 10, rng.randrange(4))


def policy_identity(room, actor_id):
    """One firm preference identity; settlement and execution remain per unit.

    The immutable ownership registry does not grant access to unrelated actors.
    Cache only identity strings on this room, never private decision observations.
    """
    portfolios = getattr(room, "generation_portfolios", {})
    if not hasattr(room, "_npc_company_ids"):
        room._npc_company_ids = {
            unit: company.id for company in portfolios.values()
            for unit in company.unit_ids}
    return room._npc_company_ids.get(actor_id, actor_id)


def profile_for_room(room, actor_id):
    return profile_for(room.seed, policy_identity(room, actor_id),
                       room.participants[actor_id].kind)


@dataclass
class EnterpriseState:
    actor_id: str
    trading_day: str | None = None
    last_point: int | None = None
    status: str = "waiting_open"
    attempted_maturities: set[str] = field(default_factory=set)
    accepted_intents: dict[str, tuple[int, ...]] = field(default_factory=dict)
    revisions: dict[str, int] = field(default_factory=dict)
    production_assessments: dict[str, dict] = field(default_factory=dict)

    def attend(self, profile: EnterpriseProfile, day: date, point: int) -> bool:
        if not 40 <= point < 60:
            return False
        if self.trading_day != day.isoformat():
            self.trading_day = day.isoformat()
            self.last_point = None
            self.attempted_maturities.clear()
            self.accepted_intents.clear()
            self.revisions.clear()
            self.status = "planning"
        if self.last_point == point:
            return False
        if self.last_point is None:
            self.last_point = point
            return True
        if profile.attention == "opening":
            return False
        if (point - 40 - profile.phase) % profile.interval_points:
            return False
        self.last_point = point
        return True

    def select_maturities(self, eligible_days, actions_remaining: int,
                          reserve_actions: int) -> tuple[date, ...]:
        """One initial declaration opportunity per date, reserving amendments.

        A no-order assessment does not consume actual quota. Previously assessed
        dates require an explicit revised-plan path, not blind repeated splitting.
        """
        if type(actions_remaining) is not int or actions_remaining < 0:
            raise ValueError("invalid action budget")
        if type(reserve_actions) is not int or reserve_actions < 0:
            raise ValueError("invalid action reserve")
        # Assessment is free. The adapter limits successful declarations, so an
        # unattractive near date cannot hide an attractive later date at low quota.
        if not actions_remaining:
            return ()
        return tuple(day for day in sorted(set(eligible_days))
                     if day.isoformat() not in self.attempted_maturities)

    def intent_id(self, day: date, orders: list[dict]) -> str:
        payload = {"actor": self.actor_id, "trading_day": self.trading_day,
                   "delivery_day": day.isoformat(), "orders": orders}
        return sha256(json.dumps(payload, sort_keys=True, allow_nan=False,
                                 separators=(",", ":")).encode()).hexdigest()

    def accept(self, intent_id: str, order_ids) -> None:
        receipt = tuple(order_ids)
        if intent_id in self.accepted_intents and self.accepted_intents[intent_id] != receipt:
            raise ValueError("intent receipt conflict")
        self.accepted_intents[intent_id] = receipt
        self.status = "working_orders"

    def export(self) -> dict:
        data = asdict(self)
        data["attempted_maturities"] = sorted(self.attempted_maturities)
        data["accepted_intents"] = {key: list(value) for key, value in self.accepted_intents.items()}
        return data
