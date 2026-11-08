"""Local web server for Elec Trade Arena. No third-party dependencies."""

import argparse
from copy import deepcopy
from contextvars import ContextVar
from dataclasses import asdict, dataclass, replace
from datetime import date, timedelta
from hashlib import sha256
from hmac import compare_digest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import sys
from math import fsum, isfinite
from pathlib import Path
from secrets import token_hex, token_urlsafe
from threading import Event, RLock, Thread
from queue import Full, Queue
from tempfile import TemporaryFile
from time import monotonic
from types import SimpleNamespace
from urllib.parse import parse_qs, urlparse
from uuid import uuid4
from zipfile import ZipFile, ZIP_DEFLATED

from .config import MarketRules, load_rules_for_date
from .data_center_cooling import public_options as cooling_public_options
from .decision_data import (DecisionStore, DecisionEvidenceConflict, SCHEMA_VERSION as DECISION_SCHEMA_VERSION,
                            TAXONOMY_VERSION, utc_now)
from .engine_version import ENGINE_VERSION, ENGINE_FINGERPRINT, require_compatible
from .core import MarketError
from .game import BOTS, GameSession
from .management import Management
from .state_lock import StateDirectoryLock
from .monthly import simulate_month
from .production import profiles
from .room import TrainingRoom, token_hash
from .training_clock import TrainingClock
from .arrival_ingress import IngressGate, AdmissionExpired
from .arrival_runtime import capture_frame, is_due
from .npc_arrivals import POINT, CLOSE
from .live_events import LiveEvents
from . import request_receipts
from .spot_rules import load_spot_rules_for_date
from .subject_selection import describe as describe_subject, allocate as allocate_subject, catalog as subject_catalog
from .roster import roster_snapshot
from .presets import month_preset, monthly_presets, scenario_controls as preset_controls


ROOT = Path(__file__).resolve().parent.parent


class ArenaHTTPServer(ThreadingHTTPServer):
    # Browser pages load assets/snapshots while existing clients keep live
    # streams open. The Python 3.13 default backlog of five is too small for a
    # short classroom connection burst while the accept loop is descheduled.
    # This only buffers connections; authorization and economic locks stay in
    # ArenaHandler and no additional interface or port is exposed.
    request_queue_size = 64


STATIC = ROOT / "static"
DATA = ROOT / "data" / "matches"
MATCHES: dict[str, GameSession] = {}
ROOM_DATA = ROOT / "data" / "rooms"
ROOMS: dict[str, TrainingRoom] = {}
ROOM_LOCK = RLock()
LIVE_EVENTS = LiveEvents()
ARRIVAL_GATE = IngressGate()
ARRIVAL_REQUEST = ContextVar("arrival_request", default=None)
ARRIVAL_RESERVED = {}
MANAGEMENT_LOCK = RLock()
RESTORE_LOCK = RLock()
RESTORE_QUEUE = Queue(maxsize=32)
RESTORE_THREAD: Thread | None = None
CLOCK_STOP = Event()
CLOCK_THREAD: Thread | None = None
RESTORATIONS: dict[tuple[str, str], dict] = {}
MANAGEMENT = Management(ROOT / "data" / "management.json")


class RoomRestoring(Exception):
    def __init__(self, status: dict):
        self.status = status


class RoomRestoreFailed(Exception):
    pass


class RoomRestoreBusy(Exception):
    pass


class RoomCommitError(OSError):
    """Economic candidate was not published because its durable save failed."""


def request_room_restore(room_id: str) -> dict:
    """Publish only a fully replayed room; requests never wait on replay."""
    directory, management, rooms = ROOM_DATA, MANAGEMENT, ROOMS
    key = (str(directory.resolve()), room_id)
    def status_view(entry):
        return {**entry["status"], "elapsed_seconds": round(max(0., monotonic() - entry["started_at"]), 1)}
    with RESTORE_LOCK:
        prior = RESTORATIONS.get(key)
        if prior and prior["rooms"] is rooms and prior["status"]["stage"] != "ready":
            if prior["status"]["stage"] == "failed":
                raise RoomRestoreFailed()
            return status_view(prior)
        entry = {"rooms": rooms, "started_at": monotonic(), "status": {"room_id": room_id, "stage": "queued",
                 "commands_completed": 0, "commands_total": None}}
        RESTORATIONS[key] = entry

    def progress(completed, total):
        with RESTORE_LOCK:
            entry["status"].update(stage="replaying", commands_completed=completed,
                                   commands_total=total)

    def restore():
        try:
            with RESTORE_LOCK:
                entry["status"]["stage"] = "preparing"
            room = load_room(room_id, directory=directory, management=management,
                             progress=progress)
            with ROOM_LOCK, RESTORE_LOCK:
                rooms[room_id] = room
                entry["status"]["stage"] = "ready"
                if RESTORATIONS.get(key) is entry:
                    del RESTORATIONS[key]
        except Exception as error:
            with RESTORE_LOCK:
                entry["status"]["stage"] = "failed"
            # Keep diagnostics on the server; do not expose file paths or tokens.
            print(f"Room restore failed ({room_id}): {type(error).__name__}", flush=True)

    global RESTORE_THREAD
    with RESTORE_LOCK:
        try:
            RESTORE_QUEUE.put_nowait(restore)
        except Full:
            if RESTORATIONS.get(key) is entry:
                del RESTORATIONS[key]
            raise RoomRestoreBusy()
        if RESTORE_THREAD is None:
            def worker():
                while True:
                    operation = RESTORE_QUEUE.get()
                    try:
                        operation()
                    finally:
                        RESTORE_QUEUE.task_done()
            RESTORE_THREAD = Thread(target=worker, daemon=True, name="room-restore")
            RESTORE_THREAD.start()
    with RESTORE_LOCK:
        return status_view(entry)


def strict_int(value: object) -> int:
    if type(value) is not int:
        raise ValueError("expected an integer")
    return value


def strict_number(value: object) -> float:
    if type(value) not in (int, float) or not isfinite(value):
        raise ValueError("expected a finite number")
    return float(value)


def validate_json_numbers(value: object) -> None:
    if isinstance(value, float) and not isfinite(value):
        raise ValueError("non-finite JSON number")
    if isinstance(value, dict):
        for item in value.values():
            validate_json_numbers(item)
    elif isinstance(value, list):
        for item in value:
            validate_json_numbers(item)


def decision_store() -> DecisionStore:
    return DecisionStore(ROOM_DATA / "decisions.sqlite3")


from .compact_records import (CompactSequence, ImmutableDict as _ImmutableDict,
    ImmutableList as _ImmutableList, ImmutableTuple as _ImmutableTuple,
    immutable_record as _immutable_record, plain_records)


def _prepare_export_records(room):
    """Enforce the existing append-only ledger contract at the save boundary.

    Physics writes reference metadata before PhysicalWorld.commit; commit only
    appends rows. _commit_interval appends ledger rows, _settle appends frozen
    SettlementResult, and _finalize_month appends separate adjustments. None of
    these paths rewrites earlier records. Commands, orders, plans, reference
    caches and finalization metadata remain mutable and are never shared.
    """
    counts = getattr(room, "_export_record_counts", {})
    for key, rows in (("physical", room.physical.rows), ("interval", room.interval_ledger),
                      ("monthly", room.monthly_adjustment_ledger)):
        for index in range(counts.get(key, 0), len(rows)):
            rows[index] = _immutable_record(rows[index])
            if key == "physical":
                row = rows[index]
                room.physical._day_rows[row['day']][row['point']] = row
        counts[key] = len(rows)
    for seat_id, rows in room.settlements.items():
        key = "settlements:" + seat_id
        for index in range(counts.get(key, 0), len(rows)):
            rows[index] = replace(rows[index], point_rows=_immutable_record(rows[index].point_rows))
        if isinstance(rows, CompactSequence):
            rows.pack_range(counts.get(key, 0), len(rows))
        counts[key] = len(rows)
    for seat_id, rows in room.settlement_adjustments.items():
        key = "adjustments:" + seat_id
        for index in range(counts.get(key, 0), len(rows)):
            rows[index] = _immutable_record(rows[index])
        if isinstance(rows, CompactSequence):
            rows.pack_range(counts.get(key, 0), len(rows))
        counts[key] = len(rows)
    room._export_record_counts = counts
    room.physical.compact_history(room.trading_day.isoformat(), finished=room.finished)


@dataclass(frozen=True)
class TrainingExportSnapshot:
    room: TrainingRoom
    store: DecisionStore
    boundary: dict
    pending: tuple

    def decisions(self):
        self.store.validate_pending(self.pending)
        pending = {row["id"]: row for row in self.pending}
        for row in self.store.iter_decisions(self.boundary["room_id"],
                rowid_cutoff=self.boundary["decision_rowid"]):
            pending.pop(row["id"], None)
            yield row
        for row in pending.values():
            yield {**row, "index_source": "committed_pending"}

    def annotations(self):
        return self.store.annotations(self.boundary["room_id"],
            rowid_cutoff=self.boundary["decision_rowid"],
            id_cutoff=self.boundary["annotation_id"])

    def summary(self):
        result = {"total": 0, "by_controller": {}, "by_kind": {}, "by_seat": {},
                  "expert_annotations": len(self.annotations())}
        for row in self.decisions():
            result["total"] += 1
            for group, key in (("by_controller", "controller"), ("by_kind", "kind"), ("by_seat", "seat_id")):
                if row[key] is not None:
                    counts = result[group]
                    counts[row[key]] = counts.get(row[key], 0) + 1
        return result


def capture_training_export(room_id: str, room: TrainingRoom) -> TrainingExportSnapshot:
    """Capture economic state only, under the same lock as commit and annotation.

    Explicit projection avoids copying any room/seat authentication or observed
    session state. Every mutable economic field is deep detached; only enforced
    immutable committed records and contract-book opening data can be shared.
    """
    with ROOM_LOCK, MANAGEMENT_LOCK:
        if room.preseason["enabled"] and not room.finished:
            raise PermissionError("集中竞价房间全场审计记录须终场后导出")
        started = monotonic()
        _prepare_export_records(room)
        room.contract_book  # Materialize before copying its economic caches.
        names = ("rules", "spot_rules", "start_day", "seed", "scenario_controls",
            "roster_settings", "month_preset", "training_end_day", "horizon_days",
            "physical_options", "generation_portfolios", "market", "roster", "participants", "production",
            "generation_snapshot", "generation_plans", "generation_weights",
            "_generation_factors_cache", "physical", "interval_ledger",
            "opening_contract_counterparty", "_opening_contract_cache", "_contract_book",
            "finalized_months", "_final_settlements", "settlement_adjustments", "monthly_adjustment_ledger",
            "settlement_policy", "settlements", "public_spot", "day_ahead_results", "current_point",
            "started", "finished", "preseason", "_contract_slots", "_contract_index_revision")
        projection = {key: getattr(room, key) for key in names}
        projection["commands"] = [{key: command[key] for key in command
            if key not in {"token_digest", "name"}} for command in room.commands]
        human_seats = {command["seat_id"] for command in projection["commands"]
                       if command["type"] == "join"}
        projection["seats"] = {key: SimpleNamespace(id=seat.id, name=seat.name,
            kind=seat.kind, size=seat.size, is_human=key in human_seats)
            for key, seat in room.seats.items()}
        frozen = TrainingRoom.__new__(TrainingRoom)
        frozen.__dict__.update(deepcopy(projection))
        pending = tuple(deepcopy(room.pending_decisions))
        store = decision_store()
        store.validate_pending(pending)
        prefix = store.capture_prefix(room_id)
        boundary = {"room_id": room_id, "captured_at": utc_now(), **prefix,
            "commands": len(frozen.commands), "market_events": len(frozen.market.events),
            "trades": len(frozen.market.trades), "physical_rows": len(frozen.physical.rows),
            "point": frozen.current_point, "pending_decisions": len(pending),
            "capture_seconds": round(monotonic() - started, 6)}
        return TrainingExportSnapshot(frozen, store, boundary, pending)


