"""Paired synthetic rooms: observable NPC behavior, accounting and replay.

No claim of real Qinghai calibration or unknown-user UI acceptance.
"""
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from collections import Counter
from datetime import date
from hashlib import sha256
import gc
import json
import time

from arena.config import load_rules_for_date
from arena.engine_version import ENGINE_FINGERPRINT
from arena.room import TrainingRoom, token_hash
from arena.server import save_room, load_room

OUT = ROOT / "output/enterprise-market-v2"
OUT.mkdir(parents=True, exist_ok=True)


def digest(value):
    return sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def state_hashes(room):
    return {
        "events": digest(list(room.market.events)),
        "states": digest({key: value.export() for key, value in room.npc_states.items()}),
        "retail_statement": digest(room.statement_totals("retailer_001")),
    }


reports = []
for mode, rate in (("cost_plus", 5.), ("fixed_price", 260.)):
    key = "firmcost0001" if mode == "cost_plus" else "firmfixed001"
    if (OUT / (key + ".json")).exists():
        raise RuntimeError("Retain previous run; choose a fresh output directory")
    began = time.perf_counter()
    day = date(2026, 10, 29)
    room = TrainingRoom(load_rules_for_date(day), day, 73,
        token_hash("synthetic-organizer"), token_hash("synthetic-invitation"),
        training_end_day=date(2026, 11, 1),
        roster_settings={"physical_quantity_multiplier": 30},
        clock_options={"mode": "manual", "preparation_seconds": 30},
        physical_options={"npc_enabled": True, "npc_arrivals": True,
            "npc_policy": "enterprise-reconstruction-v1",
            "synthetic_mixed_generation": True,
            "retail_contract": {"mode": mode, "rate_yuan_per_mwh": rate}})
    room.room_id = key
    room.record_decisions = True
    room.start()
    while not room.finished:
        room.advance_day()
        print(mode, room.trading_day, room.physical.step, len(room.market.orders),
              round(time.perf_counter() - began, 2), flush=True)
    assert room.physical.step == 384
    for row in room.interval_ledger:
        assert abs(row["cash_balance_yuan"]) < 1e-6
        assert abs(row["sum_contract_mwh"]) < 1e-6
        assert abs(row["sum_contract_cash_yuan"]) < 1e-5
    original = list(room.market.orders.values())
    retailer_orders = [order for order in original
                       if room.participants[order.agent_id].kind == "retailer"]
    assessments = [row for row in room.pending_decisions if row["kind"] == "enterprise_assessment"]
    reasons = Counter()
    for row in assessments:
        assert sum(row["outcome"]["reason_counts"].values()) == 24
        assert row["outcome"]["execution_confirmed"] is False
        reasons.update(row["outcome"]["reason_counts"])
    expected = state_hashes(room)
    report = {
        "engine_fingerprint": ENGINE_FINGERPRINT, "mode": mode, "rate": rate,
        "physical_entities": len(room.roster), "steps": room.physical.step,
        "companies": len(room.generation_portfolios), "original_orders": len(original),
        "trades": len(room.market.trades),
        "retailer_original_orders": len(retailer_orders),
        "retailer_original_quantity_mwh": sum(o.quantity_mwh for o in retailer_orders),
        "retailer_original_vwap": (sum(o.price * o.quantity_mwh for o in retailer_orders) /
                                  sum(o.quantity_mwh for o in retailer_orders)
                                  if retailer_orders else None),
        "assessment_records": len(assessments), "assessed_period_reasons": dict(reasons),
        "active_trading_actors": len({o.agent_id for o in original}),
        "max_actions": max(room.market.actions_used(actor) for actor in room.seats),
        "hashes": expected,
        "elapsed_simulation_seconds": time.perf_counter() - began,
        "scope": "synthetic paired four-day cross-month run; not real-market calibration",
    }
    assert report["max_actions"] <= room.rules.max_monthly_actions
    save_room(key, room, directory=OUT)
    del room
    gc.collect()
    replay_start = time.perf_counter()
    restored = load_room(key, directory=OUT)
    assert state_hashes(restored) == expected
    report["exact_replay"] = True
    report["elapsed_replay_seconds"] = time.perf_counter() - replay_start
    reports.append(report)
    (OUT / (mode + "-report.json")).write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report), flush=True)
    del restored
    gc.collect()
(OUT / "comparison.json").write_text(json.dumps(reports, indent=2), encoding="utf-8")
