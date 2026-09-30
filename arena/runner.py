"""Offline strategy evaluation through the same rules and opponent market."""

import argparse
from datetime import date
import json
from pathlib import Path
from typing import Mapping

from .agents import AgentPolicy, Observation, ThresholdAgent, visible_book
from .config import MarketRules, load_rules
from .game import GameSession


def run_policy_match(policy: AgentPolicy, rules: MarketRules, start_day: date,
                     seed: int, human_role: str = "industrial_user",
                     scenario_controls: Mapping[str, float] | None = None,
                     production_profile: str | None = None,
                     telemetry_mode: str = "delayed",
                     network_enabled: bool = False) -> dict:
    match = GameSession(rules, start_day, seed, human_role,
                        scenario_controls=scenario_controls,
                        production_profile=production_profile,
                        telemetry_mode=telemetry_mode,
                        network_enabled=network_enabled)
    while not match.finished:
        delivery = match.earliest_delivery
        if delivery is not None and match.market.is_trading_day:
            history = tuple(match.public_spot[max(match.public_spot)]) if match.public_spot else ()
            state = match.snapshot()
            telemetry = state["production_telemetry"] or {}
            grid = state["latest_grid"] or {}
            for period in range(rules.periods_per_day):
                forecast = match.scenario.forecast_hourly_consumption(
                    human_role, delivery, period)
                baseline = match.scenario.contract_baseline_hourly_consumption(
                    human_role, delivery, period)
                position = (baseline * rules.initial_user_contract_ratio
                            + match.market.position_mwh(match.human_id, delivery, period))
                observation = Observation(
                    match.trading_day, delivery, period,
                    position,
                    (rules.max_monthly_actions - match.market.actions_used(match.human_id))
                    if rules.count_submit else 10**9,
                    history, 0.18, max(0, round(forecast - position, 3)),
                    rules.fusion_price_min, rules.fusion_price_max,
                    forecast, telemetry.get("last_observed_mwh"),
                    telemetry.get("as_of_point"), grid.get("congestion"),
                    book=visible_book(match.market, match.human_id, delivery, period),
                    max_order_quantity_mwh=rules.max_order_quantity_mwh,
                )
                for intent in policy.decide(observation):
                    if intent.action == "cancel":
                        match.cancel_human(intent.order_id)
                    elif intent.action == "submit":
                        match.submit_human(intent.side, delivery, period,
                                           intent.price, intent.quantity_mwh)
                    elif intent.action != "wait":
                        raise ValueError("unknown policy action")
        match.advance()
    result = match.snapshot()
    return {
        "rule_version": rules.version, "seed": seed, "role": human_role,
        "scenario_controls": match.scenario_controls,
        "production_profile": production_profile, "telemetry_mode": telemetry_mode,
        "network_enabled": network_enabled,
        "start_day": start_day.isoformat(), "end_day": match.trading_day.isoformat(),
        "actions_used": result["actions_used"],
        "score": result["score"],
        "settled_days": len(result["settlements"]),
        "human_trades": sum(match.human_id in (t.buyer_id, t.seller_id)
                            for t in match.market.trades),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--rules", default="config/qinghai-draft-v0.3.json")
    parser.add_argument("--date", default="2026-10-01")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--bid", type=float, default=0.18)
    parser.add_argument("--scenario-json", help="JSON file with live match scenario controls")
    parser.add_argument("--production-profile", choices=["generic", "polysilicon", "cement", "special_steel", "electrolytic_aluminum"])
    parser.add_argument("--telemetry-mode", choices=["delayed", "iot"], default="delayed")
    parser.add_argument("--network", action="store_true", help="enable three-zone line constraints")
    args = parser.parse_args()
    rules = load_rules(args.rules)
    # Baseline policy: bid at a fixed price; replace with any AgentPolicy.
    policy = ThresholdAgent("buy", margin=0.18 - args.bid)
    controls = json.loads(Path(args.scenario_json).read_text(encoding="utf-8")) if args.scenario_json else None
    result = run_policy_match(policy, rules, date.fromisoformat(args.date), args.seed,
                              scenario_controls=controls,
                              production_profile=args.production_profile,
                              telemetry_mode=args.telemetry_mode,
                              network_enabled=args.network)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