def training_export(room_id: str, room: TrainingRoom | TrainingExportSnapshot) -> dict:
    snapshot = room if isinstance(room, TrainingExportSnapshot) else capture_training_export(room_id, room)
    room = snapshot.room
    months = room.financial_months()
    pending = sum(row["pending_reference_points"] for row in months)
    trade_ids_by_order: dict[int, list[int]] = {}
    for trade in room.market.trades:
        trade_ids_by_order.setdefault(trade.buy_order_id, []).append(trade.id)
        trade_ids_by_order.setdefault(trade.sell_order_id, []).append(trade.id)
    order_outcomes = {}
    for order in room.market.orders.values():
        order_outcomes[str(order.id)] = {
            "seat_id": order.agent_id, "status": order.status,
            "filled_mwh": round(order.quantity_mwh - order.remaining_mwh, 6),
            "fill_ratio": round((order.quantity_mwh - order.remaining_mwh) / order.quantity_mwh, 6),
            "trade_ids": trade_ids_by_order.get(order.id, [])}
    return {"manifest": {"schema_version": DECISION_SCHEMA_VERSION, "engine_version": ENGINE_VERSION, "engine_fingerprint": ENGINE_FINGERPRINT,
                         "taxonomy_version": TAXONOMY_VERSION, "room_id": room_id,
                         "exported_at": utc_now(), "source": "synthetic_training_room",
                         "capture_boundary": snapshot.boundary,
                         "capture_note": "Decision evidence starts when this feature is enabled; older room history cannot be reconstructed as observations.",
                         "observation_note": "Client-referenced server snapshot when available, otherwise explicitly marked server reconstruction; not proof of human attention. Never join future outcomes into policy inputs.",
                         "actor_note": "AI means deterministic heuristic policy, not a trained model."},
            "financial_schema_version": 1,
            "financial_versions": "immutable_provisional_plus_monthly_adjustment",
            "financial_finalized": room.financial_finalized,
            "finalized_months": deepcopy(room.finalized_months),
            "financial_status": {
                "phase": "pending_reference" if pending else "final" if room.financial_finalized else "provisional",
                "pending_reference_account_points": pending,
                "known_amount_only": bool(pending),
                "scope": "completed_daily_statements", "months": months},
            "posthoc_settlements_note": "Immutable original daily statements; add settlement_adjustments.adjustment_yuan to reconstruct subject_analysis.simulated_settlement_yuan. Calendar-month finalization does not manufacture missing reference samples.",
            "reference_policy": "confirmed_gross_directional_quantity_weighted_v1",
            "rounding_policy": "fsum_binary_components_then_decimal_half_up_cents",
            "initial_contract_manifest": deepcopy(room.contract_book.manifest),
            "settlement_adjustments": plain_records(room.settlement_adjustments),
            "monthly_adjustment_ledger": deepcopy(room.monthly_adjustment_ledger),
            "rules": asdict(room.rules), "spot_rules": room.spot_rules,
            "start_day": room.start_day.isoformat(),
            "seed": room.seed, "scenario_controls": room.scenario_controls,
            "month_preset": room.month_preset, "roster_settings": room.roster_settings,
            "roster": roster_snapshot(room.roster),
            "generation_snapshot": room.generation_snapshot,
            "production_profile_snapshots": {key: model.profile for key, model in room.production.items()},
            "commands": [{key: value for key, value in command.items()
                          if key not in {"token_digest", "name"}} for command in room.commands],
            "market_events": room.market.events, "public_spot": room.public_spot,
            "physical_rows": plain_records(room.physical.rows), "interval_ledger": room.interval_ledger,
            "opening_contracts": room.opening_contracts, "training_end_day": room.training_end_day.isoformat(),
            "decisions": list(snapshot.decisions()), "expert_annotations": snapshot.annotations(),
            "subject_analysis": subject_analysis(room, snapshot.summary()["by_seat"]),
            "posthoc_order_outcomes": order_outcomes,
            "posthoc_settlements": {seat_id: [{**asdict(row), "delivery_day": row.delivery_day.isoformat()}
                                            for row in rows]
                                    for seat_id, rows in room.settlements.items()}}


def subject_analysis(room: TrainingRoom, decision_counts: dict[str, int]) -> list[dict]:
    from .analysis_financial import closed_statement_status
    realized_days = {row["day"] for row in room.interval_ledger}
    volumes: dict[str, float] = {}
    trades: dict[str, int] = {}
    for trade in room.market.trades:
        for seat_id in (trade.buyer_id, trade.seller_id):
            volumes[seat_id] = volumes.get(seat_id, 0.0) + trade.quantity_mwh
            trades[seat_id] = trades.get(seat_id, 0) + 1
    orders: dict[str, int] = {}
    for order in room.market.orders.values():
        orders[order.agent_id] = orders.get(order.agent_id, 0) + 1
    return [{"seat_id": seat.id, "name": seat.name, "kind": seat.kind,
             "size": seat.size, "controller": "human" if seat.is_human else "ai",
             "decision_records": decision_counts.get(seat.id, 0),
             "orders": orders.get(seat.id, 0), "trades": trades.get(seat.id, 0),
             "training_evaluation": room.evaluation(seat.id),
             "traded_mwh": round(volumes.get(seat.id, 0.0), 3),
             "simulated_settlement_yuan": room.statement_totals(seat.id)["closed_day_statement_yuan"],
             "settlement_rounding_scope": "immutable_daily_cents_plus_existing_daily_adjustments",
             "settlement_financial_status": closed_statement_status(room, seat.id, realized_days)}
            for seat in room.seats.values()]


def write_training_archive(room_id: str, room: TrainingRoom | TrainingExportSnapshot, output) -> None:
    """Write a compressed training bundle without loading all decisions in RAM."""
    snapshot = room if isinstance(room, TrainingExportSnapshot) else capture_training_export(room_id, room)
    room = snapshot.room
    if room.preseason["enabled"] and not room.finished:
        raise PermissionError("集中竞价房间全场审计记录须终场后导出")
    trade_ids_by_order: dict[int, list[int]] = {}
    for trade in room.market.trades:
        trade_ids_by_order.setdefault(trade.buy_order_id, []).append(trade.id)
        trade_ids_by_order.setdefault(trade.sell_order_id, []).append(trade.id)

    def encode(value: object) -> bytes:
        return (json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":")) + "\n").encode("utf-8")

    with ZipFile(output, "w", compression=ZIP_DEFLATED, compresslevel=6) as archive:
        archive.writestr("manifest.json", json.dumps({
            "schema_version": DECISION_SCHEMA_VERSION, "engine_version": ENGINE_VERSION, "engine_fingerprint": ENGINE_FINGERPRINT, "taxonomy_version": TAXONOMY_VERSION,
            "room_id": room_id, "exported_at": utc_now(), "source": "synthetic_training_room",
            "capture_boundary": snapshot.boundary,
            "financial_schema_version": 1,
            "financial_versions": "immutable_provisional_plus_monthly_adjustment",
            "observation_semantics": "server_reconstructed_pre_action",
            "posthoc_files": ["order_outcomes.jsonl", "settlements.jsonl", "final_settlements.jsonl",
                              "settlement_adjustments.jsonl", "monthly_adjustment_ledger.jsonl"],
            "legacy_note": "Older commands have no reconstructed decision observation",
            "policy_note": "AI is a deterministic heuristic, not a trained model"
        }, ensure_ascii=False))
        archive.writestr("configuration.json", json.dumps({
            "rules": asdict(room.rules), "spot_rules": room.spot_rules,
            "start_day": room.start_day.isoformat(),
            "seed": room.seed, "scenario_controls": room.scenario_controls,
            "month_preset": room.month_preset, "roster_settings": room.roster_settings,
            "roster": roster_snapshot(room.roster),
            "generation_snapshot": room.generation_snapshot,
            "production_profile_snapshots": {key: model.profile for key, model in room.production.items()},
            "public_spot": room.public_spot,
            "training_end_day": room.training_end_day.isoformat(), "physical_options": cooling_public_options(room.physical_options,room.physical.step),
            "opening_contracts": room.opening_contracts,
            "initial_contract_manifest": room.contract_book.manifest,
            "financial_finalized": room.financial_finalized,
            "finalized_months": deepcopy(room.finalized_months),
            "reference_policy": "confirmed_gross_directional_quantity_weighted_v1",
            "rounding_policy": "fsum_binary_components_then_decimal_half_up_cents"
        }, ensure_ascii=False, allow_nan=False))
        sources = {
            "commands.jsonl": ({key: value for key, value in command.items()
                                if key not in {"token_digest", "name"}} for command in room.commands),
            "market_events.jsonl": iter(room.market.events),
            "physical_rows.jsonl": iter(room.physical.rows),
            "interval_ledger.jsonl": iter(room.interval_ledger),
            "initial_contracts.jsonl": iter(room.contract_book.records),
            "settlement_adjustments.jsonl": (row for rows in room.settlement_adjustments.values() for row in rows),
            "monthly_adjustment_ledger.jsonl": iter(room.monthly_adjustment_ledger),
            "final_settlements.jsonl": ({"seat_id": seat_id, **row}
                                    for seat_id in room.settlements for row in room.display_settlements(seat_id)),
            "trades.jsonl": ({**asdict(trade), "delivery_day": trade.delivery_day.isoformat()}
                             for trade in room.market.trades),
            "decisions.jsonl": snapshot.decisions(),
            "expert_annotations.jsonl": iter(snapshot.annotations()),
            "subject_analysis.jsonl": iter(subject_analysis(room, snapshot.summary()["by_seat"])),
            "order_outcomes.jsonl": ({"order_id": order.id, "seat_id": order.agent_id,
                                      "status": order.status,
                                      "filled_mwh": round(order.quantity_mwh - order.remaining_mwh, 6),
                                      "fill_ratio": round((order.quantity_mwh - order.remaining_mwh) /
                                                          order.quantity_mwh, 6),
                                      "trade_ids": trade_ids_by_order.get(order.id, [])}
                                     for order in room.market.orders.values()),
            "settlements.jsonl": ({"seat_id": seat_id, **asdict(row),
                                   "delivery_day": row.delivery_day.isoformat()}
                                  for seat_id, rows in room.settlements.items() for row in rows),
        }
        for name, rows in sources.items():
            # Full-month point statements can exceed 2 GiB before compression.
            with archive.open(name, "w", force_zip64=True) as member:
                for row in rows:
                    member.write(encode(row))


def save_match(match_id: str, match: GameSession) -> None:
    DATA.mkdir(parents=True, exist_ok=True)
    payload = {
        "engine_version": ENGINE_VERSION, "engine_fingerprint": ENGINE_FINGERPRINT,
        "schema_version": 2 if match.legacy_external_bot else (4 if match.network_enabled or match.production else 3),
        "rules": asdict(match.rules), "start_day": match.start_day.isoformat(),
        "spot_rules": match.spot_rules,
        "seed": match.seed, "human_role": match.human_role,
        "scenario_controls": match.scenario_controls,
        "production_profile": match.production.profile_id if match.production else None,
        "production_profile_snapshot": match.production.profile if match.production else None,
        "bot_profile_snapshots": {key: model.profile for key, model in match.bot_production.items()},
        "telemetry_mode": match.telemetry_mode,
        "network_enabled": match.network_enabled,
        "generation_snapshot": match.generation_snapshot,
        "commands": match.commands,
    }
    target = DATA / f"{match_id}.json"
    pending = DATA / f"{match_id}.tmp"
    pending.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    pending.replace(target)


def load_match(match_id: str) -> GameSession:
    if len(match_id) != 12 or not match_id.isalnum():
        raise ValueError("invalid match id")
    path = DATA / f"{match_id}.json"
    if not path.exists():
        raise ValueError("match not found")
    payload = json.loads(path.read_text(encoding="utf-8"))
    require_compatible(payload)
    if payload.get("schema_version") not in (2, 3, 4):
        raise ValueError("saved match uses an older clock version")
    match = GameSession(MarketRules.from_dict(payload["rules"]),
                        date.fromisoformat(payload["start_day"]),
                        payload["seed"], payload["human_role"],
                        legacy_external_bot=payload["schema_version"] == 2,
                        scenario_controls=payload.get("scenario_controls"),
                        production_profile=payload.get("production_profile"),
                        telemetry_mode=payload.get("telemetry_mode", "delayed"),
                        network_enabled=payload.get("network_enabled", False),
                        production_profile_snapshot=payload.get("production_profile_snapshot"),
                        bot_profile_snapshots=payload.get("bot_profile_snapshots"),
                        generation_snapshot=payload.get("generation_snapshot"),
                        spot_rules_snapshot=payload.get("spot_rules", {}))
    for command in payload["commands"]:
        kind = command["type"]
        if kind == "submit":
            match.submit_human(command["side"], date.fromisoformat(command["delivery_day"]),
                               command["period"], command["price"], command["quantity_mwh"])
        elif kind == "cancel":
            match.cancel_human(command["order_id"])
        elif kind == "ai_round":
            match.ai_round()
        elif kind == "advance":
            match.advance()
        elif kind == "tick":
            match.advance_tick()
        elif kind == "production_plan":
            match.set_production_plan(date.fromisoformat(command["delivery_day"]), command["mode"],
                                      command.get("recovery_mwh"))
        elif kind == "production_curtail":
            match.curtail_production(command["duration_points"], command["fraction"])
        elif kind == "price_response":
            match.set_price_response(command["threshold"], command["fraction"])
        elif kind == "statement_confirm":
            match.confirm_statement()
        elif kind == "statement_query":
            match.query_statement(command["category"], command["note"])
        else:
            raise ValueError("unknown saved command")
    return match


def assign_company(room, member, subject_id, digest):
    portfolio = room.generation_portfolios.get(subject_id)
    if portfolio:
        room.assign_generation_portfolio(subject_id, member["name"], digest)
        member["portfolio_id"] = subject_id
        return portfolio.unit_ids[0]
    if any(subject_id in p.unit_ids for p in room.generation_portfolios.values()):
        raise ValueError("该交易单元属于综合能源企业，请选择企业整体")
    room.assign_seat(subject_id, member["name"], digest)
    member.pop("portfolio_id", None)
    return subject_id


# The index is derived; JSON retains its complete durable outbox. Never let a
# competing SQLite writer hold the global request locks for its default 30s.
DECISION_INDEX_BUSY_SECONDS = .05


def _index_room_decisions(room_id, room, directory):
    records = list(room.pending_decisions)
    if not records:
        return True
    try:
        DecisionStore(directory / "decisions.sqlite3",
                      timeout=DECISION_INDEX_BUSY_SECONDS).append(records)
    except Exception as error:
        print(f"Decision index append deferred for room {room_id}: "
              f"{type(error).__name__}; pending evidence remains in the room archive.", flush=True)
        return False
    acknowledged = {record["id"] for record in records}
    room.pending_decisions[:] = [record for record in room.pending_decisions
                                if record["id"] not in acknowledged]
    return True


