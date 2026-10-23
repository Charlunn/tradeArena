"""Durable decision evidence and append-only expert annotations for training rooms.

The replayable room file remains the source of market truth. This SQLite index
stores pre-action observations, attempted actions and immediate outcomes. It
never stores account credentials, raw browser input, or claimed human intent.
"""

from datetime import datetime, timezone
from contextlib import contextmanager
from copy import deepcopy
from hashlib import sha256
import json
from math import isfinite
from pathlib import Path
import sqlite3


class DecisionEvidenceConflict(RuntimeError):
    """Derived index differs from a committed original; never an intent denial."""
from uuid import uuid4


SCHEMA_VERSION = 1
TAXONOMY_VERSION = "decision-review-1"
REVIEW_PROJECTION_VERSION = "member-review-1"
LABELS = {
    "strategy_intent": {"hedge", "rebalance", "liquidity", "speculate", "unknown"},
    "decision_quality": {"sound", "questionable", "poor", "uncertain"},
    "market_regime": {"scarce", "balanced", "surplus", "uncertain"},
    "anomaly": {"yes", "no", "uncertain"},
}


def safe_evidence(value):
    """Preserve malformed historical evidence as tagged data, never JSON NaN/Inf."""
    if isinstance(value, float) and not isfinite(value):
        return {"invalid_number": str(value)}
    if isinstance(value, dict):
        return {key: safe_evidence(item) for key, item in value.items()}
    if isinstance(value, list):
        return [safe_evidence(item) for item in value]
    return value


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def new_record(room_id: str, seat_id: str | None, controller: str, kind: str,
               observation: dict, intent: dict, outcome: dict, policy: dict | None = None) -> dict:
    return {"id": uuid4().hex, "schema_version": SCHEMA_VERSION,
            "room_id": room_id, "seat_id": seat_id, "controller": controller,
            "kind": kind, "recorded_at": utc_now(),
            "trading_day": observation.get("trading_day"), "point": observation.get("point"),
            "market_event_index": observation.get("market_event_index"),
            "observation": safe_evidence(observation), "intent": safe_evidence(intent), "outcome": safe_evidence(outcome),
            "policy": safe_evidence(policy or {})}


