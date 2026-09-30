"""One reproducible synthetic match; no live market data or API calls."""

from datetime import date, timedelta
import json
from pathlib import Path

from .agents import Observation, ThresholdAgent
from .config import load_rules
from .core import Market
from .settlement import IllustrativeTwoSettlement


def run_demo(rule_path: str | Path) -> dict:
    rules = load_rules(rule_path)
    trading_day = date(2026, 9, 1)
    delivery_day = trading_day + timedelta(days=rules.earliest_delivery_offset_days)
    market = Market(rules, trading_day)
    agents = {
        "industrial_user": (ThresholdAgent("buy", margin=0.0), 0.20, 10.0),
        "retailer": (ThresholdAgent("buy", margin=0.0), 0.19, 5.0),
        "hydro": (ThresholdAgent("sell", margin=0.0), 0.16, 4.0),
        "thermal": (ThresholdAgent("sell", margin=0.0), 0.18, 3.0),
        "solar": (ThresholdAgent("sell", margin=0.0), 0.12, 4.0),
        "wind": (ThresholdAgent("sell", margin=0.0), 0.15, 2.0),
    }
    for period in range(rules.periods_per_day):
        for agent_id, (policy, expected_spot, expected_volume) in agents.items():
            observation = Observation(
                trading_day, delivery_day, period,
                market.position_mwh(agent_id, delivery_day, period),
                rules.max_monthly_actions - market.actions_used(agent_id),
                (), expected_spot, expected_volume,
                rules.fusion_price_min, rules.fusion_price_max,
            )
            for intent in policy.decide(observation):
                market.submit(agent_id, intent.side, delivery_day, period,
                              intent.price, intent.quantity_mwh)
    # Synthetic prices and demand are only to exercise the settlement interface.
    spot_prices = [0.10 if 9 <= point // rules.points_per_period < 17 else 0.24
                   for point in range(rules.periods_per_day * rules.points_per_period)]
    actual_user_load = [2.5] * len(spot_prices)
    settlement = IllustrativeTwoSettlement().settle(
        market, "industrial_user", delivery_day, spot_prices, actual_user_load,
    )
    return {
        "rule_version": rules.version,
        "trading_day": trading_day.isoformat(),
        "delivery_day": delivery_day.isoformat(),
        "orders": len(market.orders),
        "trades": len(market.trades),
        "traded_mwh": round(sum(trade.quantity_mwh for trade in market.trades), 3),
        "industrial_user_actions": market.actions_used("industrial_user"),
        "illustrative_user_settlement_yuan": settlement.total_yuan,
        "events": market.events,
    }


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--rules", default="config/qinghai-draft-v0.3.json")
    parser.add_argument("--output", help="save an event log JSON")
    args = parser.parse_args()
    result = run_demo(args.rules)
    summary = {key: value for key, value in result.items() if key != "events"}
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    if args.output:
        Path(args.output).write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
