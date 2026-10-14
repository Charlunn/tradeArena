"""Optional, service-local data cache for completed rooms, never an import API.

The command archive remains authoritative. This cache is bound to its exact
bytes and engine version. It contains only bounded JSON records, no pickle,
module names, executable callbacks, or generic object construction. A corrupt
or absent cache must fall back to command replay. Hashes detect mismatch and
corruption, not malicious state rewriting by someone who can edit the cache.
Authorization always comes from the original archive, never cached seat fields.
"""
from collections import Counter
from copy import copy, deepcopy
from dataclasses import asdict, replace
from datetime import date
from hashlib import sha256
import gzip
import base64
import json
from math import isfinite
import os
import zlib
from pathlib import Path
from threading import Lock, Thread
from uuid import uuid4

from .compact_records import (CompactSequence, PackedValue, RecordRange, immutable_record,
                              physical_summary, settlement_input)
from .contract_book import SyntheticContractBook
from .core import Market
from .engine_version import ENGINE_FINGERPRINT
from .npc_schedule import EnterpriseState
from .production import Curtailment
from .settlement import SettlementResult

SCHEMA = 1
MAX_LINE = 64 * 1024 * 1024
MAX_EXPANDED = 16 * 1024**3
ROOM_FIELDS = ("current_point", "started", "finished", "last_ai_point", "ai_rounds_today",
               "ai_ordered", "generation_plans", "finalized_months", "npc_arrival_cursor")
PHYSICAL_FIELDS = ("step", "cloud", "wind_factor", "generator_state", "production_state",
                   "batteries", "battery_plans", "_daily_tasks", "events")
_CACHE_SLOT = Lock()
_CACHE_WORKER = None


def schedule_finished(room, archive_path, *, committed_digest):
    """Build at most one optional cache in the background, without a long lock.

    Called at the existing committed save boundary, after immutable historical
    packing. Copy small mutable metadata and container indexes; immutable
    historical records remain shared. The request must not wait for encoding a
    month of bills. Busy/failed cache production simply preserves replay.
    """
    global _CACHE_WORKER
    path = Path(archive_path)
    if not room.finished or cache_path(path.parent, path.stem, committed_digest).exists():
        return False
    if not _CACHE_SLOT.acquire(blocking=False):
        return False
    try:
        frozen = copy(room)
        for key in (*ROOM_FIELDS, "public_spot", "seats", "production", "interval_ledger",
                    "monthly_adjustment_ledger", "settlements", "settlement_adjustments"):
            setattr(frozen, key, deepcopy(getattr(room, key)))
        frozen.npc_states = deepcopy(getattr(room, "npc_states", {}))
        frozen._final_settlements = dict(room._final_settlements)
        frozen._contract_book = deepcopy(room.contract_book)
        frozen.market = copy(room.market)
        # Market events are append-only dictionaries. Detach the outer index;
        # no future room action can mutate an already-recorded event.
        frozen.market.events = list(room.market.events)
        frozen.physical = copy(room.physical)
        for key in PHYSICAL_FIELDS:
            setattr(frozen.physical, key, deepcopy(getattr(room.physical, key)))
        frozen.physical.rows = deepcopy(room.physical.rows)
        def work():
            try:
                write_finished(frozen, path, committed_digest=committed_digest)
            except Exception as error:
                print(f"Finished room cache deferred: {type(error).__name__}; command archive retained.", flush=True)
            finally:
                _CACHE_SLOT.release()
        worker = Thread(target=work, name="finished-room-cache", daemon=True)
        _CACHE_WORKER = worker
        worker.start()
        return True
    except Exception:
        _CACHE_SLOT.release()
        raise


def encode(value, depth=0):
    if depth > 40:
        raise ValueError("checkpoint nesting too deep")
    if type(value) in (str, int, bool, type(None)):
        return value
    if type(value) is float:
        if not isfinite(value):
            raise ValueError("non-finite checkpoint number")
        return value
    if type(value) is date:
        return {"date": value.isoformat()}
    if isinstance(value, dict):
        return {"map": [[encode(k, depth+1), encode(v, depth+1)] for k, v in value.items()]}
    if isinstance(value, tuple):
        return {"tuple": [encode(v, depth+1) for v in value]}
    if isinstance(value, set):
        return {"set": [encode(v, depth+1) for v in value]}
    if isinstance(value, list):
        return [encode(v, depth+1) for v in value]
    raise ValueError("unsupported checkpoint data type")


