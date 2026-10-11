"""Independent PR8 economic causality acceptance run.

Run from the repository root with the project environment active:
    python scripts/validate_unified_world.py --output-dir /tmp/tradearena-causal

Writes a compact report and source ledgers next to this file. This script is
an observer/consumer of room APIs; it does not patch economic behavior.
"""
from __future__ import annotations

import argparse
from copy import deepcopy
from dataclasses import asdict, replace
from datetime import date, timedelta
import hashlib
import json
from pathlib import Path
import sys
import subprocess
import tempfile

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from arena.config import load_rules_for_date
from arena.physical_world import PhysicalWorld, dc_dispatch
from arena.room import TrainingRoom, token_hash
from arena.roster import make_roster
from arena.server import load_room, save_room
from worldpilot.world_training import WorldTrainingSession

OUT = Path(tempfile.gettempdir()) / "tradearena-causal"
SEED = 73
DAY = date(2026, 10, 1)


def check(report, name, condition, evidence=None):
    report["checks"][name] = {"passed": bool(condition), "evidence": evidence}
    if not condition:
        report["failures"].append(name)


def compact_row(row):
    generation = row["asset_generation_mw"]
    generation_by_type = {kind: sum(value for key, value in generation.items()
                                   if key.startswith(f"gen_{kind}_"))
                         for kind in ("hydro", "thermal", "solar", "wind")}
    sample_keys = ("gen_hydro_001", "gen_thermal_001", "gen_solar_001", "gen_wind_001",
                   "load_cement_002", "battery:vpp_001", "physical_import")
    return {
        "step": row["step"], "day": row["day"], "point": row["point"],
        "requested_mw": row["requested_mw"], "unserved_mw": row["unserved_mw"],
        "prices_yuan_per_mwh": row["prices_yuan_per_mwh"],
        "raw_nodal_marginal_yuan_per_mwh": row["raw_nodal_marginal_yuan_per_mwh"],
        "flows_mw": row["flows_mw"], "lines": row["lines"],
        "generation_by_type_mw": generation_by_type,
        "meters_mwh_sample": {key: row["meters_mwh"][key] for key in sample_keys
                               if key in row["meters_mwh"]},
        "meter_positive_mwh": sum(max(0., value) for value in row["meters_mwh"].values()),
        "meter_negative_mwh": sum(min(0., value) for value in row["meters_mwh"].values()),
        "water_sample": {"gen_hydro_001": row["water"].get("gen_hydro_001")},
        "storage_sample": {"vpp_001": row["storage"].get("vpp_001")},
        "produced_units_total": sum(row["produced_units"].values()),
        "lost_output_mwh_total": sum(row["lost_output_mwh"].values()),
    }


def make_room(day, *, seed=SEED, scenario="normal", light=False, roster_saved=None,
              horizon_days=1, npc=False, training_end_day=None):
    physical_scenario = "light_load" if light else scenario
    return TrainingRoom(
        load_rules_for_date(day), day, seed, token_hash("causal-host"), token_hash("causal-invite"),
        physical_options={"scenario": physical_scenario, "npc_enabled": npc},
        horizon_days=horizon_days, training_end_day=training_end_day,
        roster_saved=roster_saved,
        roster_settings={"generation_scale": 20 if roster_saved is None else 1,
                         "industry_base_load_factor": .07},
    )


def small_roster():
    catalog = {p.id: p for p in make_roster()}
    rows = [catalog[f"gen_{kind}_001"] for kind in ("solar", "wind", "hydro", "thermal")]
    customer = asdict(catalog["load_food_processing_010"])
    customer.update(kind="retail_customer", side="none", retailer_id="vpp_001", claimable=False)
    rows += [catalog["load_cement_002"], type(catalog["load_food_processing_010"])(**customer),
             replace_vpp(catalog["vpp_001"], ("load_food_processing_010",))]
    return [asdict(p) for p in rows]


def replace_vpp(value, clients):
    from dataclasses import replace
    return replace(value, client_ids=tuple(clients))


def line_controls():
    generators = [
        {"id": "cheap-west", "node": "west", "minimum": 0., "maximum": 30., "cost": 10.},
        {"id": "local-east", "node": "east", "minimum": 0., "maximum": 40., "cost": 100.},
    ]
    demand = {"west": 0., "central": 0., "east": 30.}
    unlimited = [{"id": "west-east", "source": "west", "target": "east",
                  "capacity_mw": 100., "reactance_pu": .2}]
    wide = deepcopy(unlimited); wide[0]["capacity_mw"] = 50.
    binding = deepcopy(unlimited); binding[0]["capacity_mw"] = 5.
    costs = {"unserved": 10000.}
    return {
        "wide": dc_dispatch(generators, demand, {n: 0. for n in demand}, wide),
        "unlimited": dc_dispatch(generators, demand, {n: 0. for n in demand}, unlimited),
        "binding": dc_dispatch(generators, demand, {n: 0. for n in demand}, binding),
    }