def save_room(room_id: str, room: TrainingRoom, *, directory: Path | None = None, index_decisions: bool = True) -> None:
    _prepare_export_records(room)
    directory = ROOM_DATA if directory is None else directory
    if directory.resolve() == ROOM_DATA.resolve() and (MANAGEMENT.path.parent / '.assignment-commit' / 'pending.json').exists():
        raise RoomCommitError('assignment publication pending; retry after recovery')
    directory.mkdir(parents=True, exist_ok=True)
    payload = {"schema_version": 2, "engine_version": ENGINE_VERSION,
               "engine_fingerprint": ENGINE_FINGERPRINT, "rules": asdict(room.rules),
               "spot_rules": room.spot_rules,
               "start_day": room.start_day.isoformat(), "seed": room.seed,
               "host_digest": room.host_digest, "invite_digest": room.invite_digest,
               "additional_host_digests": sorted(room.additional_host_digests),
               "managed": room.managed,
               "training_end_day": room.training_end_day.isoformat(),
               "horizon_days": room.horizon_days,
               "physical_options": room.physical_options,
               "practice": getattr(room, "practice", False),
               "parent_room_id": getattr(room, "parent_room_id", None),
               "practice_room_id": getattr(room, "practice_room_id", None),
               "scenario_controls": room.scenario_controls,
               "month_preset_snapshot": room.month_preset,
               "roster_settings": room.roster_settings,
               "profile_snapshots": {key: model.profile for key, model in room.production.items()},
               "generation_snapshot": room.generation_snapshot,
               "roster_snapshot": roster_snapshot(room.roster),
               "commands": room.commands, "pending_decisions": room.pending_decisions,
               "day_ahead_results": room.day_ahead_results,
               "clock": room.clock.export(), "clock_cursor": room.clock_cursor()}
    target = directory / f"{room_id}.json"
    pending = directory / f"{room_id}.tmp"
    # Keep the complete archive, but avoid a full JSON string and its UTF-8
    # copy coexisting with the live room and private economic candidate.
    # Only a successfully closed temporary file crosses the commit boundary.
    with pending.open("w", encoding="utf-8") as stream:
        json.dump(payload, stream, ensure_ascii=False)
    checkpoint_digest = None
    if room.finished and room.physical_options.get("finished_checkpoint") is True:
        try:
            from .finished_checkpoint import archive_digest
            # Hash this exact pending generation, not a later replacement of
            # the public path by another writer.
            checkpoint_digest = archive_digest(pending)
        except Exception as error:
            print(f"Finished room cache digest deferred: {type(error).__name__}", flush=True)
    pending.replace(target)
    if not index_decisions:
        return
    if not _index_room_decisions(room_id, room, directory):
        return
    if checkpoint_digest is not None:
        # The economic JSON has already committed. An optional cache failure
        # must not turn that successful commit into a false transaction failure.
        try:
            from .finished_checkpoint import schedule_finished
            schedule_finished(room, target, committed_digest=checkpoint_digest)
        except Exception as error:
            print(f"Finished room cache deferred: {type(error).__name__}; command archive retained.", flush=True)


def _room_from_archive(payload):
    return TrainingRoom(MarketRules.from_dict(payload["rules"]),
                        date.fromisoformat(payload["start_day"]), payload["seed"],
                        payload["host_digest"], payload["invite_digest"],
                        payload.get("scenario_controls"),
                        payload.get("profile_snapshots"),
                        payload.get("generation_snapshot"),
                        payload.get("roster_snapshot"),
                        payload.get("roster_settings"),
                        payload.get("month_preset_snapshot"),
                        payload.get("spot_rules", {}),
                        training_end_day=date.fromisoformat(payload["training_end_day"]) if payload.get("training_end_day") else None,
                        horizon_days=payload.get("horizon_days"),
                        clock_options={key: payload["clock"][key] for key in
                            ("mode", "trading_seconds", "delivery_seconds_per_step", "preparation_seconds", "auto_continue")
                            if key in payload.get("clock", {})},
                        physical_options=payload.get("physical_options"))


def load_room(room_id: str, *, directory: Path | None = None,
              management: Management | None = None, progress=None) -> TrainingRoom:
    directory = ROOM_DATA if directory is None else directory
    management = MANAGEMENT if management is None else management
    if len(room_id) != 12 or not room_id.isalnum():
        raise ValueError("invalid room id")
    path = directory / f"{room_id}.json"
    if not path.exists():
        raise ValueError("room not found")
    archive_bytes = path.read_bytes()
    payload_digest = sha256(archive_bytes).hexdigest()
    payload = json.loads(archive_bytes)
    del archive_bytes
    if payload.get("schema_version") == 1 and not payload.get("commands"):
        room = TrainingRoom(MarketRules.from_dict(payload["rules"]),
                            date.fromisoformat(payload["start_day"]), payload["seed"],
                            payload["host_digest"], payload["invite_digest"],
                            payload.get("scenario_controls"),
                            spot_rules_snapshot=payload.get("spot_rules", {}))
        save_room(room_id, room, directory=directory)
        return room
    require_compatible(payload)
    if payload.get("schema_version") != 2:
        raise ValueError("unsupported room version")
    room = _room_from_archive(payload)
    checkpoint_used = False
    checkpoint_failed = False
    if (payload.get("clock_cursor", {}).get("finished") is True and
            room.physical_options.get("finished_checkpoint") is True):
        try:
            from .finished_checkpoint import read_finished
            room = read_finished(room, path, payload, payload_digest=payload_digest)
            checkpoint_used = True
        except Exception as error:
            # A failed parser may have partly filled the candidate. Never use
            # those fields for replay; construct a completely fresh room.
            print(f"Finished room cache unavailable: {type(error).__name__}; replaying command archive.", flush=True)
            room = _room_from_archive(payload)
            checkpoint_failed = True
    # Unmarked legacy rooms fail closed when account management is configured.
    room.managed = payload.get("managed", bool(management.read()["accounts"]))
    room.additional_host_digests = set(payload.get("additional_host_digests", []))
    commands = payload["commands"]
    if progress:
        progress(0, len(commands))
    for index, command in enumerate(() if checkpoint_used else commands, 1):
        kind = command["type"]
        if kind == "join":
            room.assign_seat(command["seat_id"], command["name"],
                      command["token_digest"], command["telemetry_mode"])
        elif kind == "start":
            room.start()
        elif kind == "submit":
            room.submit(command["seat_id"], command["side"],
                        date.fromisoformat(command["delivery_day"]),
                        command["period"], command["price"], command["quantity_mwh"])
        elif kind == "submit_batch":
            room.submit_batch(command["seat_id"], command["orders"])
        elif kind == "preseason_open":
            from .preseason import replay_open
            replay_open(room, command)
        elif kind == "preseason_submit":
            from .preseason import submit as preseason_submit
            preseason_submit(room, command["actor"], command["rows"], command["request_id"], command["expected_revision"])
        elif kind == "preseason_clear":
            from .preseason_clearing import ALGORITHM
            if command.get("algorithm") != ALGORITHM:raise ValueError("unknown preseason clearing algorithm")
            from .preseason import close_bidding
            close_bidding(room)
        elif kind == "auction_submit":
            room.auction_submit(command["seat_id"], command["orders"])
        elif kind == "auction_cancel":
            room.auction_cancel(command["seat_id"], command["order_ids"])
        elif kind == "auction_clear":
            room.auction_clear(date.fromisoformat(command["delivery_day"]))
        elif kind == "cancel_period":
            room.cancel_period(command["seat_id"], command["order_ids"])
        elif kind == "cancel":
            room.cancel(command["seat_id"], command["order_id"])
        elif kind == "ai_round":
            room.ai_round()
        elif kind == "request_receipt":
            request_receipts.restore(room, command)
        elif kind == "arrivals":
            room.advance_arrivals(command["target"], command.get("before_tie"))
        elif kind == "tick":
            room.advance_tick()
        elif kind == "advance":
            room.advance_day()
        elif kind == "production_plan":
            room.set_production_plan(command["seat_id"],
                                     date.fromisoformat(command["delivery_day"]), command["mode"])
        elif kind == "generation_plan":
            room.set_generation_plan(command["seat_id"],
                                     date.fromisoformat(command["delivery_day"]),
                                     command["available_fraction"])
        elif kind == "battery_plan":
            room.set_battery_plan(command["seat_id"], command["power_mw"])
        elif kind == "curtail":
            room.curtail(command["seat_id"], command["duration_points"], command["fraction"])
        else:
            raise ValueError("unknown saved room command")
        _prepare_export_records(room)
        if progress:
            progress(index, len(commands))
    if checkpoint_used and progress:
        progress(len(commands), len(commands))
    # Keep published vintages immutable. Older candidate archives never had a
    # cleared DA result: retain blanks, rather than backfilling imaginary history.
    saved_ahead = payload.get("day_ahead_results", {})
    for day, value in saved_ahead.items():
        if room.day_ahead_results.get(day) != value:
            raise ValueError("saved day-ahead clearing differs from replay")
    room.day_ahead_results = deepcopy(saved_ahead)
    saved_cursor = payload.get("clock_cursor")
    if saved_cursor is not None and saved_cursor != room.clock_cursor():
        raise ValueError("saved clock cursor does not match economic replay")
    if payload.get("clock") is not None:
        room.sync_clock()
        expected_phase, expected_step = room.clock.phase, room.clock.trade_step
        room.clock = TrainingClock.restore(payload["clock"])
        if (room.clock.phase, room.clock.trade_step) != (expected_phase, expected_step):
            raise ValueError("saved clock phase does not match economic replay")
    else:
        # Existing records remain manually stepped until an administrator opts in.
        room.clock = TrainingClock()
        room.sync_clock()
    # Replay reconstructs economics; pending original evidence is authoritative
    # archive content and must survive a temporarily unavailable derived index.
    room.pending_decisions = list(payload.get("pending_decisions", []))
    _index_room_decisions(room_id, room, directory)
    room.room_id = room_id
    room.practice = payload.get("practice", False)
    room.parent_room_id = payload.get("parent_room_id")
    room.practice_room_id = payload.get("practice_room_id")
    room.record_decisions = True
    if checkpoint_failed and room.finished:
        # Repair only after the authoritative command replay fully verified.
        # Preserve a rejected derived cache for diagnosis rather than losing it.
        try:
            from .finished_checkpoint import cache_path, schedule_finished
            rejected = cache_path(directory, room_id, payload_digest)
            if rejected.exists():
                rejected.replace(rejected.with_name(rejected.name + ".rejected-" + uuid4().hex))
            schedule_finished(room, path, committed_digest=payload_digest)
        except Exception as error:
            print(f"Finished room cache repair deferred: {type(error).__name__}", flush=True)
    return room


def _freeze_room_clock(room, error):
    with ARRIVAL_GATE.lock:
        room.clock.pause()
        room.clock.error = room.clock.error or type(error).__name__
    # Operational stop only: invalidate the view without publishing failed economics.
    if getattr(room, "room_id", None):
        LIVE_EVENTS.publish(room.room_id)


def _clock_candidate(room: TrainingRoom, room_id: str, operation, *,
                     freeze_on_operation_error: bool = True, freeze_on_save_error: bool = True) -> TrainingRoom:
    """Persist a clock operation on a private copy before publishing its state."""
    try:
        candidate = deepcopy(room)
    except Exception as error:
        _freeze_room_clock(room, error)
        raise
    try:
        operation(candidate)
    except Exception as error:
        if freeze_on_operation_error:
            _freeze_room_clock(room, error)
        raise
    try:
        save_room(room_id, candidate)
    except Exception as error:
        if freeze_on_save_error:
            _freeze_room_clock(room, error)
        raise RoomCommitError(type(error).__name__) from error
    # Ordinary declarations must keep consuming the current information window.
    # Reanchoring every committed order previously reset elapsed time and let
    # frequent trading postpone the next physical tick indefinitely. Only a
    # new physical interval or an explicit start/resume gets a fresh anchor
    # after its calculation/save; retain the existing no-catch-up behavior.
    new_window = (not room.clock.running or
                  (candidate.clock.phase, candidate.physical.step) !=
                  (room.clock.phase, room.physical.step))
    if candidate.clock.running and new_window:
        candidate.clock.published()
    # Preserve object identity for request handlers and other readers while
    # replacing every economic and clock field with the committed candidate.
    old_auction = getattr(room, "preseason", {})
    new_auction = getattr(candidate, "preseason", {})
    sealed_private = (old_auction.get("enabled") and
                      old_auction.get("phase") == new_auction.get("phase") == "bidding")
    with ARRIVAL_GATE.lock:
        room.__dict__.clear()
        room.__dict__.update(candidate.__dict__)
    # Even bid-change counts/timing stay private during sealed submission.
    if not sealed_private:
        LIVE_EVENTS.publish(room_id)
    return room


def check_progress_cursor(room: TrainingRoom, body: dict) -> None:
    """Compare an organizer's original cursor while the room lock is held.

    Managed training clients must supply it. Unmanaged legacy clients retain
    their existing API, but supplied cursors are always checked. A lost response
    can be retried explicitly with the original cursor, never a newly read one.
    """
    expected = body.get("expected_cursor")
    actual = room.clock_cursor()
    if expected is None and not room.managed:
        return
    if (not isinstance(expected, dict) or set(expected) != set(actual) or
            any(type(expected[key]) is not type(value) for key, value in actual.items())):
        raise ValueError("training progression requires the original clock cursor")
    # NPC/human arrivals may move inside this SAME physical interval after
    # the organizer read the page, including during request admission itself.
    # They must not invalidate a clock action. A changed day/point/lifecycle
    # still rejects stale retries; a cursor from the future is never accepted.
    if (any(expected[key] != value for key,value in actual.items()
            if key != 'arrival_microseconds') or
            ('arrival_microseconds' in actual and
             not 0 <= expected['arrival_microseconds'] <= actual['arrival_microseconds'])):
        raise ProgressCursorChanged()