def decode(value, depth=0):
    if depth > 40:
        raise ValueError("checkpoint nesting too deep")
    if type(value) in (str, int, bool, type(None)):
        return value
    if type(value) is float and isfinite(value):
        return value
    if isinstance(value, list):
        return [decode(v, depth+1) for v in value]
    if not isinstance(value, dict) or len(value) != 1:
        raise ValueError("invalid checkpoint data")
    tag, data = next(iter(value.items()))
    if tag == "date" and isinstance(data, str):
        return date.fromisoformat(data)
    if tag in {"tuple", "set", "map"} and isinstance(data, list):
        if tag == "map":
            result = {}
            for pair in data:
                if not isinstance(pair, list) or len(pair) != 2:
                    raise ValueError("invalid checkpoint mapping")
                key, item = decode(pair[0], depth+1), decode(pair[1], depth+1)
                if key in result:
                    raise ValueError("duplicate checkpoint mapping key")
                result[key] = item
            return result
        values = [decode(v, depth+1) for v in data]
        return tuple(values) if tag == "tuple" else set(values)
    raise ValueError("unknown checkpoint data tag")


def archive_digest(path):
    digest = sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1024*1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _compressed(data):
    return zlib.compress(json.dumps(encode(data), ensure_ascii=False, allow_nan=False,
                                   separators=(",", ":")).encode("utf-8"), level=1)


def _expanded(blob):
    decoder = zlib.decompressobj()
    value = decoder.decompress(blob, MAX_LINE+1)
    if len(value) > MAX_LINE or decoder.unconsumed_tail or not decoder.eof or decoder.unused_data:
        raise ValueError("invalid or oversized packed checkpoint JSON")
    return decode(json.loads(value))


class JsonCheckpointRecord(PackedValue):
    """Immutable lazy history holding compressed JSON, never external pickle.

    Reading a completed room need not expand and repack every historical point.
    Only a requested record is decoded, with a hard expansion bound. Type is a
    fixed discriminator, not a Python class/module supplied by the file.
    """
    __slots__ = ("_kind",)

    def __init__(self, value):
        self._kind = "bill" if isinstance(value, SettlementResult) else "physical"
        data = asdict(value) if self._kind == "bill" else value
        self._bytes = _compressed(data)
        self._summary = (immutable_record(replace(value, point_rows=())) if self._kind == "bill"
                         else immutable_record(physical_summary(value)))
        self._input_bytes = None if self._kind == "bill" else _compressed(settlement_input(value))

    def unpack(self):
        data = _expanded(self._bytes)
        return immutable_record(SettlementResult(**data) if self._kind == "bill" else data)

    def unpack_input(self):
        if self._input_bytes is None:
            raise ValueError("bill is not a physical input record")
        return immutable_record(_expanded(self._input_bytes))

    def wire(self):
        return {"kind": self._kind, "body": base64.b64encode(self._bytes).decode("ascii"),
                "input": None if self._input_bytes is None else base64.b64encode(self._input_bytes).decode("ascii"),
                "summary": asdict(self._summary) if self._kind == "bill" else self._summary}

    @classmethod
    def from_wire(cls, data, expected_kind):
        if (not isinstance(data, dict) or set(data) != {"kind", "body", "input", "summary"} or
                data["kind"] != expected_kind or expected_kind not in {"bill", "physical"}):
            raise ValueError("invalid packed checkpoint record")
        item = cls.__new__(cls)
        item._kind = expected_kind
        item._bytes = base64.b64decode(data["body"], validate=True)
        if not item._bytes or len(item._bytes) > MAX_LINE:
            raise ValueError("invalid packed checkpoint length")
        item._input_bytes = None if data["input"] is None else base64.b64decode(data["input"], validate=True)
        if expected_kind == "physical" and (not item._input_bytes or len(item._input_bytes) > MAX_LINE):
            raise ValueError("missing packed physical input")
        if expected_kind == "bill" and item._input_bytes is not None:
            raise ValueError("unexpected packed bill input")
        item._summary = immutable_record(SettlementResult(**data["summary"]) if expected_kind == "bill" else data["summary"])
        if expected_kind == "bill" and (item._summary.point_rows or
                not isinstance(item._summary.delivery_day, date) or not isinstance(item._summary.agent_id, str)):
            raise ValueError("invalid checkpoint bill summary")
        return item