def main():
    global OUT
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output-dir', type=Path, default=OUT)
    OUT = parser.parse_args().output_dir
    OUT.mkdir(parents=True, exist_ok=True)
    report = {"actual_commit": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=REPO, text=True).strip(), "historical_baseline_commit": "5d57b5b", "seed": SEED, "delivery_days": [],
              "checks": {}, "failures": [], "full_default_1350": {},
              "default_scenario_pairs": {}, "minimal_line_oracle": {}, "calendar_month": {},
              "npc_trade_multiday": {}, "legacy_split_baseline": {}}

    rules = load_rules_for_date(DAY)
    full = make_room(DAY)
    counts = full.roster_summary["counts"]
    expected_counts = {"generator": 650, "industrial": 240, "retail_customer": 310,
                       "retailer": 130, "vpp": 20}
    check(report, "default_roster_1350_and_role_counts",
          len(full.roster) == 1350 and all(counts.get(k) == v for k, v in expected_counts.items()),
          {"total": len(full.roster), "counts": counts})
    check(report, "one_physical_asset_per_synthetic_customer",
          len(full.production) == 550 and all(k in full.physical.assets for k in full.production) and
          len({client for p in full.roster if p.kind in {"retailer", "vpp"}
               for client in p.client_ids}) == 310 and
          all(sum(client in p.client_ids for p in full.roster if p.kind in {"retailer", "vpp"}) == 1
              for client in full.production if full.participants[client].kind == "retail_customer"),
          {"customer_meter_assets": len(full.production),
           "retail_customers": counts.get("retail_customer"),
           "retailer_vpp_wrappers": counts.get("retailer", 0) + counts.get("vpp", 0)})

    full.start()
    zero_rules = replace(load_rules_for_date(DAY), initial_user_contract_ratio=0.)
    zero_base = TrainingRoom(zero_rules, DAY, SEED, token_hash("causal-host"), token_hash("causal-invite"),
                             scenario_controls=full.scenario_controls,
                             physical_options={"scenario": "normal", "npc_enabled": False},
                             horizon_days=1)
    zero_base.start()
    paired_opening = full._opening_contracts(DAY)
    zero_opening = zero_base._opening_contracts(DAY)
    # Frozen financial reference metadata travels with the commit for audit,
    # but is not an input or result of physical dispatch. Compare every other
    # field so a changed meter, resource, constraint or price still fails.
    physical_prefix_equal = ([{k: v for k, v in row.items() if k != "settlement_references"}
                              for row in full.physical.rows] ==
                             [{k: v for k, v in row.items() if k != "settlement_references"}
                              for row in zero_base.physical.rows])
    contract_only_delta = (physical_prefix_equal and
                           sum(abs(q) for q in paired_opening[full.opening_contract_counterparty]) > 0 and
                           sum(abs(q) for q in zero_opening[zero_base.opening_contract_counterparty]) == 0 and
                           any(abs(q) > 1e-9 for q in paired_opening["load_cement_002"]) and
                           all(abs(q) < 1e-9 for q in zero_opening["load_cement_002"]))
    check(report, "80pct_vs_zero_contract_changes_finance_without_changing_physics",
          contract_only_delta,
          {"physical_prefix_rows_equal": physical_prefix_equal,
           "eighty_percent_user_h12_mwh": paired_opening["load_cement_002"][12],
           "zero_percent_user_h12_mwh": zero_opening["load_cement_002"][12],
           "eighty_percent_external_h12_mwh": paired_opening[full.opening_contract_counterparty][12],
           "zero_percent_external_h12_mwh": zero_opening[zero_base.opening_contract_counterparty][12],
           "physical_meter_mwh_equal": [row["meters_mwh"] for row in full.physical.rows] ==
                                       [row["meters_mwh"] for row in zero_base.physical.rows]})
    before_view = full.world_snapshot("load_cement_002")
    forecast_before = deepcopy(before_view["forecast"])
    exposed_steps = [row["step"] for row in before_view["history"]]
    before_view["forecast"]["points"][0]["solar_factor"] = 999
    read_only = (full.physical.step == 40 and
                 full.physical.forecast() == forecast_before and
                 all(step < full.physical.step for step in exposed_steps) and
                 full.scenario.prices(DAY + timedelta(days=2)) == [])
    check(report, "forecast_immutable_no_future_actual_or_step_advance", read_only,
          {"issued_step": forecast_before["issued_step"], "physical_step": full.physical.step,
           "history_count": len(exposed_steps), "last_history_step": max(exposed_steps),
           "future_spot_points": 0})

    base_phys = full.physical
    base40, _ = base_phys.propose(DAY, 40, full.generation_plans)
    paired = {"normal_step40": compact_row(base40)}
    for scenario in ("cloudy", "outage", "congested"):
        candidate = deepcopy(base_phys)
        candidate.options["scenario"] = scenario
        row, _ = candidate.propose(DAY, 40, full.generation_plans)
        paired[scenario + "_step40"] = compact_row(row)
        if scenario == "outage":
            paired["outage_forecast_at_same_vintage"] = candidate.forecast()
    forecast_not_conditioned_on_hidden_future_fault = (
        paired["outage_forecast_at_same_vintage"] == forecast_before)
    check(report, "published_forecast_does_not_leak_future_fault_scenario",
          forecast_not_conditioned_on_hidden_future_fault,
          {"forecast_equal_before_after_fault_branch": forecast_not_conditioned_on_hidden_future_fault,
           "issued_step": forecast_before["issued_step"],
           "forecast_kind": forecast_before["kind"]})
    line0 = base40["lines"]
    line_congested = paired["congested_step40"]
    line0_capacity = {line["id"]: line["capacity_mw"] for line in line0}
    line1_capacity = {line["id"]: line["capacity_mw"] for line in line_congested["lines"]}
    unchanged_line = (base40["user_price_yuan_per_mwh"] ==
                      paired["congested_step40"]["prices_yuan_per_mwh"].get("east")
                      and abs(base40["flows_mw"]["west-east"] -
                              paired["congested_step40"]["flows_mw"]["west-east"]) < 1e-7
                      and abs(base40["flows_mw"]["west-east"]) < line1_capacity["west-east"])

    # Continue only a private probe to the evening binding interval. The live
    # room remains at its real cursor and will be settled through its API below.
    probe = deepcopy(base_phys)
    binding_base = None
    for point in range(40, 69):
        row, state = probe.propose(DAY, point, full.generation_plans)
        if point == 68:
            binding_base = row
            break
        probe.commit(row, state)
    binding_probe = deepcopy(probe)
    binding_probe.options["scenario"] = "congested"
    binding_line, _ = binding_probe.propose(DAY, 68, full.generation_plans)
    paired["normal_step68"] = compact_row(binding_base)
    paired["congested_step68"] = compact_row(binding_line)
    capacities68 = {line["id"]: line["capacity_mw"] for line in binding_line["lines"]}
    west_east_binding = abs(binding_line["flows_mw"]["west-east"]) >= capacities68["west-east"] - 1e-5
    binding_changed = (west_east_binding and
                       (sum(binding_line["unserved_mw"].values()) > sum(binding_base["unserved_mw"].values()) + 1e-5 or
                        binding_line["prices_yuan_per_mwh"] != binding_base["prices_yuan_per_mwh"]))
    check(report, "default_1350_weather_change_has_physical_or_price_effect",
          paired["cloudy_step40"]["prices_yuan_per_mwh"] != base40["prices_yuan_per_mwh"] or
          paired["cloudy_step40"]["unserved_mw"] != base40["unserved_mw"] or
          paired["cloudy_step40"]["generation_by_type_mw"] != paired["normal_step40"]["generation_by_type_mw"],
          {"normal": paired["normal_step40"], "cloudy": paired["cloudy_step40"]})
    check(report, "default_1350_thermal_fault_changes_supply_price_or_shortage",
          paired["outage_step40"]["unserved_mw"] != base40["unserved_mw"] or
          paired["outage_step40"]["prices_yuan_per_mwh"] != base40["prices_yuan_per_mwh"] or
          paired["outage_step40"]["asset_generation_mw"] != base40["asset_generation_mw"],
          {"normal": paired["normal_step40"], "outage": paired["outage_step40"]})
    check(report, "nonbinding_line_change_does_not_force_price_change", unchanged_line,
          {"flow_mw": base40["flows_mw"]["west-east"],
           "normal_limit_mw": line0_capacity["west-east"],
           "reduced_limit_mw": line1_capacity["west-east"],
           "normal_price_yuan_per_mwh": base40["prices_yuan_per_mwh"],
           "reduced_price_yuan_per_mwh": paired["congested_step40"]["prices_yuan_per_mwh"]})
    check(report, "binding_line_changes_flow_and_scarcity_explanation", binding_changed,
          {"normal_flow_mw": binding_base["flows_mw"], "restricted_flow_mw": binding_line["flows_mw"],
           "restricted_limit_mw": capacities68, "normal_unserved_mw": binding_base["unserved_mw"],
           "restricted_unserved_mw": binding_line["unserved_mw"],
           "normal_price_yuan_per_mwh": binding_base["prices_yuan_per_mwh"],
           "restricted_price_yuan_per_mwh": binding_line["prices_yuan_per_mwh"]})
    paired.pop("outage_forecast_at_same_vintage", None)
    report["default_scenario_pairs"] = paired

    light = make_room(DAY, light=True)
    light.start()
    lowload, _ = light.physical.propose(DAY, 40, light.generation_plans)
    check(report, "default_1350_light_load_changes_demand_not_only_price",
          sum(lowload["requested_mw"].values()) < sum(base40["requested_mw"].values()) - 1e-5,
          {"normal_requested_mw": sum(base40["requested_mw"].values()),
           "light_requested_mw": sum(lowload["requested_mw"].values()),
           "normal_meter_count": len(base40["meters_mwh"]), "light_meter_count": len(lowload["meters_mwh"])})

    # Complete one actual day on the full 1350-entity room and inspect the
    # room's own committed balances and V6 point rows.
    full.advance_day()
    day_rows = full.physical.day_rows(DAY)
    buyer = "load_cement_002" if full.participants["load_cement_002"].kind == "industrial" else next(
        p.id for p in full.roster if p.kind == "industrial" and p.profile_id == "cement")
    v6 = full.settlements[buyer][-1]
    balances = [max(abs(x["sum_meter_mwh"]), abs(x["sum_contract_mwh"]),
                    abs(x["sum_contract_cash_yuan"]), abs(x["cash_balance_yuan"]))
                for x in full.interval_ledger[-96:]]
    opening = full._opening_contracts(DAY)
    opening_external = opening[full.opening_contract_counterparty]
    initial_80 = all(abs(q - full._baseline(seat, DAY, hour)) < 1e-9
                     for seat, hours in opening.items() if seat != full.opening_contract_counterparty
                     for hour, q in enumerate(hours))
    check(report, "full_default_1350_has_96_actual_and_v6_points", len(day_rows) == 96 and
          len(full.interval_ledger[-96:]) == 96 and len(v6.point_rows) == 96,
          {"roster": full.roster_summary, "physical_day_rows": len(day_rows),
           "interval_ledger_rows": len(full.interval_ledger[-96:]),
           "v6_statement_points": len(v6.point_rows), "v6_total_yuan": v6.total_yuan,
           "v6_meter_mwh": v6.actual_load_mwh, "v6_contract_mwh": v6.net_contract_mwh})
    check(report, "default_80pct_opening_contract_is_externally_paired_finance",
          initial_80 and abs(sum(opening_external)) > 0 and
          max(balances, default=1) < 1e-5,
          {"counterparty": full.opening_contract_counterparty,
           "external_signed_hourly_mwh": opening_external,
           "sample_user_hourly_base_mwh": opening[buyer][12],
           "expected_80pct_baseline_mwh": full._baseline(buyer, DAY, 12),
           "max_interval_imbalance": max(balances, default=0),
           "physical_step": full.physical.step})
    full_evidence = {
        "roster_summary": full.roster_summary,
        "physical_step": full.physical.step,
        "one_day_interval_ledger": full.interval_ledger[-96:],
        "opening_contracts": {"counterparty": full.opening_contract_counterparty,
                              "buyer_hourly_mwh": opening[buyer],
                              "external_hourly_mwh": opening_external},
        "buyer_id": buyer,
        "buyer_v6_statement": {**asdict(v6), "delivery_day": v6.delivery_day.isoformat()},
        "committed_physical_day": [compact_row(row) for row in day_rows],
    }
    report["full_default_1350"] = {
        "roster_summary": full.roster_summary, "settled_day": DAY.isoformat(),
        "physical_day_rows": len(day_rows), "interval_ledger_rows": len(full.interval_ledger[-96:]),
        "buyer_v6_points": len(v6.point_rows), "buyer_id": buyer,
        "buyer_v6_total_yuan": v6.total_yuan,
        "max_abs_interval_balance_residual": max(balances, default=0),
        "opening_contract_counterparty": full.opening_contract_counterparty,
        "opening_contract_hour_12_mwh": opening[buyer][12],
        "physical_step": full.physical.step,
    }

    # Same solver/roster mapping at reduced scale, run through the D+2 day at
    # October month end to cover accepted trade -> NPC -> 96-point V6 -> replay.
    month_start = date(2026, 10, 29); delivery = date(2026, 10, 31)
    small = make_room(month_start, roster_saved=small_roster(), horizon_days=1, npc=True)
    small.room_id = "causal000001"; small.record_decisions = True
    seller_token, buyer_token = token_hash("causal-seller"), token_hash("causal-buyer")
    small.assign_seat("gen_thermal_001", "Synthetic thermal seller", seller_token)
    small.assign_seat("load_cement_002", "Synthetic industrial buyer", buyer_token)
    small.start()
    gen_id, buyer_id = "gen_thermal_001", "load_cement_002"
    buy_forecast = small._forecast(buyer_id, delivery, 12)
    buy_available = small.snapshot("causal-buyer", delivery)["own"]["available_buy_mwh"][12]
    sell_forecast = small._forecast(gen_id, delivery, 12)
    check(report, "reduced_room_forecast_available_is_positive_and_bounded",
          buy_forecast > 0 and buy_available > 0 and buy_available <= 1.5 * buy_forecast + 1e-6,
          {"buyer_forecast_mwh": buy_forecast, "buyer_available_buy_mwh": buy_available,
           "generator_forecast_mwh": sell_forecast})
    asks = [{"side": "sell", "delivery_day": delivery.isoformat(), "period": hour,
             "price": .08, "quantity_mwh": .01} for hour in range(24)]
    accepted_asks = small.submit_batch(gen_id, asks)
    placed = small.ai_round()
    npc_fills = [t for t in small.market.trades if t.seller_id == gen_id]
    decision_rows = [e for e in small.pending_decisions if e.get("kind") == "quote_decision"]
    check(report, "npc_observation_decision_crosses_real_book_order",
          bool(accepted_asks) and placed > 0 and bool(npc_fills) and bool(decision_rows),
          {"human_quote_count": len(accepted_asks), "npc_orders_placed": placed,
           "npc_fills_against_human": [asdict(t) | {"delivery_day": t.delivery_day.isoformat()} for t in npc_fills],
           "decision_count": len(decision_rows),
           "sample_decision": decision_rows[0] if decision_rows else None,
           "decision_observation_has_forecast": bool(decision_rows and
               decision_rows[0].get("observation", {}).get("forecast_mwh") is not None)})

    # Three calendar delivery days: the market trade is D+2 and settles only
    # in the same room after its 96 actual points have been committed.
    days = []
    for _ in range(3):
        before_day = small.trading_day
        small.advance_day()
        rows = small.physical.day_rows(before_day)
        days.append({"day": before_day.isoformat(), "rows": len(rows),
                     "settlement_count": len(small.settlements.get(buyer_id, [])),
                     "latest_step": small.physical.step})
    trade_bill_id = npc_fills[0].buyer_id if npc_fills else buyer_id
    v6_trade_day = next((s for s in small.settlements[trade_bill_id] if s.delivery_day == delivery), None)
    trade_point_rows = [row for row in v6_trade_day.point_rows if row["fusion_contract_mwh"] != 0] if v6_trade_day else []
    # Opening 80% financial position is paired against the explicit account;
    # no order or opening obligation is included in physical generation totals.
    target_ledger = [row for row in small.interval_ledger if row["day"] == delivery.isoformat()]
    check(report, "trade_flows_into_d2_physical_96_and_v6_settlement",
          len(npc_fills) > 0 and len(small.physical.day_rows(delivery)) == 96 and
          v6_trade_day is not None and len(v6_trade_day.point_rows) == 96 and
          any(abs(row["fusion_contract_mwh"]) > 0 for row in trade_point_rows),
          {"delivery_day": delivery.isoformat(), "physical_rows": len(small.physical.day_rows(delivery)),
           "trade_count": len(npc_fills), "traded_mwh": sum(t.quantity_mwh for t in npc_fills),
           "v6_total_yuan": v6_trade_day.total_yuan if v6_trade_day else None,
           "trade_point_rows": trade_point_rows[:8], "interval_ledger_rows": len(target_ledger)})
    continuity = {"hydro": None, "battery": None, "task_units": None}
    if len(small.physical.rows) >= 97:
        before, after = small.physical.rows[95], small.physical.rows[96]
        continuity["hydro"] = (before["water"]["gen_hydro_001"]["after_m3"],
                                after["water"]["gen_hydro_001"]["before_m3"])
        continuity["battery"] = (before["storage"]["vpp_001"]["after_mwh"],
                                  after["storage"]["vpp_001"]["before_mwh"])
    prod = small.physical.production_state[buyer_id]
    continuity["task_units"] = {"task": prod["task_units"], "produced": prod["produced_units"],
                                 "remaining": prod["remaining_units"]}
    continuous = (continuity["hydro"][0] == continuity["hydro"][1] and
                  continuity["battery"][0] == continuity["battery"][1] and
                  abs(prod["task_units"] - prod["produced_units"] - prod["remaining_units"]) < 1e-6)
    check(report, "hydro_storage_and_production_debt_carry_across_midnight",
          continuous, continuity)
    check(report, "reduced_month_end_reached_and_all_days_settled",
          small.finished and [x["rows"] for x in days] == [96, 96, 96] and
          small.trading_day == delivery,
          {"month_end": small.month_end.isoformat(), "finished": small.finished,
           "days": days, "physical_rows": len(small.physical.rows),
           "room_revision_commands": len(small.commands)})

    # Replay the saved command stream without touching a production data dir.
    with tempfile.TemporaryDirectory(prefix="pr8-causal-replay-") as tmp:
        directory = Path(tmp)
        save_room("causal000001", small, directory=directory)
        replayed = load_room("causal000001", directory=directory)
    same = (replayed.physical.rows == small.physical.rows and
            replayed.interval_ledger == small.interval_ledger and
            replayed.market.trades == small.market.trades and
            replayed.settlements == small.settlements)
    check(report, "month_end_replay_reconstructs_physics_market_v6_and_ledger", same,
          {"physical_rows": len(replayed.physical.rows), "interval_ledger_rows": len(replayed.interval_ledger),
           "trades": len(replayed.market.trades), "settled_days": len(replayed.settlements[buyer_id]),
           "replay_digest": hashlib.sha256(json.dumps(
               {"rows": replayed.physical.rows, "ledger": replayed.interval_ledger,
                "trades": [asdict(t) for t in replayed.market.trades]},
               sort_keys=True, default=str, allow_nan=False).encode()).hexdigest()})
    report["npc_trade_multiday"] = {
        "roster_count": len(small.roster), "trading_start": month_start.isoformat(),
        "delivery_day": delivery.isoformat(), "trades": [asdict(t) | {"delivery_day": t.delivery_day.isoformat()}
                                                        for t in npc_fills],
        "days": days, "midnight_continuity": continuity,
        "settlement": ({**asdict(v6_trade_day), "delivery_day": v6_trade_day.delivery_day.isoformat()}
                       if v6_trade_day else None),
        "delivery_interval_ledger": target_ledger,
        "physical_samples": [compact_row(row) for row in
                             [small.physical.rows[i] for i in (0, 39, 40, 95, 96, 135, 136, 191, 192, 287)]]}

    # Full calendar-month sweep on the same room/physical/settlement engine.
    # The room starts on October 1; its first 40 physical points are committed
    # by start(), then daily progression completes all 31 × 96 points.
    month_end = date(2026, 10, 31)
    calendar = make_room(date(2026, 10, 1), roster_saved=small_roster(),
                         horizon_days=None, training_end_day=month_end, npc=False)
    calendar.start()
    daily_checks = []
    focal = "load_cement_002"
    for expected_day in range(1, 32):
        day = date(2026, 10, expected_day)
        calendar.set_battery_plan("vpp_001", 1. if expected_day % 2 else -1.)
        calendar.advance_day()
        physical_day = calendar.physical.day_rows(day)
        bill = next((item for item in calendar.settlements[focal]
                     if item.delivery_day == day), None)
        daily_checks.append({"day": day.isoformat(), "physical_points": len(physical_day),
                             "ledger_points": sum(row["day"] == day.isoformat()
                                                  for row in calendar.interval_ledger),
                             "focal_v6_points": len(bill.point_rows) if bill else 0,
                             "focal_v6_total_yuan": bill.total_yuan if bill else None,
                             "task_units": calendar.physical.production_state[focal]["task_units"],
                             "produced_units": calendar.physical.production_state[focal]["produced_units"],
                             "remaining_units": calendar.physical.production_state[focal]["remaining_units"]})

    month_row_count = len(calendar.physical.rows)
    month_ledger_count = len(calendar.interval_ledger)
    physical_calendar = [row["day"] for row in calendar.physical.rows]
    ledger_calendar = [row["day"] for row in calendar.interval_ledger]
    date_counts = {day.isoformat(): physical_calendar.count(day.isoformat())
                   for day in (date(2026, 10, d) for d in range(1, 32))}
    ledger_date_counts = {day.isoformat(): ledger_calendar.count(day.isoformat())
                          for day in (date(2026, 10, d) for d in range(1, 32))}
    statement_counts = {actor: len(calendar.settlements[actor]) for actor in calendar.seats
                        if calendar.participants[actor].kind != "retail_customer"}
    v6_daily = all(len(row.point_rows) == 96 for row in calendar.settlements[focal])
    all_resource_equations = True
    boundary_continuity = []
    for previous_index in range(95, month_row_count - 1, 96):
        before, after = calendar.physical.rows[previous_index], calendar.physical.rows[previous_index + 1]
        hydro_before = before["water"]["gen_hydro_001"]["after_m3"]
        hydro_after = after["water"]["gen_hydro_001"]["before_m3"]
        battery_before = before["storage"]["vpp_001"]["after_mwh"]
        battery_after = after["storage"]["vpp_001"]["before_mwh"]
        boundary_continuity.append({"after_day": after["day"],
                                    "hydro_prev_after_m3": hydro_before,
                                    "hydro_next_before_m3": hydro_after,
                                    "battery_prev_after_mwh": battery_before,
                                    "battery_next_before_mwh": battery_after})
        if abs(hydro_before - hydro_after) > 1e-7 or abs(battery_before - battery_after) > 1e-8:
            all_resource_equations = False
    for row in calendar.physical.rows:
        for water in row["water"].values():
            if abs(water["after_m3"] - (water["before_m3"] + water["inflow_m3"] -
                                        water["spill_m3"] - water["release_m3"])) > 1e-5:
                all_resource_equations = False
        for storage in row["storage"].values():
            expected = (storage["before_mwh"] + storage["efficiency"] * storage["charge_mwh"] -
                        storage["discharge_mwh"] / storage["efficiency"])
            if abs(storage["after_mwh"] - expected) > 1e-7:
                all_resource_equations = False
    storage_activity = {
        "charged_mwh": sum(flow["charge_mwh"] for row in calendar.physical.rows
                            for flow in row["storage"].values()),
        "discharged_mwh": sum(flow["discharge_mwh"] for row in calendar.physical.rows
                               for flow in row["storage"].values()),
    }
    final_production = calendar.physical.production_state[focal]
    tasks_added = sum(row["tasks_added_units"].get(focal, 0.) for row in calendar.physical.rows)
    production_balance = (abs(final_production["task_units"] - tasks_added) < 1e-7 and
                          abs(final_production["task_units"] - final_production["produced_units"] -
                              final_production["remaining_units"]) < 1e-7 and
                          all(daily_checks[i]["task_units"] <= daily_checks[i+1]["task_units"] + 1e-7
                              for i in range(30)))
    all_daily_shape = (month_row_count == 31 * 96 and month_ledger_count == 31 * 96 and
                       all(value == 96 for value in date_counts.values()) and
                       all(value == 96 for value in ledger_date_counts.values()) and
                       all(value == 31 for value in statement_counts.values()) and v6_daily)
    check(report, "calendar_month_31_days_2976_points_and_daily_v6", all_daily_shape,
          {"physical_rows": month_row_count, "interval_ledger_rows": month_ledger_count,
           "physical_points_by_day": date_counts, "ledger_points_by_day": ledger_date_counts,
           "settlement_days_by_actor": statement_counts,
           "focal_v6_all_days_96_points": v6_daily})
    check(report, "calendar_month_resources_and_production_balance_across_all_boundaries",
          all_resource_equations and production_balance and len(boundary_continuity) == 30 and
          storage_activity["charged_mwh"] > 0 and storage_activity["discharged_mwh"] > 0,
          {"daily_task_totals": daily_checks, "month_tasks_added_units": tasks_added,
           "final_production_state": final_production,
           "storage_activity": storage_activity,
           "boundary_count": len(boundary_continuity),
           "first_boundary": boundary_continuity[0] if boundary_continuity else None,
           "last_boundary": boundary_continuity[-1] if boundary_continuity else None,
           "all_stepwise_resource_equations": all_resource_equations,
           "production_balance": production_balance})
    check(report, "calendar_month_finishes_at_october_31",
          calendar.finished and calendar.trading_day == month_end and calendar.physical.step == 31 * 96,
          {"finished": calendar.finished, "trading_day": calendar.trading_day.isoformat(),
           "month_end": calendar.month_end.isoformat(), "physical_step": calendar.physical.step})

    with tempfile.TemporaryDirectory(prefix="pr8-causal-month-replay-") as tmp:
        directory = Path(tmp)
        save_room("monthcau0001", calendar, directory=directory)
        replayed_month = load_room("monthcau0001", directory=directory)
    month_replay_same = (replayed_month.physical.rows == calendar.physical.rows and
                         replayed_month.interval_ledger == calendar.interval_ledger and
                         replayed_month.market.events == calendar.market.events and
                         replayed_month.settlements == calendar.settlements and
                         replayed_month.physical.production_state == calendar.physical.production_state and
                         replayed_month.physical.generator_state == calendar.physical.generator_state and
                         replayed_month.physical.batteries == calendar.physical.batteries)
    month_digest = hashlib.sha256(json.dumps(
        {"physical_rows": calendar.physical.rows, "interval_ledger": calendar.interval_ledger,
         "settlements": {actor: [asdict(s) for s in rows]
                         for actor, rows in calendar.settlements.items()}},
        sort_keys=True, default=str, allow_nan=False).encode()).hexdigest()
    check(report, "calendar_month_strict_replay_reconstructs_all_ledgers_and_state",
          month_replay_same,
          {"physical_rows": len(replayed_month.physical.rows),
           "interval_ledger_rows": len(replayed_month.interval_ledger),
           "settled_days_for_focal": len(replayed_month.settlements[focal]),
           "replay_digest": month_digest})
    report["calendar_month"] = {
        "roster_count": len(calendar.roster), "start_day": calendar.start_day.isoformat(),
        "end_day": calendar.month_end.isoformat(), "physical_points": month_row_count,
        "interval_ledger_points": month_ledger_count, "focal_actor": focal,
        "focal_v6_statement_count": len(calendar.settlements[focal]),
        "storage_activity": storage_activity,
        "settlement_days_by_actor": statement_counts,
        "boundary_count": len(boundary_continuity),
        "final_production_state": final_production,
        "replay_exact": month_replay_same, "replay_digest": month_digest,
        "raw_ledger_path": str(OUT / "calendar-month-raw.json")}
    raw_month = {
        "metadata": report["calendar_month"],
        "daily_summary": daily_checks,
        "daily_resource_boundaries": boundary_continuity,
        "storage_activity": storage_activity,
        "interval_ledger": calendar.interval_ledger,
        "focal_v6_statements": [{**asdict(statement), "delivery_day": statement.delivery_day.isoformat()}
                                 for statement in calendar.settlements[focal]],
        "physical_day_samples": [compact_row(calendar.physical.rows[day_index * 96 + 48])
                                  for day_index in range(31)],
    }
    (OUT / "calendar-month-raw.json").write_text(
        json.dumps(raw_month, ensure_ascii=False, indent=2, default=str, allow_nan=False), encoding="utf-8")

    line_result = line_controls()
    wide, unlimited, bound = line_result["wide"], line_result["unlimited"], line_result["binding"]
    wide_same = (abs(wide["flows_mw"]["west-east"] - unlimited["flows_mw"]["west-east"]) < 1e-7 and
                 wide["prices_yuan_per_mwh"] == unlimited["prices_yuan_per_mwh"])
    binding_diff = (abs(bound["flows_mw"]["west-east"]) <= 5.000001 and
                    (abs(bound["unserved_mw"]["east"] - unlimited["unserved_mw"]["east"]) > 1e-5 or
                     bound["prices_yuan_per_mwh"]["east"] != unlimited["prices_yuan_per_mwh"]["east"]))
    check(report, "independent_dc_no_binding_limit_leaves_price_unchanged", wide_same,
          {"capacity_50": wide, "capacity_100": unlimited})
    check(report, "independent_dc_binding_limit_changes_flow_shortage_and_price", binding_diff,
          {"capacity_100": unlimited, "capacity_5": bound})
    report["minimal_line_oracle"] = line_result

    cli = WorldTrainingSession(seed=SEED, delivery_day=date(2026, 10, 3))
    check(report, 'cli_uses_registered_room_authority',
          isinstance(cli.room, TrainingRoom) and cli.market is cli.room.market and
          cli.ledger is cli.room.interval_ledger and len(cli.room.roster) == 1350,
          {'authority': type(cli.room).__name__, 'subjects': len(cli.room.roster)})
    report['legacy_split_baseline'] = {
        'baseline_commit': '5d57b5b',
        'note': 'Historical PR7 separation is verified separately against that actual source tree and HTTP service; current CLI is a TrainingRoom facade, not the historical eight-asset session.'}

    report["result"] = "PASS" if not report["failures"] else "FAIL"
    raw = {"report": report, "full_default_1350": full_evidence}
    path = OUT / "results.json"
    path.write_text(json.dumps(raw, ensure_ascii=False, indent=2, default=str, allow_nan=False), encoding="utf-8")
    print(json.dumps({"result": report["result"], "failures": report["failures"],
                      "checks": {key: row["passed"] for key, row in report["checks"].items()},
                      "full_default_1350": report["full_default_1350"],
                      "npc_trade_multiday": {"roster_count": report["npc_trade_multiday"].get("roster_count"),
                                             "trade_count": len(report["npc_trade_multiday"].get("trades", [])),
                                             "physical_rows": sum(d["rows"] for d in report["npc_trade_multiday"].get("days", [])),
                                             "finished": report["checks"].get("reduced_month_end_reached_and_all_days_settled", {}).get("passed")},
                      "calendar_month": report["calendar_month"],
                      "output": str(path)},
                     ensure_ascii=False, indent=2, default=str))
    if report["failures"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