class ProgressCursorChanged(ValueError):
    pass


def _advance_clock_once(room: TrainingRoom, room_id: str) -> TrainingRoom:
    """Consume and atomically persist one tick through the existing tick path."""
    if room.clock.error:
        raise ValueError("clock stopped after an error; inspect the saved room")
    if not room.started or room.finished or room.clock.phase not in {"preparation", "trading", "delivery"}:
        raise ValueError("room clock is not in an active phase")

    def advance(candidate):
        if candidate.clock.phase == "preparation":
            while candidate.current_point < 40:
                candidate.advance_tick()
        else:
            candidate.advance_tick()
        candidate.clock.reset_interval()

    return _clock_candidate(room, room_id, advance)


def _end_clock_trading(room: TrainingRoom, room_id: str) -> TrainingRoom:
    if room.clock.error:
        raise ValueError("clock stopped after an error; inspect the saved room")
    if room.clock.running or room.clock.phase != "trading":
        raise ValueError("pause the clock while trading is active")

    def advance_to_delivery(candidate):
        if not candidate.started or candidate.finished:
            raise ValueError("room is not trading")
        while candidate.clock.phase == "trading" and candidate.clock.trade_step < 20:
            candidate.advance_tick()
            candidate.clock.reset_interval()

    return _clock_candidate(room, room_id, advance_to_delivery)


def _change_room_clock(room: TrainingRoom, room_id: str, action: str) -> TrainingRoom:
    def change(candidate):
        getattr(candidate.clock, action)()

    return _clock_candidate(room, room_id, change, freeze_on_operation_error=False)


def _start_room_clock(room: TrainingRoom, room_id: str, observation: dict) -> TrainingRoom:
    if room.managed and not any(seat.is_human for seat in room.seats.values()):
        raise ValueError("请先为至少一名成员分配主体或完成自选，再开赛")
    def begin(candidate):
        candidate.start()
        candidate.trace(None, "organizer", "start", observation,
                        {"action": "start"},
                        {"accepted": True,
                         "market_event_index_after": len(candidate.market.events)})

    return _clock_candidate(room, room_id, begin, freeze_on_operation_error=False)


def validate_trade_admission(room, action):
    if action not in {"orders", "orders-batch", "cancel", "cancel-period"}:
        return
    ticket = ARRIVAL_REQUEST.get()
    if ticket is not None:
        ARRIVAL_GATE.claim(ticket)
        if not ticket.frame or ticket.frame[4] != "trading":
            raise AdmissionExpired("申报到达时尚未开盘或已切换阶段，本次未执行；开盘后请重新确认申报")
        if ticket.frame[0] != room.trading_day.isoformat():
            raise AdmissionExpired("申报所属交易日已结束，本次未执行")


def arrival_metadata():
    ticket = ARRIVAL_REQUEST.get()
    if ticket is None or not ticket.frame:
        return None
    day, point, target, tie, phase = ticket.frame
    return {"server_sequence": ticket.sequence, "trading_day": day,
            "published_point_at_receipt": point, "microseconds": target,
            "tie": tie, "phase_at_receipt": phase}


def _drain_arrival_clock(room_id, room):
    """Honor an admitted human's original frontier before costly room work."""
    own = ARRIVAL_REQUEST.get()
    if own is not None and own.room_id != room_id:
        own = None
    with ARRIVAL_GATE.lock:
        if own is not None:
            ARRIVAL_GATE.claim(own)
        if room.clock.error:
            return False
        pending = ARRIVAL_GATE.first(room_id)
        now = monotonic()
        if room.clock.phase != "trading" or not room.started or room.finished:
            advance = is_due(room.clock, now) and (pending is None or pending is own)
            target = tie = None
        else:
            if pending is None and not room.clock.running:
                return False
            frame = pending.frame if pending else capture_frame(room, now)
            if not frame or frame[0] != room.trading_day.isoformat() or frame[4] != "trading":
                if own is not None:
                    raise AdmissionExpired("room left the admitted trading window; no operation executed")
                return False
            target = frame[2]
            tie = frame[3] if pending else None
            boundary = (room.current_point - 39) * POINT
            # A pending human at the boundary may publish the new physical point
            # first, but polling/scheduler work cannot pass the human's ticket.
            advance = target >= boundary and (pending is None or pending is own)
            if not advance:
                if target >= boundary:
                    target, tie = boundary - 1, None
                if target < room.npc_arrival_cursor:
                    if own is not None:
                        raise AdmissionExpired("admitted frontier is no longer available; no operation executed")
                    return False
                queue = room.npc_arrival_queue
                if queue._sealed_through >= target:
                    return False
                if tie is not None and queue._last_key == (target, tie):
                    return False
                # No economic event is ready: regular scheduler polls need not
                # copy and save the whole room merely to advance empty time.
                if pending is None and (queue.next_time() is None or queue.next_time() > target):
                    return False
                ARRIVAL_RESERVED[room_id] = (frame[0], target, tie)
    if advance:
        _advance_clock_once(room, room_id)
        # An at-boundary human now observes the newly published interval.
        if own is not None and room.clock.phase == "trading":
            return _drain_arrival_clock(room_id, room) or True
        return True
    if target is None:
        return False
    try:
        _clock_candidate(room, room_id,
                         lambda candidate: candidate.advance_arrivals(target, tie))
        return True
    finally:
        with ARRIVAL_GATE.lock:
            ARRIVAL_RESERVED.pop(room_id, None)


def _drain_room_clock(room_id: str, room: TrainingRoom) -> bool:
    if room.uses_enterprise_arrivals:
        return _drain_arrival_clock(room_id, room)
    with ARRIVAL_GATE.lock:
        pending = ARRIVAL_GATE.first(room_id)
        own = ARRIVAL_REQUEST.get()
        if own is pending and own is not None:
            ARRIVAL_GATE.claim(own)
        if ARRIVAL_GATE.blocks_clock(room_id, room.trading_day.isoformat(), room.current_point):
            return False
    if room.clock.due():
        _advance_clock_once(room, room_id)
        return True
    return False


def _clock_worker(data_dir: Path) -> None:
    while not CLOCK_STOP.wait(.25):
        with ROOM_LOCK:
            with MANAGEMENT_LOCK:
                try:
                    from .assignment_commit import recover
                    recover(sys.modules[__name__])
                except OSError:
                    continue
            for room_id, room in list(ROOMS.items()):
                try:
                    _drain_room_clock(room_id, room)
                except Exception as error:
                    _freeze_room_clock(room, error)


def start_clock_scheduler(data_dir: Path) -> None:
    global CLOCK_THREAD
    CLOCK_STOP.clear()
    CLOCK_THREAD = Thread(target=_clock_worker, args=(data_dir,), daemon=True,
                          name="training-clock")
    CLOCK_THREAD.start()