def cache_path(directory, room_id, digest):
    return Path(directory) / ".finished-cache" / f"{room_id}-{digest}.jsonl.gz"


def _records(room, digest):
    yield "header", {"schema": SCHEMA, "engine": ENGINE_FINGERPRINT,
                     "archive_sha256": digest, "cursor": room.clock_cursor()}
    yield "room", {key: getattr(room, key) for key in ROOM_FIELDS}
    yield "physical", {key: getattr(room.physical, key) for key in PHYSICAL_FIELDS}
    yield "spot", room.public_spot
    for actor, seat in room.seats.items():
        yield "seat", [actor, seat.human_name, seat.telemetry_mode]
    for actor, model in room.production.items():
        yield "production", [actor, model.plans, model.recovery_targets,
                             [asdict(event) for event in model.curtailments], model.telemetry_mode]
    for actor, state in getattr(room, "npc_states", {}).items():
        yield "npc", [actor, state.export()]
    yield "opening_metadata", room.contract_book.checkpoint_metadata()
    for record in room.contract_book.records:
        yield "opening_record", record
    for event in room.market.events:
        yield "market_event", event
    # Expand and release only one historical record at a time. Existing packed
    # pickle bytes never cross this data boundary.
    for row in room.physical.rows:
        yield "physical_row", JsonCheckpointRecord(row).wire()
    for row in room.interval_ledger:
        yield "interval", row
    for row in room.monthly_adjustment_ledger:
        yield "monthly", row
    for actor, bills in room.settlements.items():
        for bill in bills:
            yield "settlement", [actor, JsonCheckpointRecord(bill).wire()]
    for actor, rows in room.settlement_adjustments.items():
        for row in rows:
            yield "adjustment", [actor, row]
    for (actor, day), (cutoff, packed) in room._final_settlements.items():
        yield "final_bill", [actor, day, cutoff, JsonCheckpointRecord(packed.unpack()).wire()]


def write_finished(room, archive_path, *, committed_digest=None):
    """Called only after the original archive committed; failures are optional."""
    if not room.finished:
        return False
    archive_path = Path(archive_path)
    digest = committed_digest or archive_digest(archive_path)
    target = cache_path(archive_path.parent, archive_path.stem, digest)
    if target.exists():
        return False
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(target.name + "." + uuid4().hex + ".tmp")
    counts, total, content_hash = Counter(), 0, sha256()
    # No promise of power-loss durability beyond the existing archive contract;
    # fsync the completed file before its atomic local rename.
    with temporary.open("wb") as raw:
        with gzip.GzipFile(fileobj=raw, mode="wb", compresslevel=1, mtime=0) as stream:
            for kind, data in _records(room, digest):
                line = (json.dumps([kind, encode(data)], ensure_ascii=False,
                                   allow_nan=False, separators=(",", ":"))+"\n").encode("utf-8")
                total += len(line)
                if len(line) > MAX_LINE or total > MAX_EXPANDED:
                    raise ValueError("finished checkpoint exceeds resource bound")
                counts[kind] += 1
                content_hash.update(line)
                stream.write(line)
            stream.write((json.dumps(["footer", {"counts": dict(counts),
                "content_sha256": content_hash.hexdigest()}], separators=(",", ":"))+"\n").encode())
        raw.flush()
        os.fsync(raw.fileno())
    temporary.replace(target)
    return True


