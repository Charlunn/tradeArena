"""Actor-scoped durable receipts for synthetic trading requests.

A request ID is an idempotency key, not a credential. Authentication precedes
lookup. Receipts live in the same private candidate and command archive as the
mutation, so failed persistence cannot publish a charge without its receipt.
"""
from copy import deepcopy
from datetime import date
from hashlib import sha256
import json
import re

ACTIONS = frozenset({"orders", "orders-batch", "cancel", "cancel-period"})
MAX_RECEIPTS = 200_000
_ID = re.compile(r"[A-Za-z0-9_-]{16,128}\Z")
_TRANSPORT = frozenset({"request_id", "observation_version", "revision", "expected_cursor",
                        "response_view", "token", "invite_code"})


def identity(route, action, body):
    key = body.get("request_id")
    if action not in ACTIONS or key is None:
        return None
    if not isinstance(key, str) or not _ID.fullmatch(key):
        raise ValueError("request_id must be 16–128 ASCII letters, digits, hyphens or underscores")
    if route not in {"arena", "world"}:
        raise ValueError("invalid request route")
    encoded = json.dumps({"route": route, "action": action,
        "body": {k: v for k, v in body.items() if k not in _TRANSPORT}},
        ensure_ascii=True, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return key, sha256(encoded.encode()).hexdigest()


def status(room, actor, key):
    if not isinstance(key, str) or not _ID.fullmatch(key):
        raise ValueError("invalid request_id")
    prior = room.request_receipts.get((actor, key))
    return deepcopy(prior["receipt"]) if prior is not None else None


def lookup(room, actor, identity):
    if identity is None:
        return None
    key, digest = identity
    prior = room.request_receipts.get((actor, key))
    if prior is not None:
        if prior["digest"] != digest:
            raise ValueError("request_id was already used with a different trading intent")
        return deepcopy(prior["receipt"])
    if len(room.request_receipts) >= MAX_RECEIPTS:
        raise ValueError("room receipt capacity reached; no new trading request accepted")
    return None


def record(room, actor, identity, action, event_start, arrival=None):
    if identity is None:
        return None
    key, digest = identity
    if lookup(room, actor, identity) is not None:
        raise ValueError("request receipt must be checked before executing an intent")
    events = room.market.events[event_start:]
    receipt = {"request_id": key, "action": action, "accepted": True,
        "order_ids": [event["order_id"] for event in events
                      if event.get("type") in {"submit", "cancel"} and event.get("agent_id") == actor],
        "actions_used": room.market.actions_used(actor),
        "market_event_index_after": len(room.market.events),
        "trading_day": room.trading_day.isoformat(), "point": room.current_point,
        "arrival": deepcopy(arrival)}
    restore(room, {"type": "request_receipt", "actor": actor, "request_id": key,
                   "digest": digest, "receipt": receipt})
    return receipt


def restore(room, command, *, historical=False):
    """Replay data only; validate the receipt against preceding economic events."""
    if set(command) != {"type", "actor", "request_id", "digest", "receipt"}:
        raise ValueError("invalid request receipt command")
    actor, key, digest, receipt = (command[k] for k in ("actor", "request_id", "digest", "receipt"))
    if (actor not in room.seats or not room.seats[actor].is_human or
            not isinstance(key, str) or not _ID.fullmatch(key) or
            not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest)):
        raise ValueError("invalid request receipt identity")
    if (not isinstance(receipt, dict) or set(receipt) != {"request_id", "action", "accepted",
            "order_ids", "actions_used", "market_event_index_after", "trading_day", "point", "arrival"} or
            receipt["request_id"] != key or receipt["action"] not in ACTIONS or receipt["accepted"] is not True or
            type(receipt["market_event_index_after"]) is not int or
            not 0 <= receipt["market_event_index_after"] <= len(room.market.events) or
            type(receipt["actions_used"]) is not int or not 0 <= receipt["actions_used"] <= room.rules.max_monthly_actions or
            type(receipt["point"]) is not int or not 40 <= receipt["point"] < 60 or
            not room.start_day <= date.fromisoformat(receipt["trading_day"]) <= room.training_end_day):
        raise ValueError("receipt differs from committed economic boundary")
    if not historical and (receipt["market_event_index_after"] != len(room.market.events) or
            receipt["actions_used"] != room.market.actions_used(actor) or
            receipt["trading_day"] != room.trading_day.isoformat() or receipt["point"] != room.current_point):
        raise ValueError("receipt differs from current economic boundary")
    if (type(receipt["order_ids"]) is not list or len(receipt["order_ids"]) > 10000 or
            any(type(i) is not int or i not in room.market.orders or room.market.orders[i].agent_id != actor
                for i in receipt["order_ids"])):
        raise ValueError("receipt references invalid or foreign orders")
    if lookup(room, actor, (key, digest)) is not None:
        raise ValueError("duplicate request receipt command")
    room.request_receipts[(actor, key)] = {"digest": digest, "receipt": deepcopy(receipt)}
    if not historical:
        room.commands.append(deepcopy(command))