class ArenaHandler(BaseHTTPRequestHandler):
    home_page = "index.html"

    def handle_one_request(self):
        self._pending_json = None
        self._defer_json = True
        self._response_started = False
        self._transport_failed = False
        self._transport_error = None
        try:
            super().handle_one_request()
        except OSError as error:
            # Covers final buffered flush. Errors before response construction
            # retain their original category (for example archive file I/O).
            if self._response_started:
                self._transport_failure(error)
            else:
                raise
        finally:
            # do_GET/do_POST have left every economic/management lock. Slow
            # sockets must not retain room locks or admitted trading tickets.
            self._defer_json = False
            pending = self._pending_json
            self._pending_json = None
            if pending is not None and not self._response_started:
                self._emit_json(*pending)

    def send_response(self, code, message=None):
        if getattr(self, "_response_started", False):
            raise RuntimeError("response already started")
        self._response_started = True
        super().send_response(code, message)

    def _transport_failure(self, error):
        self._transport_error = error
        self._transport_failed = True
        self.close_connection = True
        # Do not log exception text, URL queries, headers or request bodies.
        action = urlparse(self.path).path.rsplit("/", 1)[-1]
        print(f"response transport interrupted: {type(error).__name__}; action={action}", flush=True)

    def end_headers(self):
        try:
            super().end_headers()
        except OSError as error:
            self._transport_failure(error)

    def _write(self, data):
        if getattr(self, "_transport_failed", False):
            return False
        try:
            self.wfile.write(data)
            return True
        except OSError as error:
            self._transport_failure(error)
            return False

    def _json(self, status: int, payload: dict, *, retry_after: int | None = None) -> None:
        self._release_arrival()
        if getattr(self, "_response_started", False) or getattr(self, "_pending_json", None) is not None:
            return
        data = json.dumps(payload, ensure_ascii=False, allow_nan=False).encode("utf-8")
        if getattr(self, "_defer_json", False):
            self._pending_json = (status, data, retry_after)
            return
        self._emit_json(status, data, retry_after)

    def _emit_json(self, status, data, retry_after):
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        if retry_after is not None:
            self.send_header("Retry-After", str(retry_after))
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self._write(data)

    def _body(self) -> dict:
        length = int(self.headers.get("Content-Length", "0"))
        if not 0 <= length <= 65536:
            raise ValueError("request body too large")
        data = json.loads(self.rfile.read(length) or b"{}")
        validate_json_numbers(data)
        if not isinstance(data, dict):
            raise ValueError("request body must be an object")
        return data

    def _parts(self) -> list[str]:
        return [part for part in urlparse(self.path).path.split("/") if part]

    def _match(self, parts: list[str]) -> GameSession:
        if len(parts) < 3 or parts[0:2] != ["api", "matches"]:
            raise ValueError("invalid match path")
        try:
            return MATCHES[parts[2]]
        except KeyError:
            match = load_match(parts[2])
            MATCHES[parts[2]] = match
            return match

    def _room(self, parts: list[str], body: dict | None = None) -> TrainingRoom:
        if (MANAGEMENT.path.parent / '.assignment-commit' / 'pending.json').exists():
            with MANAGEMENT_LOCK:
                from .assignment_commit import recover
                recover(sys.modules[__name__])
        if len(parts) < 3 or parts[0:2] != ["api", "rooms"]:
            raise ValueError("invalid room path")
        room_id = parts[2]
        if room_id not in ROOMS:
            if len(room_id) != 12 or not room_id.isalnum():
                raise ValueError("invalid room id")
            path = ROOM_DATA / f"{room_id}.json"
            if not path.exists():
                raise ValueError("room not found")
            # Management callers already authenticate before requesting a room.
            # Direct room callers must authenticate against persisted metadata
            # before they may start or inspect an expensive restoration.
            if self._parts()[:2] == ["api", "rooms"]:
                saved = json.loads(path.read_text(encoding="utf-8"))
                managed = saved.get("managed", bool(MANAGEMENT.read()["accounts"]))
                if managed:
                    self._check_managed_room(room_id, self._access_token())
                elif len(parts) == 4 and parts[3] in {"join", "lobby"}:
                    invite = (body or {}).get("invite_code")
                    if not isinstance(invite, str) or not invite or not compare_digest(token_hash(invite), saved["invite_digest"]):
                        raise PermissionError("invalid room invite")
                else:
                    digest = token_hash(self._access_token())
                    allowed = [saved["host_digest"], *saved.get("additional_host_digests", [])]
                    allowed += [c["token_digest"] for c in saved.get("commands", []) if c["type"] == "join"]
                    if not any(compare_digest(digest, value) for value in allowed):
                        raise PermissionError("invalid room access token")
            raise RoomRestoring(request_room_restore(room_id))
        room = ROOMS[room_id]
        room.room_id = room_id
        room.record_decisions = True
        return room

    def _access_token(self) -> str:
        header = self.headers.get("Authorization", "")
        if not header.startswith("Bearer ") or len(header) < 20:
            raise PermissionError("room access token is required")
        return header[7:]

    def _active_unit(self):
        unit = self.headers.get("X-Arena-Unit")
        if unit is not None and (not unit or len(unit) > 96 or any(ord(c) < 33 for c in unit)):
            raise PermissionError("交易单元编号无效")
        return unit

    def _unit_account(self, account):
        return {**account, "_active_unit": self._active_unit(), "_require_unit": self.command == "POST"}

    @staticmethod
    def _check_managed_room(room_id: str, token: str) -> None:
        data = MANAGEMENT.read()
        room = ROOMS.get(room_id)
        if room is not None and not room.managed:
            return
        for account in data["accounts"].values():
            if not account.get("enabled", True) or not compare_digest(
                    MANAGEMENT.room_token(data, room_id, account["username"]), token):
                continue
            if account["role"] in {"admin", "super_admin"}:
                return
            digest = token_hash(token)
            if room and any(s.token_digest and compare_digest(s.token_digest, digest) for s in room.seats.values()):
                return
            if not room:
                path = ROOM_DATA / f"{room_id}.json"
                if path.exists():
                    saved = json.loads(path.read_text(encoding="utf-8"))
                    if any(c.get("type") == "join" and c.get("token_digest") == digest for c in saved.get("commands", [])):
                        return
        raise PermissionError("账号无权进入当前培训房间")

    def _room_events(self, parts, management=False):
        # Authentication uses headers, never URL tokens. No room/network lock
        # survives a wait or a socket write. Reconnect always requires snapshot.
        room_id = parts[2]
        token = self._access_token()
        def authorize(nonblocking=False):
            if not ROOM_LOCK.acquire(blocking=not nonblocking):
                return False
            acquired_management = False
            try:
                acquired_management = MANAGEMENT_LOCK.acquire(blocking=not nonblocking)
                if not acquired_management:
                    return False
                if management:
                    data = MANAGEMENT.read()
                    account = MANAGEMENT.authenticate(data, token)
                    from .world_api import resolve
                    return resolve(sys.modules[__name__], room_id, account, data)
                room = self._room(parts)
                room.authenticate(token, self._active_unit(), require_unit=self.command == "POST")
                self._check_managed_room(room_id, token)
                return room
            finally:
                if acquired_management:MANAGEMENT_LOCK.release()
                ROOM_LOCK.release()
        authorize()
        if not LIVE_EVENTS.acquire(room_id):
            self._json(429, {"error": "实时连接数量已满，请稍后重连"}, retry_after=2)
            return
        try:
            self.connection.settimeout(15)
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Accel-Buffering", "no")
            self.send_header("Connection", "close")
            self.end_headers()
            self.close_connection = True
            previous = LIVE_EVENTS.cursor(room_id)
            if not self._write(f'id: {previous}\nevent: resync\ndata: {{}}\n\n'.encode()):
                return
            self.wfile.flush()
            while not CLOCK_STOP.is_set():
                current = LIVE_EVENTS.wait(room_id, previous)
                if current != previous and not authorize(nonblocking=True):
                    if not self._write(b': waiting-for-committed-view\n\n'):
                        return
                    self.wfile.flush()
                    CLOCK_STOP.wait(.25)
                    continue
                packet = (f'id: {current}\nevent: changed\ndata: {{}}\n\n'
                          if current != previous else ': heartbeat\n\n')
                if not self._write(packet.encode()):
                    return
                self.wfile.flush()
                previous = current
        except (OSError, PermissionError, ValueError):
            # End stream; the next authenticated reconnect returns normal status.
            self.close_connection = True
        finally:
            LIVE_EVENTS.release(room_id)

    def do_GET(self) -> None:
        try:
            if (MANAGEMENT.path.parent / '.assignment-commit' / 'pending.json').exists():
                with ROOM_LOCK, MANAGEMENT_LOCK:
                    from .assignment_commit import recover
                    recover(sys.modules[__name__])
            parts = self._parts()
            query = parse_qs(urlparse(self.path).query)
            if parts == ["api", "manage", "events"]:
                rid = query.get("room_id", [""])[0]
                self._room_events(["api", "rooms", rid, "events"], management=True)
                return
            if len(parts) == 4 and parts[:2] == ["api", "rooms"] and parts[3] == "events":
                self._room_events(parts)
                return
            if parts == ["api", "display"]:
                with ROOM_LOCK, MANAGEMENT_LOCK:
                    from .assignment_commit import recover
                    recover(sys.modules[__name__])
                    data = MANAGEMENT.read()
                    account = MANAGEMENT.authenticate(data, self._access_token())
                    rid = query.get("room_id", [account.get("room_id") if account["role"] == "member" else data.get("room_id")])[0]
                    if not rid:
                        self._json(200, {"room_id": None})
                        return
                    from .world_api import resolve
                    room = resolve(sys.modules[__name__], rid, account, data)
                    from .display import snapshot as display_snapshot
                    self._json(200, display_snapshot(room, rid, query.get("month", [None])[0]))
                return
            if parts[:2] == ["api", "world"]:
                self._world_request("GET", parts, query, None)
                return
            if parts == ["api", "manage", "bootstrap"]:
                self._json(200, {"required": not bool(MANAGEMENT.read()["accounts"])})
            elif parts == ["api", "manage", "preseason"]:
                with ROOM_LOCK, MANAGEMENT_LOCK:
                    from .assignment_commit import recover
                    recover(sys.modules[__name__])
                    data = MANAGEMENT.read()
                    account = MANAGEMENT.authenticate(data, self._access_token())
                    rid = query.get("room_id", [account.get("room_id") if account["role"] == "member" else data["room_id"]])[0]
                    from .world_api import resolve, identity
                    room = resolve(sys.modules[__name__], rid, account, data)
                    _, actor = identity(room, rid, self._unit_account(account), data)
                    from .preseason import snapshot as preseason_snapshot
                    self._json(200, preseason_snapshot(room, actor, account["role"] in {"admin", "super_admin"}))
            elif parts == ["api", "manage", "overview"]:
                with ROOM_LOCK, MANAGEMENT_LOCK:
                    from .assignment_commit import recover
                    recover(sys.modules[__name__])
                    data = MANAGEMENT.read()
                    account = MANAGEMENT.authenticate(data, self._access_token())
                    room_id = query.get("room_id", [account.get("room_id") if account["role"] == "member" else data["room_id"]])[0]
                    if room_id:
                        from .world_api import resolve
                        try:
                            resolve(__import__(__name__, fromlist=["ROOMS"]), room_id, account, data)
                        except RoomRestoring as exc:
                            self._json(202, {"code": "room_restoring", "restoring": exc.status,
                                             "error": "正在恢复培训房间，请稍候。",
                                             "account": MANAGEMENT.public_account(account),
                                             "room_id": room_id}, retry_after=2)
                            return
                    room = self._room(["api", "rooms", room_id]) if room_id else None
                    room_info = None
                    if room:
                        room_info = {"id": room_id, "start_day": room.start_day.isoformat(),
                                     "trading_day": room.trading_day.isoformat(), "started": room.started,
                                     "finished": room.finished, "current_point": room.current_point,
                                     "physical_step": room.physical.step,
                                     "month_end": room.month_end.isoformat(),
                                     "training_end_day": room.training_end_day.isoformat(),
                                     "earliest_delivery": room.earliest_delivery.isoformat() if room.earliest_delivery else None,
                                     "participants": sum(1 for member in data["accounts"].values()
                                         if member["role"] == "member" and
                                         (member.get("room_assignments", {}).get(room_id, {}).get("seat_id")
                                          or (member.get("room_id") == room_id and member.get("seat_id")))),
                                     "subjects": len(room.seats), "rules_version": room.rules.version,
                                     "scenario": room.physical_options.get("scenario", "normal"), "npc_enabled": room.npc_enabled,
                                     "npc_mode": "enterprise" if room.physical_options.get("npc_policy") == "enterprise-reconstruction-v1" else "baseline",
                                     "npc_attention_protocol": room.physical_options.get("npc_attention_protocol"),
                                     "npc_execution_protocol": room.physical_options.get("npc_execution_protocol"),
                                     "physical_quantity_multiplier": room.roster_settings.get("physical_quantity_multiplier", 1),
                                     "clock": room.clock.snapshot(), "clock_cursor": room.clock_cursor(),
                                     "preseason": {"enabled": room.preseason["enabled"], "phase": room.preseason["phase"]}}
                    payload = {"account": MANAGEMENT.public_account(account), "room": room_info,
                               "seat": None, "room_session": None}
                    if account["role"] in {"admin", "super_admin"}:
                        if room:
                            room_token = MANAGEMENT.room_token(data, room_id, account["username"])
                            digest = token_hash(room_token)
                            if digest != room.host_digest and digest not in room.additional_host_digests:
                                room.additional_host_digests.add(digest)
                                save_room(room_id, room)
                            payload["room_session"] = {"id": room_id, "token": room_token, "host": True}
                        payload["members"] = [MANAGEMENT.public_account(item) for item in data["accounts"].values()
                                              if item["role"] == "member"]
                        if account["role"] == "super_admin":
                            payload["administrators"] = [MANAGEMENT.public_account(item)
                                for item in data["accounts"].values() if item["role"] in {"admin", "super_admin"}]
                        payload["seats"] = subject_catalog(room) if room else []
                    elif room:
                        from .world_api import identity
                        _, assigned_seat = identity(room, room_id, self._unit_account(account), data)
                        if assigned_seat:
                            seat = room.seats[assigned_seat]
                            payload["seat"] = {"id": seat.id, "name": seat.name,
                                               "kind": seat.kind, "side": seat.side}
                            room_token = MANAGEMENT.room_token(data, room_id, account["username"])
                            digest = token_hash(room_token)
                            from .enterprise_identity import owned_units, rotate_units
                            units = owned_units(room, room_id, account, room_token)
                            if any(room.seats[u].token_digest != digest for u in units):
                                _clock_candidate(room, room_id,
                                    lambda candidate: rotate_units(candidate, units, room_token),
                                    freeze_on_operation_error=False)
                            payload["units"] = [{"id": u, "name": room.seats[u].name,
                                                 **describe_subject(room.seats[u])} for u in units]
                            payload["active_unit"] = seat.id
                            payload["room_session"] = {"id": room_id, "token": room_token, "host": False}
                        elif account["mode"] == "self" and not room.started:
                            payload["seats"] = subject_catalog(room, available_only=True)
                    self._json(200, payload)
            elif parts in (["api", "manage", "rooms"], ["api", "manage", "decision-report"],
                           ["api", "manage", "decision-export"], ["api", "manage", "decision-archive"]):
                with ROOM_LOCK, MANAGEMENT_LOCK:
                    from .assignment_commit import recover
                    recover(sys.modules[__name__])
                    data = MANAGEMENT.read()
                    MANAGEMENT.authenticate(data, self._access_token(), admin=True)
                    if parts[-1] == "rooms":
                        rooms = []
                        for path in sorted(ROOM_DATA.glob("*.json")) if ROOM_DATA.exists() else []:
                            saved = json.loads(path.read_text(encoding="utf-8"))
                            rooms.append({"id": path.stem, "start_day": saved.get("start_day"),
                                          "rules_version": saved.get("rules", {}).get("version"),
                                          "current": path.stem == data.get("room_id")})
                    else:
                        room_id = query.get("room_id", [data.get("room_id")])[0]
                        if not room_id:
                            raise ValueError("尚无比赛记录")
                        room = self._room(["api", "rooms", room_id])
                        seat_id = query.get("seat_id", [None])[0]
                        if seat_id and seat_id not in room.seats:
                            raise ValueError("主体不存在")
                        snapshot = capture_training_export(room_id, room)
                # No encoding, compression, SQLite iteration or network I/O
                # occurs while either global business lock is retained.
                if parts[-1] == "rooms":
                    self._json(200, {"rooms": rooms})
                elif parts[-1] == "decision-archive":
                    with TemporaryFile() as archive:
                        write_training_archive(room_id, snapshot, archive)
                        size = archive.tell()
                        archive.seek(0)
                        self.send_response(200)
                        self.send_header("Content-Type", "application/zip")
                        self.send_header("Content-Disposition", f'attachment; filename="training-{room_id}.zip"')
                        self.send_header("Cache-Control", "no-store")
                        self.send_header("Content-Length", str(size))
                        self.end_headers()
                        while chunk := archive.read(1024 * 1024):
                            if not self._write(chunk):
                                break
                elif parts[-1] == "decision-export":
                    self._json(200, training_export(room_id, snapshot))
                else:
                    room = snapshot.room
                    summary = snapshot.summary()
                    from collections import deque
                    recent = deque((row for row in snapshot.decisions()
                                    if seat_id is None or row["seat_id"] == seat_id), maxlen=30)
                    self._json(200, {"room_id": room_id, "summary": summary,
                        "capture_boundary": snapshot.boundary,
                        "room": {"started": room.started, "finished": room.finished,
                                 "trading_day": room.trading_day.isoformat(),
                                 "rules_version": room.rules.version},
                        "subjects": subject_analysis(room, summary["by_seat"]),
                        "recent": list(reversed(recent))})
            elif parts == ["api", "spot-rules"]:
                requested = query.get("date", [date.today().isoformat()])[0]
                self._json(200, load_spot_rules_for_date(date.fromisoformat(requested)))
            elif parts == ["api", "meta"]:
                today = date.today()
                suggested = today if today.day <= 24 else (
                    date(today.year + (today.month == 12), today.month % 12 + 1, 1)
                )
                self._json(200, {
                    "default_start_day": suggested.isoformat(),
                    "default_month_preset": month_preset(suggested),
                    "monthly_presets": monthly_presets(),
                    "default_rules": asdict(load_rules_for_date(suggested)),
                    "default_spot_rules_version": load_spot_rules_for_date(suggested)["version"],
                    "bots": [asdict(bot) for bot in BOTS],
                    "production_profiles": {key: {"name": value["name"],
                                                   "zone": value["zone"],
                                                   "process": value["process"]}
                                            for key, value in profiles().items()},
                })
            elif len(parts) >= 3 and parts[0:2] == ["api", "matches"]:
                match = self._match(parts)
                if len(parts) == 3:
                    self._json(200, match.snapshot())
                elif len(parts) == 4 and parts[3] == "export":
                    self._json(200, match.export())
                else:
                    self._json(404, {"error": "not found"})
            elif len(parts) >= 3 and parts[0:2] == ["api", "rooms"]:
                with ROOM_LOCK:
                    room = self._room(parts)
                    token = self._access_token()
                    self._check_managed_room(parts[2], token)
                    if len(parts) == 3:
                        delivery_day = query.get("delivery_day", [None])[0]
                        self._json(200, room.snapshot(token, date.fromisoformat(delivery_day)
                                                       if delivery_day else None, unit_id=self._active_unit()))
                    elif len(parts) == 4 and parts[3] == "export":
                        self._json(200, room.export(token))
                    elif len(parts) == 4 and parts[3] == "auction":
                        from .auction import snapshot as auction_snapshot
                        is_host, seat_id = room.authenticate(token, self._active_unit(), require_unit=self.command == "POST")
                        day = query.get("delivery_day", [None])[0]
                        self._json(200, auction_snapshot(room, seat_id, is_host,
                                   date.fromisoformat(day) if day else None))
                    else:
                        self._json(404, {"error": "not found"})
            else:
                self._static(parts)
        except RoomRestoreBusy:
            self._json(503, {"code": "room_restore_busy",
                            "error": "当前恢复队列繁忙，请稍后重新检查。未执行交易操作。"}, retry_after=2)
        except RoomRestoring as exc:
            self._json(202, {"code": "room_restoring", "restoring": exc.status,
                            "error": "正在恢复培训房间，请稍候。"}, retry_after=2)
        except RoomRestoreFailed:
            self._json(503, {"code": "room_restore_failed",
                            "error": "培训房间恢复失败，请联系组织者检查服务记录。"})
        except PermissionError as exc:
            self._json(403, {"error": str(exc)})
        except DecisionEvidenceConflict:
            self._decision_conflict()
        except (ValueError, MarketError, KeyError, TypeError) as exc:
            self._json(400, {"error": str(exc)})
        except OSError:
            self._json(503, {"code": "assignment_recovery_pending", "error": "主体分配正在恢复，请稍后核查；请勿重复分配。"}, retry_after=2)

    def _admit_arrival(self, parts):
        room_id = None
        if len(parts) == 4 and parts[:2] == ["api", "rooms"]:
            room_id = parts[2]
        elif len(parts) == 5 and parts[:3] == ["api", "world", "rooms"]:
            room_id = parts[3]
        with ARRIVAL_GATE.lock:
            room = ROOMS.get(room_id)
            if room is None:
                return
            action = parts[-1]
            if parts[:2] == ["api", "rooms"]:
                allowed = {"start", "advance", "tick", "ai-round", "auction-clear", "clock-pause", "clock-resume", "clock-step", "clock-end-trading", "orders", "orders-batch", "cancel", "cancel-period", "production-plan", "generation-plan", "curtail", "auction-submit", "auction-cancel"}
                if action not in allowed:
                    return
                token = self._access_token()
                is_host, seat_id = room.authenticate(token, self._active_unit(), require_unit=self.command == "POST")
                self._check_managed_room(room_id, token)
                host_only = {"start", "advance", "tick", "ai-round", "auction-clear", "clock-pause", "clock-resume", "clock-step", "clock-end-trading"}
                if action in host_only and not is_host or action not in host_only and seat_id is None:
                    raise PermissionError("当前身份无权执行该操作")
            else:
                allowed = {"start", "advance", "ai-round", "clock-pause", "clock-resume", "clock-step", "clock-end-trading", "orders", "cancel", "plan"}
                if action not in allowed:
                    return
                data = MANAGEMENT.read()
                account = MANAGEMENT.authenticate(data, self._access_token())
                from .world_api import identity
                _, seat_id = identity(room, room_id, self._unit_account(account), data)
                if action in {"orders", "cancel", "plan"}:
                    if seat_id is None:raise PermissionError("请选择本人主体")
                elif account["role"] not in {"admin", "super_admin"}:
                    raise PermissionError("只有组织者可以控制时钟")
            ticket = ARRIVAL_GATE.admit(room_id,
                lambda now: capture_frame(room, now, ARRIVAL_RESERVED.get(room_id)))
        self._ingress_ticket = ticket
        ARRIVAL_REQUEST.set(ticket)
        ARRIVAL_GATE.wait_turn(ticket)

    def _release_arrival(self):
        ticket = getattr(self, "_ingress_ticket", None)
        ARRIVAL_GATE.release(ticket)
        self._ingress_ticket = None

    def do_POST(self) -> None:
        self._ingress_ticket = None
        context_token = ARRIVAL_REQUEST.set(None)
        try:
            if (MANAGEMENT.path.parent / '.assignment-commit' / 'pending.json').exists():
                with ROOM_LOCK, MANAGEMENT_LOCK:
                    from .assignment_commit import recover
                    recover(sys.modules[__name__])
            parts = self._parts()
            body = self._body()
            self._admit_arrival(parts)
            if parts[:2] == ["api", "world"]:
                self._world_request("POST", parts, parse_qs(urlparse(self.path).query), body)
                return
            if len(parts) == 3 and parts[:2] == ["api", "manage"]:
                self._manage_post(parts[2], body)
            elif parts == ["api", "monthly"]:
                self._json(200, simulate_month(body["month"], body.get("controls")))
            elif parts == ["api", "rooms"]:
                start_day = date.fromisoformat(body["start_day"])
                rules = load_rules_for_date(start_day)
                seed = strict_int(body.get("seed", 42))
                invite_code = token_hex(4).upper()
                host_token = token_urlsafe(32)
                room = TrainingRoom(rules, start_day, seed,
                                    token_hash(host_token), token_hash(invite_code),
                                    body.get("scenario_controls"),
                                    clock_options=body.get("clock", {"mode":"timed", "preparation_seconds":60, "auto_continue":True}),
                                    horizon_days=body.get("horizon_days"),
                                    training_end_day=date.fromisoformat(body["training_end_day"]) if body.get("training_end_day") else None,
                                    physical_options=body.get("physical_options"))
                room_id = uuid4().hex[:12]
                with ROOM_LOCK:
                    ROOMS[room_id] = room
                    save_room(room_id, room)
                self._json(201, {"id": room_id, "host_token": host_token,
                                 "invite_code": invite_code, **room.snapshot(host_token)})
            elif len(parts) >= 3 and parts[0:2] == ["api", "rooms"]:
                status, payload = self._room_post(parts, body)
                self._json(status, payload)
            elif parts == ["api", "matches"]:
                start_day = date.fromisoformat(body["start_day"])
                rules = load_rules_for_date(start_day)
                overrides = body.get("rule_overrides", {})
                if not isinstance(overrides, dict):
                    raise ValueError("rule_overrides must be an object")
                if overrides:
                    if not set(overrides) <= set(asdict(rules)) - {"version"}:
                        raise ValueError("unknown or protected rule override")
                    values = asdict(rules)
                    values.update(overrides)
                    digest = sha256(json.dumps(overrides, sort_keys=True).encode()).hexdigest()[:8]
                    values["version"] = rules.version + "+" + digest
                    rules = MarketRules.from_dict(values)
                seed = strict_int(body.get("seed", 42))
                role = body.get("human_role", "industrial_user")
                controls = body.get("scenario_controls", {})
                if not isinstance(controls, dict):
                    raise ValueError("scenario_controls must be an object")
                controls = preset_controls(start_day, controls)
                profile = body.get("production_profile", "polysilicon" if role == "industrial_user" else None)
                match = GameSession(rules, start_day, seed, role,
                                    scenario_controls=controls,
                                    production_profile=profile,
                                    telemetry_mode=body.get("telemetry_mode", "delayed"),
                                    network_enabled=True)
                match_id = uuid4().hex[:12]
                MATCHES[match_id] = match
                save_match(match_id, match)
                self._json(201, {"id": match_id, **match.snapshot()})
            else:
                match = self._match(parts)
                if len(parts) == 4 and parts[3] == "orders":
                    match.submit_human(
                        body["side"], date.fromisoformat(body["delivery_day"]),
                        strict_int(body["period"]), strict_number(body["price"]),
                        strict_number(body["quantity_mwh"]),
                    )
                    save_match(parts[2], match)
                    self._json(200, match.snapshot())
                elif len(parts) == 4 and parts[3] == "cancel":
                    match.cancel_human(strict_int(body["order_id"]))
                    save_match(parts[2], match)
                    self._json(200, match.snapshot())
                elif len(parts) == 4 and parts[3] == "ai-round":
                    placed = match.ai_round()
                    save_match(parts[2], match)
                    self._json(200, {"ai_orders_placed": placed, **match.snapshot()})
                elif len(parts) == 4 and parts[3] == "advance":
                    match.advance()
                    save_match(parts[2], match)
                    self._json(200, match.snapshot())
                elif len(parts) == 4 and parts[3] == "tick":
                    match.advance_tick()
                    save_match(parts[2], match)
                    self._json(200, match.snapshot())
                elif len(parts) == 4 and parts[3] == "production-plan":
                    match.set_production_plan(date.fromisoformat(body["delivery_day"]), body["mode"])
                    save_match(parts[2], match)
                    self._json(200, match.snapshot())
                elif len(parts) == 4 and parts[3] == "production-curtail":
                    match.curtail_production(strict_int(body["duration_points"]), strict_number(body["fraction"]))
                    save_match(parts[2], match)
                    self._json(200, match.snapshot())
                elif len(parts) == 4 and parts[3] == "price-response":
                    threshold = body.get("threshold")
                    match.set_price_response(None if threshold is None else float(threshold),
                                             strict_number(body.get("fraction", 0)))
                    save_match(parts[2], match)
                    self._json(200, match.snapshot())
                elif len(parts) == 4 and parts[3] == "statement-confirm":
                    match.confirm_statement()
                    save_match(parts[2], match)
                    self._json(200, match.snapshot())
                elif len(parts) == 4 and parts[3] == "statement-query":
                    match.query_statement(body["category"], body["note"])
                    save_match(parts[2], match)
                    self._json(200, match.snapshot())
                else:
                    self._json(404, {"error": "not found"})
        except RoomRestoreBusy:
            self._json(503, {"code": "room_restore_busy",
                            "error": "当前恢复队列繁忙，本次操作未执行。请稍后重新检查。"}, retry_after=2)
        except RoomRestoring as exc:
            self._json(503, {"code": "room_restoring", "restoring": exc.status,
                            "error": "培训房间正在恢复，本次操作未执行。请等待恢复完成后再操作。"}, retry_after=2)
        except RoomRestoreFailed:
            self._json(503, {"code": "room_restore_failed",
                            "error": "培训房间恢复失败，本次操作未执行。请联系组织者检查服务记录。"})
        except PermissionError as exc:
            self._json(403, {"error": str(exc)})
        except ProgressCursorChanged:
            self._json(409, {"code": "progress_cursor_changed",
                            "error": "房间已离开本次推进的原状态，本次未重复执行。请核对当前日期和时点。"})
        except DecisionEvidenceConflict:
            self._decision_conflict()
        except (ValueError, MarketError, KeyError, TypeError, OverflowError) as exc:
            self._json(400, {"error": str(exc)})
        except RoomCommitError as exc:
            print(f"room commit failed: {type(exc.__cause__).__name__}", flush=True)
            self._json(503, {"code": "clock_commit_failed",
                            "error": "仿真推进未能保存，时钟已暂停，请检查状态后再继续。"})
        except OSError as exc:
            print(f"room persistence failed: {type(exc).__name__}", flush=True)
            self._json(503, {"code": "persistence_failed",
                            "error": "本次保存未完成，请刷新核对状态后再继续。"})
        except Exception as exc:
            print(f"room request failed: {type(exc).__name__}", flush=True)
            self._json(500, {"code": "clock_step_failed",
                            "error": "仿真推进失败，时钟已暂停，请检查状态。"})
        finally:
            self._release_arrival()
            ARRIVAL_REQUEST.reset(context_token)


    def _room_post(self, parts, body):
        with ROOM_LOCK:
            room = self._room(parts, body)
            room_id = parts[2]
            if len(parts) != 4:
                return 404, {"error": "not found"}
            action = parts[3]
            if action == "lobby":
                return 200, deepcopy(room.lobby(body["invite_code"]))
            if action == "join":
                if room.managed:
                    raise PermissionError("managed rooms require account assignment")
                seat_token = token_urlsafe(32)
                room.join(body["invite_code"], body["seat_id"], body["name"],
                          token_hash(seat_token), body.get("telemetry_mode", "delayed"))
                room.trace(body["seat_id"], "human", "seat_assignment",
                           {"trading_day": room.trading_day.isoformat(), "point": room.current_point,
                            "market_event_index": len(room.market.events)},
                           {"action": "join", "seat_id": body["seat_id"]},
                           {"accepted": True})
                save_room(room_id, room)
                return 201, deepcopy({"seat_token": seat_token, **room.snapshot(seat_token)})
            token = self._access_token()
            is_host, seat_id = room.authenticate(token, self._active_unit(), require_unit=self.command == "POST")
            self._check_managed_room(room_id, token)
            if action == "receipt-status":
                if seat_id is None:
                    raise PermissionError("an assigned participant seat is required")
                return 200, {"request_receipt": request_receipts.status(room, seat_id, body.get("request_id"))}
            host_actions = {"start", "advance", "tick", "ai-round", "auction-clear",
                            "clock-pause", "clock-resume", "clock-step", "clock-end-trading"}
            seat_actions = {"orders", "orders-batch", "cancel", "cancel-period", "production-plan", "generation-plan", "curtail", "auction-submit", "auction-cancel"}
            if action not in host_actions | seat_actions:
                return 404, {"error": "not found"}
            if action in host_actions and not is_host:
                raise PermissionError("only the organizer controls the room clock")
            if action in seat_actions and seat_id is None:
                raise PermissionError("an assigned participant seat is required")
            request_identity = request_receipts.identity("arena", action, body)
            prior_receipt = request_receipts.lookup(room, seat_id, request_identity)
            if prior_receipt is not None:
                return 200, deepcopy({**room.snapshot(token, unit_id=self._active_unit()), "request_receipt": prior_receipt,
                                      "request_replayed": True})
            validate_trade_admission(room, action)
            _drain_room_clock(room_id, room)
            if action in {"advance", "tick", "clock-step", "clock-end-trading"}:
                check_progress_cursor(room, body)
            elif action == "start" and "expected_cursor" in body:
                check_progress_cursor(room, body)
            def host_response():
                if is_host and body.get("response_view") == "cursor":
                    # Management only consumes these fields. Full original
                    # bills remain available through their existing queries.
                    return {"clock": room.clock.snapshot(), "clock_cursor": room.clock_cursor()}
                return deepcopy(room.snapshot(token, unit_id=self._active_unit()))
            if room.clock.error and action != "clock-pause":
                raise ValueError("clock stopped after an error; inspect the saved room")
            if action in {"tick", "advance", "ai-round"} and room.clock.running:
                raise ValueError("pause the timed clock before manual progression")
            if action in seat_actions | {"auction-clear"} and not room.clock_can_trade():
                raise ValueError("the trading window is closed")
            if action == "ai-round" and not room.clock_can_trade():
                raise ValueError("the trading window is closed")
            if action == "start" and not room.started:
                observation = {"trading_day": room.trading_day.isoformat(),
                               "point": room.current_point,
                               "market_event_index": len(room.market.events),
                               "rules_version": room.rules.version}
                _start_room_clock(room, room_id, observation)
                return 200, deepcopy(room.snapshot(token, unit_id=self._active_unit()))
            if action == "clock-pause":
                _change_room_clock(room, room_id, "pause")
                return 200, deepcopy(room.snapshot(token, unit_id=self._active_unit()))
            if action == "clock-resume":
                _change_room_clock(room, room_id, "resume")
                return 200, deepcopy(room.snapshot(token, unit_id=self._active_unit()))
            if action == "clock-step":
                if room.clock.running:
                    raise ValueError("pause the timed clock before stepping")
                _advance_clock_once(room, room_id)
                return 200, host_response()
            if action == "clock-end-trading":
                _end_clock_trading(room, room_id)
                return 200, host_response()
            target_day = None
            target_period = None
            if seat_id and action == "cancel":
                order = room.market.orders.get(body.get("order_id"))
                if order:
                    target_day, target_period = order.delivery_day, order.period
            elif seat_id and isinstance(body.get("delivery_day"), str):
                try:
                    parsed = date.fromisoformat(body["delivery_day"])
                    if room.trading_day <= parsed <= room.month_end:
                        target_day = parsed
                    if action == "orders" and isinstance(body.get("period"), int) and 0 <= body["period"] < room.rules.periods_per_day:
                        target_period = body["period"]
                except ValueError:
                    pass
            observation = (room.decision_observation(seat_id, target_day, target_period)
                           if seat_id else {"trading_day": room.trading_day.isoformat(),
                               "point": room.current_point, "market_event_index": len(room.market.events),
                               "rules_version": room.rules.version})
            if seat_id:
                observation = room.client_observation(seat_id, body.get("observation_version"), observation)
            if arrival_metadata() is not None:
                observation["server_arrival"] = arrival_metadata()
            intent = {"action": action, **{key: body[key] for key in (
                "side", "delivery_day", "period", "price", "quantity_mwh", "order_id",
                "mode", "available_fraction", "duration_points", "fraction", "orders", "order_ids") if key in body}}
            prior_events = len(room.market.events)
            result_order = None
            committed_receipt = None
            def mutate(candidate):
                nonlocal committed_receipt
                nonlocal result_order
                if action == "start":
                    candidate.start()
                elif action == "advance":
                    candidate.advance_day()
                    candidate.clock.reset_interval()
                elif action == "tick":
                    candidate.advance_tick()
                    candidate.clock.reset_interval()
                elif action == "ai-round":
                    candidate.ai_round()
                elif action == "orders":
                    result_order = candidate.submit(seat_id, body["side"], date.fromisoformat(body["delivery_day"]),
                                                    strict_int(body["period"]), strict_number(body["price"]),
                                                    strict_number(body["quantity_mwh"]))
                elif action == "orders-batch":
                    candidate.submit_batch(seat_id, body["orders"])
                elif action == "auction-submit":
                    candidate.auction_submit(seat_id, body["orders"])
                elif action == "auction-cancel":
                    candidate.auction_cancel(seat_id, body["order_ids"])
                elif action == "auction-clear":
                    candidate.auction_clear(date.fromisoformat(body["delivery_day"]))
                elif action == "cancel-period":
                    candidate.cancel_period(seat_id, body["order_ids"])
                elif action == "cancel":
                    candidate.cancel(seat_id, strict_int(body["order_id"]))
                elif action == "production-plan":
                    candidate.set_production_plan(seat_id, date.fromisoformat(body["delivery_day"]), body["mode"])
                elif action == "generation-plan":
                    candidate.set_generation_plan(seat_id, date.fromisoformat(body["delivery_day"]),
                                                  strict_number(body["available_fraction"]))
                else:
                    candidate.curtail(seat_id, strict_int(body["duration_points"]), strict_number(body["fraction"]))
                committed_receipt = request_receipts.record(candidate, seat_id, request_identity,
                    action, prior_events, arrival_metadata())
                candidate.trace(seat_id, "organizer" if is_host else "human", action,
                                observation, intent,
                                {"accepted": True, "order_id": result_order["id"] if result_order else None,
                                 "market_event_index_after": len(candidate.market.events),
                                 "new_market_events": len(candidate.market.events) - prior_events})
            try:
                # The original fusion terminal shares the same commit
                # boundary as the world workspaces. Failed persistence
                # must not publish an order, action charge or clock step.
                _clock_candidate(room, room_id, mutate, freeze_on_operation_error=False)
            except (ValueError, MarketError, KeyError, TypeError, OverflowError) as error:
                room.trace(seat_id, "organizer" if is_host else "human", action,
                           observation, intent, {"accepted": False, "reason_code": str(error)})
                save_room(room_id, room)
                raise
            if action.startswith("auction-"):
                from .auction import snapshot as auction_snapshot
                return 200, deepcopy({**room.snapshot(token, unit_id=self._active_unit()),
                       "auction": auction_snapshot(room, seat_id, is_host)})
            else:
                payload = host_response()
                if committed_receipt is not None:
                    payload["request_receipt"] = committed_receipt
                    payload["request_replayed"] = False
                return 200, payload

    def _manage_post(self, action: str, body: dict) -> None:
        # Account entry must stay available while a room computes its next day.
        # All read/modify/write account transactions use their own short lock.
        if action in {"bootstrap", "login", "logout"}:
            with MANAGEMENT_LOCK:
                self._account_post(action, body)
            return
        with ROOM_LOCK, MANAGEMENT_LOCK:
            from .assignment_commit import recover
            recover(sys.modules[__name__])
            data = MANAGEMENT.read()
            token = self._access_token()
            account = MANAGEMENT.authenticate(data, token)
            if action in {"administrator", "account-password", "account-status"}:
                if account["role"] != "super_admin":
                    raise PermissionError("仅超级管理员可管理管理员账号")
                if action == "administrator":
                    created = MANAGEMENT.create_account(data, body.get("username"), body.get("password"),
                                                        body.get("name"), "admin")
                    self._json(201, {"administrator": MANAGEMENT.public_account(created)})
                    return
                target = data["accounts"].get(body.get("username"))
                if target is None:
                    raise ValueError("账号不存在")
                if target["username"] == account["username"] and action == "account-status":
                    raise ValueError("不能停用当前登录账号")
                if action == "account-password":
                    MANAGEMENT.reset_password(data, target, body.get("password"))
                else:
                    if not isinstance(body.get("enabled"), bool):
                        raise ValueError("账号状态无效")
                    if target["role"] == "super_admin" and not body["enabled"]:
                        raise ValueError("不能停用超级管理员")
                    target["enabled"] = body["enabled"]
                    if not target["enabled"]:
                        MANAGEMENT.revoke_sessions(data, target["username"])
                    MANAGEMENT.save(data)
                self._json(200, {"account": MANAGEMENT.public_account(target)})
                return
            if action == "member":
                MANAGEMENT.authenticate(data, token, admin=True)
                member = MANAGEMENT.create_account(data, body.get("username"), body.get("password"),
                                                   body.get("name"), "member", body.get("mode", "assigned"))
                if data["room_id"]:
                    member["room_id"] = data["room_id"]
                    MANAGEMENT.save(data)
                self._json(201, {"member": MANAGEMENT.public_account(member)})
                return
            if action == "members-bulk":
                MANAGEMENT.authenticate(data, token, admin=True)
                created = MANAGEMENT.create_members_bulk(
                    data, body.get("prefix"), body.get("start"), body.get("count"),
                    body.get("name_prefix"), body.get("mode", "assigned"))
                self._json(201, {"created": created, "count": len(created)})
                return
            if action == "annotate-decision":
                MANAGEMENT.authenticate(data, token, admin=True)
                room_id = body.get("room_id") or data.get("room_id")
                if not isinstance(room_id, str):
                    raise ValueError("请选择比赛")
                self._room(["api", "rooms", room_id])
                annotation_id = decision_store().annotate(
                    room_id, body.get("decision_id"), body.get("label_key"),
                    body.get("label_value"), account["username"],
                    body.get("rationale", ""), body.get("confidence"),
                    body.get("supersedes_id"))
                self._json(201, {"id": annotation_id})
                return
            if action == "room":
                MANAGEMENT.authenticate(data, token, admin=True)
                if data["room_id"]:
                    old = self._room(["api", "rooms", data["room_id"]])
                    if not old.finished:
                        raise ValueError("当前比赛尚未结束")
                start_day = date.fromisoformat(body["start_day"])
                rules = load_rules_for_date(start_day)
                end = date.fromisoformat(body["training_end_day"]) if body.get("training_end_day") else None
                if end is not None and end < start_day + timedelta(days=rules.earliest_delivery_offset_days):
                    raise ValueError("最后训练交割日不得早于首个D+2交割日")
                if body.get("horizon_days") == 1 and end is None and rules.trading_weekdays_only and start_day.weekday() >= 5:
                    raise ValueError("单交割日训练的起始交易日不能是休市日")
                options = body.get("physical_options", {})
                if not isinstance(options, dict) or set(options) - {"scenario", "npc_enabled", "preseason_auction", "retail_contract", "weather_forecast_protocol", "data_center_cooling", "npc_forecast_evidence"}:
                    raise ValueError("合成情景设置无效")
                from .world_api import SCENARIOS
                if not isinstance(options.get("scenario", "normal"), str) or options.get("scenario", "normal") not in SCENARIOS:
                    raise ValueError("未知合成情景")
                if type(options.get("npc_enabled", True)) is not bool:
                    raise ValueError("NPC开关须为布尔值")
                npc_mode = body.get("npc_mode", "baseline")
                if npc_mode not in ("baseline", "enterprise"):
                    raise ValueError("未知NPC策略模式")
                quantity_multiplier = body.get("physical_quantity_multiplier", 1)
                if type(quantity_multiplier) not in (int, float) or quantity_multiplier not in (1, 30):
                    raise ValueError("仿真电量规模须为1或30")
                options = dict(options)
                options["synthetic_mixed_generation"] = True
                if npc_mode == "enterprise":
                    if not options.get("npc_enabled", True):
                        raise ValueError("企业计划策略不能同时关闭NPC")
                    options.update(npc_policy="enterprise-reconstruction-v1",
                                   npc_arrivals=True, npc_production_plans=True,
                                   npc_execution_protocol="visible-book-v1")
                elif options.get("npc_enabled", True):
                    options["npc_attention_protocol"] = "staggered-baseline-v1"
                seed = strict_int(body.get("seed", 42))
                room_id = uuid4().hex[:12]
                host_token = MANAGEMENT.room_token(data, room_id, account["username"])
                room = TrainingRoom(load_rules_for_date(start_day), start_day, seed,
                                    token_hash(host_token), token_hash(token_urlsafe(24)),
                                    clock_options=body.get("clock", {"mode":"timed", "preparation_seconds":60, "auto_continue":True}),
                                    horizon_days=body.get("horizon_days"),
                                    training_end_day=date.fromisoformat(body["training_end_day"]) if body.get("training_end_day") else None,
                                    physical_options=options,
                                    roster_settings={"physical_quantity_multiplier": quantity_multiplier})
                room.managed = True
                ROOMS[room_id] = room
                save_room(room_id, room)
                data["room_id"] = room_id
                for member in data["accounts"].values():
                    if member["role"] == "member":
                        if member.get("room_id") and member.get("seat_id"):
                            from .enterprise_identity import record_assignment
                            record_assignment(member, member["room_id"])
                        member["room_id"] = room_id
                        member["seat_id"] = None
                        member.pop("portfolio_id", None)
                MANAGEMENT.save(data)
                self._json(201, {"room": {"id": room_id, "start_day": start_day.isoformat(),
                                          "started": False}, "room_session":
                                          {"id": room_id, "token": host_token, "host": True}})
                return
            if not data["room_id"]:
                raise ValueError("请先创建培训房间")
            room_id = data["room_id"]
            if action in {"assign", "claim", "assign-bulk"} and body.get("room_id", room_id) != room_id:
                raise ValueError("当前房间已切换，请刷新确认比赛后重新选择主体")
            if action == "claim" and account.get("room_id") != room_id:
                raise PermissionError("此账号不属于当前房间，请联系组织者确认比赛")
            room = self._room(["api", "rooms", room_id])
            if action == "start":
                MANAGEMENT.authenticate(data, token, admin=True)
                if body.get("room_id", room_id) != room_id:
                    raise ProgressCursorChanged()
                if "expected_cursor" in body:
                    check_progress_cursor(room, body)
                observation = {"trading_day": room.trading_day.isoformat(),
                               "point": room.current_point, "market_event_index": len(room.market.events),
                               "rules_version": room.rules.version}
                if not room.started:
                    _start_room_clock(room, room_id, observation)
                else:
                    room.start()
                self._json(200, {"started": True})
                return
            if action in {"preseason-open", "preseason-submit", "preseason-clear"}:
                if body.get("room_id") != room_id:
                    raise ValueError("房间已变化，请刷新后确认")
                from .preseason import open_bidding, submit as submit_preseason, close_bidding, snapshot as preseason_snapshot
                from .world_api import identity
                _, actor = identity(room, room_id, self._unit_account(account), data)
                if action != "preseason-submit":
                    MANAGEMENT.authenticate(data, token, admin=True)
                elif actor is None:
                    raise PermissionError("请使用本场已分配主体的成员账号申报")
                def operation(candidate):
                    if action == "preseason-open":open_bidding(candidate)
                    elif action == "preseason-clear":close_bidding(candidate)
                    else:submit_preseason(candidate, actor, body.get("rows"), body.get("request_id"), body.get("expected_revision"))
                _clock_candidate(room, room_id, operation, freeze_on_operation_error=False, freeze_on_save_error=False)
                self._json(200, preseason_snapshot(room, actor, account["role"] in {"admin", "super_admin"}))
                return
            if action == "permission":
                MANAGEMENT.authenticate(data, token, admin=True)
                member = data["accounts"].get(body.get("username"))
                if not member or member["role"] != "member":
                    raise ValueError("成员不存在")
                if member["seat_id"]:
                    raise ValueError("已认领主体的权限不能修改")
                if body.get("mode") not in {"self", "assigned"}:
                    raise ValueError("未知主体选择权限")
                member["mode"] = body["mode"]
                MANAGEMENT.save(data)
                self._json(200, {"member": MANAGEMENT.public_account(member)})
                return
            if action in {"assign", "claim", "assign-bulk"}:
                data = deepcopy(data)
                account = data["accounts"][account["username"]]
                room = deepcopy(room)
            if action == "assign-bulk":
                MANAGEMENT.authenticate(data, token, admin=True)
                assignments = body.get("assignments")
                if not isinstance(assignments, list) or not 1 <= len(assignments) <= 100:
                    raise ValueError("每批须选择 1–100 个成员")
                if room.started:
                    raise ValueError("比赛已开始，不能分配主体")
                prepared = []
                seen_members, seen_seats = set(), set()
                for item in assignments:
                    if not isinstance(item, dict):
                        raise ValueError("分配清单格式错误")
                    username, seat_id = item.get("username"), item.get("seat_id")
                    if not isinstance(username, str) or not isinstance(seat_id, str):
                        raise ValueError("成员账号和主体编号不能为空")
                    member = data["accounts"].get(username)
                    subject = next((row for row in subject_catalog(room) if row["id"] == seat_id), None)
                    units = set(subject["unit_ids"]) if subject else set()
                    if username in seen_members or units & seen_seats:
                        raise ValueError("分配清单中有重复成员或主体")
                    if not member or member["role"] != "member" or member["seat_id"]:
                        raise ValueError(f"成员不可分配：{username}")
                    if not subject or not subject["available"]:
                        raise ValueError(f"主体不可分配：{seat_id}")
                    seen_members.add(username)
                    seen_seats.update(units)
                    prepared.append((member, seat_id))
                for member, seat_id in prepared:
                    seat_token = MANAGEMENT.room_token(data, room_id, member["username"])
                    seat_id = assign_company(room, member, seat_id, token_hash(seat_token))
                    room.trace(seat_id, "organizer", "seat_assignment",
                               {"trading_day": room.trading_day.isoformat(), "point": room.current_point,
                                "market_event_index": len(room.market.events)},
                               {"action": "assign", "seat_id": seat_id}, {"accepted": True})
                    member["seat_id"] = seat_id
                    member["room_id"] = room_id
                    from .enterprise_identity import record_assignment
                    record_assignment(member, room_id)
                from .assignment_commit import commit
                commit(sys.modules[__name__], room_id, room, data)
                self._json(200, {"count": len(prepared), "members": [
                    MANAGEMENT.public_account(member) for member, _ in prepared]})
                return
            if action in {"assign", "claim"}:
                if action == "assign":
                    MANAGEMENT.authenticate(data, token, admin=True)
                    member = data["accounts"].get(body.get("username"))
                    if not member or member["role"] != "member":
                        raise ValueError("成员不存在")
                else:
                    member = account
                    if member["role"] != "member" or member["mode"] != "self":
                        raise PermissionError("此账号没有自选主体权限")
                if member["seat_id"]:
                    raise ValueError("成员已有主体")
                seat_id = (allocate_subject(room, body["criteria"], member["username"])
                           if "criteria" in body else body["seat_id"])
                seat_token = MANAGEMENT.room_token(data, room_id, member["username"])
                seat_id = assign_company(room, member, seat_id, token_hash(seat_token))
                room.trace(seat_id, "organizer" if action == "assign" else "human",
                           "seat_assignment",
                           {"trading_day": room.trading_day.isoformat(), "point": room.current_point,
                            "market_event_index": len(room.market.events)},
                           {"action": action, "seat_id": seat_id}, {"accepted": True})
                member["seat_id"] = seat_id
                member["room_id"] = room_id
                from .enterprise_identity import record_assignment
                record_assignment(member, room_id)
                from .assignment_commit import commit
                commit(sys.modules[__name__], room_id, room, data)
                self._json(200, {"member": MANAGEMENT.public_account(member),
                                 "seat": {"id": seat_id, "name": room.seats[seat_id].name},
                                 "room_session": {"id": room_id, "token": seat_token, "host": False}})
                return
            self._json(404, {"error": "not found"})

    def _account_post(self, action: str, body: dict) -> None:
        data = MANAGEMENT.read()
        if action == "bootstrap":
            if data["accounts"]:
                raise PermissionError("管理员已创建")
            account = MANAGEMENT.create_account(data, body.get("username"), body.get("password"),
                                                body.get("name", "超级管理员"), "super_admin")
            token, _ = MANAGEMENT.login(data, account["username"], body["password"])
            self._json(201, {"token": token, "account": MANAGEMENT.public_account(account)})
            return
        if action == "login":
            token, account = MANAGEMENT.login(data, body.get("username"), body.get("password"))
            self._json(200, {"token": token, "account": MANAGEMENT.public_account(account)})
            return
        token = self._access_token()
        account = MANAGEMENT.authenticate(data, token)
        if action == "logout":
            data["sessions"].pop(sha256(token.encode()).hexdigest(), None)
            MANAGEMENT.save(data)
            self._json(200, {"ok": True})
            return

    def _decision_conflict(self):
        self._json(503, {"code": "decision_evidence_conflict",
            "error": "审计索引与已保存原件冲突，请联系组织者；操作结果须用原请求标识核对，勿重新提交。"})

    def _world_request(self, method: str, parts: list[str], query: dict, body: dict | None) -> None:
        # All page projections address the original room repository and lock.
        with MANAGEMENT_LOCK:
            data = MANAGEMENT.read()
            account = MANAGEMENT.public_account(
                MANAGEMENT.authenticate(data, self._access_token()))
        try:
            from .world_api import handle_request
            status, payload = handle_request(method, parts, query, body, self._unit_account(account),
                                             server_module=sys.modules[__name__])
        except PermissionError as exc:
            self._json(403, {"error": str(exc)})
            return
        except FileNotFoundError as exc:
            self._json(404, {"error": str(exc)})
            return
        except ModuleNotFoundError:
            self._json(503, {"error": "虚拟青海需要现有可选物理求解依赖，请联系组织者配置。",
                             "code": "world_unavailable"})
            return
        except DecisionEvidenceConflict:
            self._decision_conflict()
            return
        except (RuntimeError, OSError) as exc:
            print(f"world request failed: {type(exc).__name__}", flush=True)
            self._json(503, {"error": "本次物理计算或保存未完成，请刷新核对状态。请勿重复提交。",
                             "code": "world_unavailable"})
            return
        self._json(status, payload)

    def _static(self, parts: list[str]) -> None:
        if parts == ["world", "trade"]:
            from urllib.parse import urlencode
            query = parse_qs(urlparse(self.path).query)
            kept = {k: query[k][0] for k in ("room", "hour", "delivery_day") if query.get(k)}
            self.send_response(302)
            self.send_header("Location", "/room" + ("?" + urlencode(kept) if kept else ""))
            self.end_headers()
            return
        files = {
            ("static", "unit-context.js"): ("unit-context.js", "text/javascript; charset=utf-8"),
            ("favicon.ico",): ("favicon.svg", "image/svg+xml"),
            ("static", "favicon.svg"): ("favicon.svg", "image/svg+xml"),
            (): (self.home_page, "text/html; charset=utf-8"),
            ("room",): ("room.html", "text/html; charset=utf-8"),
            ("display",): ("display.html", "text/html; charset=utf-8"),
            ("static", "display.css"): ("display.css", "text/css; charset=utf-8"),
            ("static", "display.js"): ("display.js", "text/javascript; charset=utf-8"),
            ("manage",): ("manage.html", "text/html; charset=utf-8"),
            ("preseason",): ("preseason.html", "text/html; charset=utf-8"),
            ("static", "preseason.js"): ("preseason.js", "text/javascript; charset=utf-8"),
            ("static", "preseason.css"): ("preseason.css", "text/css; charset=utf-8"),
            ("static", "preseason-workbook.js"): ("preseason-workbook.js", "text/javascript; charset=utf-8"),
            ("login",): ("login.html", "text/html; charset=utf-8"),
            ("world",): ("world.html", "text/html; charset=utf-8"),
            ("world", "trade"): ("world-trade.html", "text/html; charset=utf-8"),
            ("enterprise",): ("world-enterprise.html", "text/html; charset=utf-8"),
            ("manage", "world"): ("world-organizer.html", "text/html; charset=utf-8"),
            ("static", "world.css"): ("world.css", "text/css; charset=utf-8"),
            ("static", "world.js"): ("world.js", "text/javascript; charset=utf-8"),
            ("static", "login.css"): ("login.css", "text/css; charset=utf-8"),
            ("static", "login.js"): ("login.js", "text/javascript; charset=utf-8"),
            ("static", "login-resource-bg.png"): ("login-resource-bg.png", "image/png"),
            ("static", "app.css"): ("app.css", "text/css; charset=utf-8"),
            ("static", "enterprise.css"): ("enterprise.css", "text/css; charset=utf-8"),
            ("static", "simulation.css"): ("simulation.css", "text/css; charset=utf-8"),
            ("static", "app.js"): ("app.js", "text/javascript; charset=utf-8"),
            ("static", "simulation.js"): ("simulation.js", "text/javascript; charset=utf-8"),
            ("static", "simulation-v2.js"): ("simulation-v2.js", "text/javascript; charset=utf-8"),
            ("static", "room.css"): ("room.css", "text/css; charset=utf-8"),
            ("static", "room-business.css"): ("room-business.css", "text/css; charset=utf-8"),
            ("static", "room-live.js"): ("room-live.js", "text/javascript; charset=utf-8"),
            ("static", "room.js"): ("room.js", "text/javascript; charset=utf-8"),
            ("static", "room-pages.js"): ("room-pages.js", "text/javascript; charset=utf-8"),
            ("static", "manage.css"): ("manage.css", "text/css; charset=utf-8"),
            ("static", "common-shell.css"): ("common-shell.css", "text/css; charset=utf-8"),
            ("static", "source-fidelity.css"): ("source-fidelity.css", "text/css; charset=utf-8"),
            ("static", "reference-components.css"): ("reference-components.css", "text/css; charset=utf-8"),
            ("static", "room-reference.css"): ("room-reference.css", "text/css; charset=utf-8"),
            ("static", "manage-bulk.css"): ("manage-bulk.css", "text/css; charset=utf-8"),
            ("static", "manage.js"): ("manage.js", "text/javascript; charset=utf-8"),
            ("static", "training-setup.js"): ("training-setup.js", "text/javascript; charset=utf-8"),
            ("static", "room-recovery.js"): ("room-recovery.js", "text/javascript; charset=utf-8"),
            ("static", "training-operation.js"): ("training-operation.js", "text/javascript; charset=utf-8"),
            ("static", "training-status.js"): ("training-status.js", "text/javascript; charset=utf-8"),
            ("static", "training-status.css"): ("training-status.css", "text/css; charset=utf-8"),
        }
        entry = files.get(tuple(parts))
        if entry is None:
            self._json(404, {"error": "not found"})
            return
        name, content_type = entry
        data = (STATIC / name).read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self._write(data)


def main() -> None:
    global DATA, ROOM_DATA, MANAGEMENT
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--home", choices=("solo", "room"), default="solo",
                        help="landing page for this deployment")
    parser.add_argument("--data-dir", type=Path, default=ROOT / "data")
    args = parser.parse_args()
    DATA = args.data_dir / "matches"
    ROOM_DATA = args.data_dir / "rooms"
    MANAGEMENT = Management(args.data_dir / "management.json")
    ArenaHandler.home_page = "room.html" if args.home == "room" else "index.html"
    with StateDirectoryLock(args.data_dir):
        server = ArenaHTTPServer((args.host, args.port), ArenaHandler)
        start_clock_scheduler(args.data_dir)
        print(f"Elec Trade Arena: http://{args.host}:{args.port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            CLOCK_STOP.set()
            if CLOCK_THREAD is not None:
                CLOCK_THREAD.join(timeout=2)
            server.server_close()



if __name__ == "__main__":
    # Keep one canonical live module even under python -m or runpy wrappers.
    # Transaction recovery and world routes must share its state and locks.
    from arena.server import main as canonical_main
    canonical_main()