def read_finished(room, archive_path, payload, *, payload_digest=None):
    """Fill a fresh constructor-created room; never publish partial results.

    Caller must discard this candidate on any error and use a fresh replay.
    Only completed rooms are eligible; this does not resume a running match.
    """
    archive_path = Path(archive_path)
    digest = payload_digest or archive_digest(archive_path)
    source = cache_path(archive_path.parent, archive_path.stem, digest)
    counts, content_hash, total = Counter(), sha256(), 0
    opening_records, market_events = [], []
    metadata, cursor, saw_footer = None, None, False
    seen_seats, seen_production, seen_npc = set(), set(), set()
    room.npc_states = {}
    # Access grants are reconstructed only from authoritative join commands.
    # A rewritten derived cache cannot grant a token or claim another seat.
    for command in payload["commands"]:
        if command["type"] == "join":
            room.assign_seat(command["seat_id"], command["name"],
                             command["token_digest"], command["telemetry_mode"])
    with gzip.open(source, "rb") as stream:
        while True:
            line = stream.readline(MAX_LINE+1)
            if not line:
                break
            total += len(line)
            if len(line) > MAX_LINE or total > MAX_EXPANDED:
                raise ValueError("finished checkpoint exceeds resource bound")
            item = json.loads(line)
            if not isinstance(item, list) or len(item) != 2 or not isinstance(item[0], str):
                raise ValueError("invalid finished checkpoint record")
            kind = item[0]
            if kind == "footer":
                if item[1] != {"counts": dict(counts), "content_sha256": content_hash.hexdigest()}:
                    raise ValueError("finished checkpoint checksum mismatch")
                saw_footer = True
                if stream.read(1):
                    raise ValueError("data after checkpoint footer")
                break
            content_hash.update(line)
            counts[kind] += 1
            data = decode(item[1])
            if kind == "header":
                if (total != len(line) or data.get("schema") != SCHEMA or
                        data.get("engine") != ENGINE_FINGERPRINT or data.get("archive_sha256") != digest):
                    raise ValueError("finished checkpoint identity mismatch")
                cursor = data["cursor"]
                if cursor != payload.get("clock_cursor") or cursor.get("finished") is not True:
                    raise ValueError("checkpoint is not the archived finished cursor")
            elif cursor is None:
                raise ValueError("missing finished checkpoint header")
            elif kind == "room":
                if set(data) != set(ROOM_FIELDS) or data["finished"] is not True:
                    raise ValueError("invalid finished room state")
                for key in ROOM_FIELDS:
                    setattr(room, key, data[key])
            elif kind == "physical":
                if set(data) != set(PHYSICAL_FIELDS):
                    raise ValueError("invalid physical checkpoint fields")
                for key in PHYSICAL_FIELDS:
                    setattr(room.physical, key, data[key])
            elif kind == "spot":
                room.public_spot = data
            elif kind == "seat":
                actor, name, telemetry = data
                if actor not in room.seats or actor in seen_seats or telemetry not in {"iot", "delayed"}:
                    raise ValueError("invalid checkpoint seat")
                seen_seats.add(actor)
                if (room.seats[actor].human_name != name or room.seats[actor].telemetry_mode != telemetry):
                    raise ValueError("cached seat differs from authoritative assignment")
            elif kind == "production":
                actor, plans, targets, curtailments, telemetry = data
                if actor not in room.production or actor in seen_production or telemetry not in {"iot", "delayed"}:
                    raise ValueError("invalid checkpoint production")
                seen_production.add(actor)
                model = room.production[actor]
                if model.telemetry_mode != telemetry:
                    raise ValueError("cached production telemetry differs from assignment")
                model.plans, model.recovery_targets = plans, targets
                model.curtailments = [Curtailment(**row) for row in curtailments]
            elif kind == "npc":
                actor, state = data
                if actor not in room.participants or actor in seen_npc or state["actor_id"] != actor:
                    raise ValueError("invalid checkpoint NPC")
                seen_npc.add(actor)
                state["attempted_maturities"] = set(state["attempted_maturities"])
                state["accepted_intents"] = {key: tuple(value) for key, value in state["accepted_intents"].items()}
                room.npc_states[actor] = EnterpriseState(**state)
            elif kind == "opening_metadata":
                metadata = data
            elif kind == "opening_record":
                opening_records.append(data)
            elif kind == "market_event":
                market_events.append(data)
            elif kind == "physical_row":
                packed = JsonCheckpointRecord.from_wire(data, "physical")
                data = packed._summary
                expected_step = len(room.physical.rows)
                expected_day = date.fromordinal(room.start_day.toordinal() + expected_step // 96).isoformat()
                if (data["step"] != expected_step or data["point"] != expected_step % 96 or
                        data["day"] != expected_day):
                    raise ValueError("nonsequential checkpoint physical row")
                room.physical.rows.append(packed)
                day = data["day"]
                if day not in room.physical._day_rows:
                    if data["point"] != 0:
                        raise ValueError("incomplete checkpoint physical day")
                    room.physical._day_rows[day] = RecordRange(room.physical.rows, data["step"], data["step"])
                view = room.physical._day_rows[day]
                if data["point"] != len(view):
                    raise ValueError("nonsequential checkpoint physical point")
                view.stop += 1
            elif kind in {"interval", "monthly"}:
                target = room.interval_ledger if kind == "interval" else room.monthly_adjustment_ledger
                target.append(immutable_record(data))
            elif kind in {"settlement", "adjustment", "final_bill"}:
                actor = data[0]
                if actor not in room.settlements:
                    raise ValueError("unknown checkpoint settlement actor")
                if kind == "settlement":
                    packed = JsonCheckpointRecord.from_wire(data[1], "bill")
                    bill = packed._summary
                    if bill.agent_id != actor:
                        raise ValueError("checkpoint bill actor mismatch")
                    room.settlements[actor].append(packed)
                elif kind == "adjustment":
                    room.settlement_adjustments.setdefault(actor, CompactSequence()).append_packed(data[1])
                else:
                    _, day, cutoff, fields = data
                    packed = JsonCheckpointRecord.from_wire(fields, "bill")
                    bill = packed._summary
                    if bill.agent_id != actor or bill.delivery_day != day or (actor, day) in room._final_settlements:
                        raise ValueError("checkpoint final bill mismatch")
                    room._final_settlements[(actor, day)] = (cutoff, packed)
            else:
                raise ValueError("unknown finished checkpoint record")
    if not saw_footer or any(counts[key] != 1 for key in ("header", "room", "physical", "spot", "opening_metadata")):
        raise ValueError("incomplete finished checkpoint")
    if seen_seats != set(room.seats) or seen_production != set(room.production):
        raise ValueError("incomplete checkpoint population")
    room._contract_book = SyntheticContractBook.from_opening_records(room.roster, metadata, opening_records)
    room.market = Market.replay(room.rules, room.start_day, market_events)
    if (room.clock_cursor() != cursor or room.physical.step != len(room.physical.rows) or
            room.trading_day != room.training_end_day or
            room.physical.step != ((room.training_end_day-room.start_day).days+1)*96 or
            len(room.interval_ledger) != room.physical.step or any(len(day) != 96 for day in room.physical._day_rows.values())):
        raise ValueError("checkpoint economic cursor mismatch")
    dates = [date.fromisoformat(day) for day in room.physical._day_rows]
    for actor, bills in room.settlements.items():
        expected_dates = [] if room.participants[actor].kind == "retail_customer" else dates
        if [bill.delivery_day for bill in bills.iter_summaries()] != expected_dates:
            raise ValueError("checkpoint daily bills missing or duplicated")
        for day in expected_dates:
            if day.strftime("%Y-%m") in room.finalized_months and (actor, day) not in room._final_settlements:
                raise ValueError("checkpoint finalized bill missing")
    for (actor, day), (cutoff, _) in room._final_settlements.items():
        if cutoff != room.finalized_months.get(day.strftime("%Y-%m"), {}).get("as_of_trade_count"):
            raise ValueError("checkpoint final bill cutoff mismatch")
    # Successful request IDs come only from the authoritative command journal.
    # Optional cache bytes cannot manufacture a successful human receipt.
    from .request_receipts import restore as restore_receipt
    room.request_receipts = {}
    for command in payload["commands"]:
        if command["type"] == "request_receipt":
            restore_receipt(room, command, historical=True)
    room.commands = payload["commands"]
    room.day_ahead_results = payload.get("day_ahead_results", {})
    # Every appended historical record is already immutable and locally packed.
    room._export_record_counts = {"physical": len(room.physical.rows), "interval": len(room.interval_ledger),
                                  "monthly": len(room.monthly_adjustment_ledger)}
    room._export_record_counts.update({"settlements:"+actor: len(rows) for actor, rows in room.settlements.items()})
    room._export_record_counts.update({"adjustments:"+actor: len(rows) for actor, rows in room.settlement_adjustments.items()})
    return room
