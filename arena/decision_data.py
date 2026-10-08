"""Durable decision evidence and append-only expert annotations for training rooms.

The replayable room file remains the source of market truth. This SQLite index
stores pre-action observations, attempted actions and immediate outcomes. It
never stores account credentials, raw browser input, or claimed human intent.
"""

from datetime import datetime, timezone
from contextlib import contextmanager
import json
from math import isfinite
from pathlib import Path
import sqlite3
from uuid import uuid4


SCHEMA_VERSION = 1
TAXONOMY_VERSION = "decision-review-1"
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
    def __init__(self, path: Path):
        self.path = path

    @contextmanager
    def _connect(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(self.path, timeout=30)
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
        try:
            with connection:
                yield connection
        finally:
            connection.close()

    def append(self, records: list[dict]) -> None:
        if not records:
            return
        with self._connect() as connection:
            connection.executemany("""INSERT OR IGNORE INTO decisions VALUES
                (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""", [
                (r["id"], r["room_id"], r["schema_version"], r["seat_id"], r["controller"],
                 r["kind"], r["recorded_at"], r["trading_day"], r["point"],
                 r["market_event_index"], json.dumps(safe_evidence(r["observation"]), ensure_ascii=False, allow_nan=False),
                 json.dumps(safe_evidence(r["intent"]), ensure_ascii=False, allow_nan=False),
                 json.dumps(safe_evidence(r["outcome"]), ensure_ascii=False, allow_nan=False),
                 json.dumps(safe_evidence(r["policy"]), ensure_ascii=False, allow_nan=False)) for r in records])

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