class DecisionStore:
    def __init__(self, path: Path, *, timeout: float = 30):
        self.path = path
        self.timeout = timeout

    @contextmanager
    def _connect(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(self.path, timeout=self.timeout)
        try:
            connection.row_factory = sqlite3.Row
            connection.execute("PRAGMA foreign_keys=ON")
            connection.execute("""CREATE TABLE IF NOT EXISTS decisions (
                id TEXT PRIMARY KEY, room_id TEXT NOT NULL, schema_version INTEGER NOT NULL,
                seat_id TEXT, controller TEXT NOT NULL, kind TEXT NOT NULL,
                recorded_at TEXT NOT NULL, trading_day TEXT, point INTEGER,
                market_event_index INTEGER, observation_json TEXT NOT NULL,
                intent_json TEXT NOT NULL, outcome_json TEXT NOT NULL, policy_json TEXT NOT NULL)""")
            connection.execute("CREATE INDEX IF NOT EXISTS decisions_room_seat ON decisions(room_id, seat_id, recorded_at)")
            connection.execute("""CREATE TABLE IF NOT EXISTS annotations (
                id INTEGER PRIMARY KEY AUTOINCREMENT, decision_id TEXT NOT NULL REFERENCES decisions(id),
                room_id TEXT NOT NULL, taxonomy_version TEXT NOT NULL, label_key TEXT NOT NULL,
                label_value TEXT NOT NULL, source TEXT NOT NULL, annotator_id TEXT NOT NULL,
                model_id TEXT, confidence REAL, rationale TEXT NOT NULL, created_at TEXT NOT NULL,
                supersedes_id INTEGER REFERENCES annotations(id))""")
            connection.execute("CREATE INDEX IF NOT EXISTS annotations_room_decision ON annotations(room_id, decision_id)")
            with connection:
                yield connection
        finally:
            connection.close()

    @staticmethod
    def _values(records):
        return [
                (r["id"], r["room_id"], r["schema_version"], r["seat_id"], r["controller"],
                 r["kind"], r["recorded_at"], r["trading_day"], r["point"],
                 r["market_event_index"], json.dumps(safe_evidence(r["observation"]), ensure_ascii=False, allow_nan=False),
                 json.dumps(safe_evidence(r["intent"]), ensure_ascii=False, allow_nan=False),
                 json.dumps(safe_evidence(r["outcome"]), ensure_ascii=False, allow_nan=False),
                 json.dumps(safe_evidence(r["policy"]), ensure_ascii=False, allow_nan=False)) for r in records]

    @staticmethod
    def _original(values):
        # Object-key order is not a change of evidence; JSON types/content are.
        return json.dumps([*values[:10], *(json.loads(v) for v in values[10:])],
                          sort_keys=True, ensure_ascii=False, allow_nan=False)

    def _check_existing(self, connection, values, *, require_all=False):
        expected = {}
        for row in values:
            canonical = self._original(row)
            if row[0] in expected and expected[row[0]] != canonical:
                raise DecisionEvidenceConflict("decision evidence ID conflict")
            expected[row[0]] = canonical
        ids = list(expected)
        found = set()
        for start in range(0, len(ids), 400):
            chunk = ids[start:start + 400]
            for row in connection.execute("SELECT * FROM decisions WHERE id IN (" +
                    ",".join("?" for _ in chunk) + ")", chunk):
                if self._original(tuple(row)) != expected[row['id']]:
                    raise DecisionEvidenceConflict("decision evidence ID conflict")
                found.add(row['id'])
        if require_all and found != set(expected):
            raise DecisionEvidenceConflict("decision evidence conflict or missing indexed record")

    def validate_pending(self, pending):
        records = list(pending)
        if records:
            with self._connect() as connection:
                self._check_existing(connection, self._values(records))
        return records

    def append(self, records: list[dict]) -> None:
        if not records:
            return
        values = self._values(records)
        with self._connect() as connection:
            cursor = connection.executemany("""INSERT OR IGNORE INTO decisions VALUES
                (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""", values)
            # New unique batches retain the existing fast path. Any ignored
            # row must match the complete original while this write transaction
            # remains locked; a conflict rolls back the entire batch.
            if cursor.rowcount != len(values):
                self._check_existing(connection, values, require_all=True)

    def annotate(self, room_id: str, decision_id: str, label_key: str, label_value: str,
                 annotator_id: str, rationale: str, confidence: float | None = None,
                 supersedes_id: int | None = None) -> int:
        if label_key not in LABELS or label_value not in LABELS[label_key]:
            raise ValueError("未知标注类型或取值")
        if not isinstance(rationale, str) or len(rationale.strip()) > 1000:
            raise ValueError("标注说明不能超过 1000 字")
        if confidence is not None and (not isinstance(confidence, (int, float)) or
                                       isinstance(confidence, bool) or not 0 <= confidence <= 1):
            raise ValueError("置信度须在 0–1 之间")
        with self._connect() as connection:
            if not connection.execute("SELECT 1 FROM decisions WHERE id=? AND room_id=?",
                                      (decision_id, room_id)).fetchone():
                raise ValueError("决策记录不存在")
            if supersedes_id is not None and not connection.execute(
                    "SELECT 1 FROM annotations WHERE id=? AND decision_id=? AND room_id=?",
                    (supersedes_id, decision_id, room_id)).fetchone():
                raise ValueError("被修订的标注不存在")
            cursor = connection.execute("""INSERT INTO annotations
                (decision_id,room_id,taxonomy_version,label_key,label_value,source,
                 annotator_id,model_id,confidence,rationale,created_at,supersedes_id)
                VALUES (?,?,?,?,?,'expert',?,NULL,?,?,?,?)""",
                (decision_id, room_id, TAXONOMY_VERSION, label_key, label_value,
                 annotator_id, confidence, rationale.strip(), utc_now(), supersedes_id))
            return cursor.lastrowid

    def decisions(self, room_id: str, seat_id: str | None = None,
                  limit: int | None = None, newest_first: bool = False) -> list[dict]:
        return list(self.iter_decisions(room_id, seat_id, limit, newest_first))

    def recent_summaries(self, room_id: str, limit: int = 30) -> list[dict]:
        """Bounded polling summaries; do not load nested observation evidence.

        Full observations, including client snapshots, remain available through
        decisions()/iter_decisions() and the complete teacher archive.
        """
        if type(limit) is not int or not 1 <= limit <= 100:
            raise ValueError("invalid audit summary limit")
        def scalar(value):
            if isinstance(value, str):
                return value[:160]
            return value if value is None or type(value) in (bool, int, float) else None
        def compact(raw, keys):
            value = json.loads(raw)
            return {key: scalar(value.get(key)) for key in keys if key in value}
        with self._connect() as connection:
            rows = connection.execute("""SELECT id, seat_id, controller, kind,
                recorded_at, trading_day, point, market_event_index,
                intent_json, outcome_json, policy_json FROM decisions
                WHERE room_id=? ORDER BY rowid DESC LIMIT ?""", (room_id, limit)).fetchall()
        return [{"id": row["id"], "seat_id": row["seat_id"],
                 "controller": scalar(row["controller"]), "kind": scalar(row["kind"]),
                 "recorded_at": row["recorded_at"], "trading_day": row["trading_day"],
                 "point": row["point"], "market_event_index": row["market_event_index"],
                 "intent": compact(row["intent_json"], ("action", "side", "price", "quantity_mwh", "order_id", "hour", "mode")),
                 "outcome": compact(row["outcome_json"], ("accepted", "reason_code", "order_id", "market_event_index_after")),
                 "policy": compact(row["policy_json"], ("policy_id", "policy_type")),
                 "evidence_scope": "summary_only_full_observation_in_teacher_zip"} for row in rows]

    def member_decisions(self, room_id: str, seat_id: str, pending=(), *, rowid_cutoff=None) -> list[dict]:
        """Complete own originals, including durably committed deferred indexing."""
        pending = self.validate_pending(pending)
        records = list(self.iter_decisions(room_id, seat_id, rowid_cutoff=rowid_cutoff))
        ids = {record["id"] for record in records}
        for record in pending:
            if record["room_id"] == room_id and record["seat_id"] == seat_id and record["id"] not in ids:
                records.append({**deepcopy(record), "index_source": "committed_pending"})
                ids.add(record["id"])
        return records

    def member_review(self, room_id: str, seat_id: str, pending=()) -> dict:
        """All own actions, with only fields used by the member review table.

        SQLite extracts a flat whitelist in one JSON operation. In particular,
        old client_snapshot.review.events never enters the polling response or
        Python JSON decoder. Original records are unchanged and exported whole.
        The ID digest identifies the exact ordered immutable evidence prefix;
        IDs and their order can be resolved in the complete own/teacher export.
        """
        pending = self.validate_pending(pending)
        paths = ("visibility", "observation_version", "point", "market_event_index",
                 "trading_day", "delivery_day", "period", "actions_remaining",
                 "forecast_mwh", "position_mwh", "public_book_top", "public_spot_today",
                 "client_snapshot.public_world", "client_snapshot.forecast",
                 "client_snapshot.room.revision", "client_snapshot.own.actor",
                 "client_snapshot.own.actions_used", "client_snapshot.own.actions_remaining",
                 "client_snapshot.own.plan", "client_snapshot.own.resources",
                 "client_snapshot.own.production", "client_snapshot.own.hourly",
                 "client_snapshot.own.orders", "client_snapshot.own.available_buy_mwh",
                 "client_snapshot.own.available_sell_mwh", "client_snapshot.own.production_summary",
                 "client_snapshot.own.forecast_mwh", "client_snapshot.own.positions_mwh",
                 "client_snapshot.own.generation_available_fraction", "client_snapshot.own.telemetry",
                 "client_snapshot.current_point", "client_snapshot.market_event_index",
                 "client_snapshot.book", "client_snapshot.recent_trades",
                 "client_snapshot.latest_spot", "client_snapshot.latest_grid",
                 "exposure_before", "exposure_after", "plan_before", "plan_after")
        extraction = "json_extract(observation_json," + ",".join("?" for _ in paths) + ")"
        with self._connect() as connection:
            rows = connection.execute(f"""SELECT id, schema_version, room_id, seat_id,
                controller, kind, recorded_at, trading_day, point, market_event_index,
                intent_json, outcome_json, {extraction} AS visible_json FROM decisions
                WHERE room_id=? AND seat_id=? ORDER BY rowid""",
                ["$." + path for path in paths] + [room_id, seat_id]).fetchall()
        indexed_ids = {row["id"] for row in rows}
        def lookup(observation, path):
            value = observation
            for key in path.split("."):
                value = value.get(key) if isinstance(value, dict) else None
            return value
        pending_count = 0
        for record in pending:
            if record["room_id"] != room_id or record["seat_id"] != seat_id or record["id"] in indexed_ids:
                continue
            # Same flat whitelist for the already-resident committed evidence;
            # do not serialize or traverse its old nested review event bodies.
            rows.append({**{key: record[key] for key in ("id", "schema_version", "room_id", "seat_id",
                "controller", "kind", "recorded_at", "trading_day", "point", "market_event_index")},
                "intent_json": json.dumps(record["intent"]), "outcome_json": json.dumps(record["outcome"]),
                "visible_json": json.dumps([lookup(record["observation"], path) for path in paths]),
                "index_source": "committed_pending"})
            indexed_ids.add(record["id"]); pending_count += 1
        events = []
        ids = []
        for row in rows:
            visible = dict(zip(paths, json.loads(row["visible_json"])))
            request, outcome = json.loads(row["intent_json"]), json.loads(row["outcome_json"])
            published = visible["visibility"] == "client_referenced_server_snapshot"
            # A missing legacy field remains missing; do not invent a browser
            # receipt, a before/after state, or an economic result retrospectively.
            state = {key: visible["client_snapshot.own." + key] for key in
                     ("actor", "actions_used", "actions_remaining", "plan", "resources",
                      "production", "orders", "available_buy_mwh", "available_sell_mwh",
                      "production_summary", "forecast_mwh", "positions_mwh",
                      "generation_available_fraction", "telemetry") if visible["client_snapshot.own." + key] is not None}
            reconstructed = {key: visible[key] for key in
                ("actions_remaining", "forecast_mwh", "position_mwh", "public_book_top",
                 "public_spot_today", "trading_day", "delivery_day", "period")}
            observation = {"visibility": visible["visibility"],
                "step": (visible["client_snapshot.public_world"] or {}).get("step",
                    visible["client_snapshot.current_point"] if published else visible["point"]),
                "revision": visible["client_snapshot.room.revision"],
                "market_event_index": visible["client_snapshot.market_event_index"] if published else visible["market_event_index"],
                "action_market_event_index": visible["market_event_index"],
                "public_world": visible["client_snapshot.public_world"] or
                    {key: visible["client_snapshot." + key] for key in
                     ("book", "recent_trades", "latest_spot", "latest_grid")
                     if visible["client_snapshot." + key] is not None},
                "forecast": visible["client_snapshot.forecast"],
                "own_state": state if published else reconstructed,
                "server_state_at_action": reconstructed,
                "own_exposure": visible["client_snapshot.own.hourly"]}
            event = {key: row[key] for key in ("id", "schema_version", "room_id", "seat_id",
                     "controller", "kind", "recorded_at", "trading_day", "point", "market_event_index")}
            event.update(event_type=row["kind"], request=request, intent=request, outcome=outcome,
                order_id=outcome.get("order_id") or request.get("order_id"),
                quantity_mwh=request.get("quantity_mwh"),
                price_yuan_per_mwh=(request.get("price_yuan_per_mwh") if "price_yuan_per_mwh" in request else
                    request["price"] * 1000 if isinstance(request.get("price"), (int, float)) else None),
                observation=observation,
                observation_ref={"source": "published_snapshot" if published else "server_reconstructed",
                    "version": visible["observation_version"], "record_id": row["id"],
                    "projection_version": REVIEW_PROJECTION_VERSION})
            for key in ("exposure_before", "exposure_after", "plan_before", "plan_after"):
                value = visible[key] if visible[key] is not None else outcome.get(key)
                if value is not None:
                    event[key] = value
            events.append(safe_evidence(event)); ids.append(row["id"])
        prefix = {"room_id": room_id, "seat_id": seat_id, "record_count": len(ids),
                  "first_record_id": ids[0] if ids else None,
                  "through_record_id": ids[-1] if ids else None,
                  "review_prefix_version": sha256(json.dumps(ids, separators=(",", ":")).encode()).hexdigest(),
                  "projection_version": REVIEW_PROJECTION_VERSION,
                  "order": "sqlite_append_order_then_committed_pending", "scope": "all_own_records_through_id"}
        return {"events": events, "evidence_prefix": prefix,
                "pending_index_records": pending_count,
                "evidence_scope": "visible_projection_full_original_records_in_own_json_and_teacher_zip"}

    def iter_decisions(self, room_id: str, seat_id: str | None = None,
                       limit: int | None = None, newest_first: bool = False,
                       *, rowid_cutoff: int | None = None, page_size: int = 256):
        # Fixed prefixes use keyset pages. Each connection is closed before
        # yielding, so a slow ZIP consumer never retains a SQLite transaction.
        if rowid_cutoff is not None:
            cursor = rowid_cutoff + 1 if newest_first else 0
            remaining = limit
            while remaining is None or remaining > 0:
                query = "SELECT rowid AS export_rowid,* FROM decisions WHERE room_id=? AND rowid<=?"
                params = [room_id, rowid_cutoff]
                if seat_id:
                    query += " AND seat_id=?"
                    params.append(seat_id)
                query += " AND rowid<? ORDER BY rowid DESC" if newest_first else " AND rowid>? ORDER BY rowid"
                params.extend([cursor, min(page_size, remaining) if remaining is not None else page_size])
                with self._connect() as connection:
                    rows = connection.execute(query + " LIMIT ?", params).fetchall()
                if not rows:
                    break
                for row in rows:
                    yield self._decision(row)
                cursor = rows[-1]["export_rowid"]
                if remaining is not None:
                    remaining -= len(rows)
            return
        query = "SELECT * FROM decisions WHERE room_id=?"
        params: list = [room_id]
        if seat_id:
            query += " AND seat_id=?"
            params.append(seat_id)
        query += " ORDER BY rowid DESC" if newest_first else " ORDER BY rowid"
        if limit is not None:
            query += " LIMIT ?"
            params.append(limit)
        with self._connect() as connection:
            for row in connection.execute(query, params):
                yield self._decision(row)

    @staticmethod
    def _decision(row):
        return {"id": row["id"], "schema_version": row["schema_version"],
                       "room_id": row["room_id"], "seat_id": row["seat_id"],
                       "controller": row["controller"], "kind": row["kind"],
                       "recorded_at": row["recorded_at"], "trading_day": row["trading_day"],
                       "point": row["point"], "market_event_index": row["market_event_index"],
                       "observation": safe_evidence(json.loads(row["observation_json"])),
                       "intent": safe_evidence(json.loads(row["intent_json"])),
                       "outcome": safe_evidence(json.loads(row["outcome_json"])),
                       "policy": safe_evidence(json.loads(row["policy_json"]))}

    def capture_prefix(self, room_id: str) -> dict:
        with self._connect() as connection:
            # Both high watermarks come from one read transaction.
            connection.execute("BEGIN")
            rowid = connection.execute("SELECT COALESCE(MAX(rowid),0) FROM decisions WHERE room_id=?", (room_id,)).fetchone()[0]
            annotation_id = connection.execute("SELECT COALESCE(MAX(id),0) FROM annotations WHERE room_id=?", (room_id,)).fetchone()[0]
        return {"decision_rowid": rowid, "annotation_id": annotation_id}

    def annotations(self, room_id: str, *, rowid_cutoff: int | None = None,
                    id_cutoff: int | None = None) -> list[dict]:
        query = "SELECT a.* FROM annotations a JOIN decisions d ON a.decision_id=d.id WHERE a.room_id=?"
        params = [room_id]
        if rowid_cutoff is not None:
            query += " AND d.rowid<=?"
            params.append(rowid_cutoff)
        if id_cutoff is not None:
            query += " AND a.id<=?"
            params.append(id_cutoff)
        with self._connect() as connection:
            rows = connection.execute(query + " ORDER BY a.id", params).fetchall()
        return [dict(row) for row in rows]

    def summary(self, room_id: str) -> dict:
        with self._connect() as connection:
            rows = connection.execute("""SELECT seat_id, controller, kind, COUNT(*) AS count
                FROM decisions WHERE room_id=? GROUP BY seat_id,controller,kind""", (room_id,)).fetchall()
            labels = connection.execute("SELECT COUNT(*) FROM annotations WHERE room_id=?", (room_id,)).fetchone()[0]
        by_controller: dict[str, int] = {}
        by_kind: dict[str, int] = {}
        by_seat: dict[str, int] = {}
        for row in rows:
            by_controller[row["controller"]] = by_controller.get(row["controller"], 0) + row["count"]
            by_kind[row["kind"]] = by_kind.get(row["kind"], 0) + row["count"]
            if row["seat_id"]:
                by_seat[row["seat_id"]] = by_seat.get(row["seat_id"], 0) + row["count"]
        return {"total": sum(by_controller.values()), "by_controller": by_controller,
                "by_kind": by_kind, "by_seat": by_seat, "expert_annotations": labels}
