"""Versioned, declarative market parameters.

All price values use yuan/kWh and all order quantities use MWh.
"""

from dataclasses import dataclass
from datetime import date
import json
from math import isfinite
from pathlib import Path


@dataclass(frozen=True)
class MarketRules:
    version: str
    earliest_delivery_offset_days: int
    delivery_until_month_end: bool
    periods_per_day: int
    points_per_period: int
    max_monthly_actions: int
    max_order_quantity_mwh: float
    max_hourly_gross_mwh: float
    trading_weekdays_only: bool
    count_submit: bool
    count_cancel: bool
    direction_lock: str
    fusion_price_min: float
    fusion_price_max: float
    spot_price_min: float
    spot_price_max: float
    matching_priority: str
    execution_price: str
    order_lifetime: str
    initial_user_contract_ratio: float = 0.80
    initial_user_contract_price: float = 0.18
    max_user_contract_to_forecast_ratio: float = 1.50
    recovery_threshold: float = 0.05
    recovery_price_coefficient: float = 1.0

    @classmethod
    def from_dict(cls, data: dict) -> "MarketRules":
        rules = cls(**data)
        for name in ("earliest_delivery_offset_days", "periods_per_day", "points_per_period",
                     "max_monthly_actions"):
            if type(getattr(rules, name)) is not int:
                raise ValueError(f"{name} must be an integer")
        for name in ("delivery_until_month_end", "trading_weekdays_only",
                     "count_submit", "count_cancel"):
            if type(getattr(rules, name)) is not bool:
                raise ValueError(f"{name} must be a boolean")
        for name in ("max_order_quantity_mwh", "max_hourly_gross_mwh",
                     "fusion_price_min", "fusion_price_max", "spot_price_min", "spot_price_max",
                     "initial_user_contract_ratio", "initial_user_contract_price",
                     "max_user_contract_to_forecast_ratio"):
            value = getattr(rules, name)
            if not isinstance(value, (int, float)) or not isfinite(value):
                raise ValueError(f"{name} must be finite")
        if rules.earliest_delivery_offset_days < 1:
            raise ValueError("earliest_delivery_offset_days must be positive")
        if rules.periods_per_day < 1 or 24 % rules.periods_per_day:
            raise ValueError("periods_per_day must divide 24")
        if rules.points_per_period < 1 or 60 % rules.points_per_period:
            raise ValueError("points_per_period must divide 60")
        if rules.max_monthly_actions < 0:
            raise ValueError("max_monthly_actions must be nonnegative")
        if rules.max_order_quantity_mwh <= 0 or rules.max_hourly_gross_mwh < rules.max_order_quantity_mwh:
            raise ValueError("invalid quantity limits")
        if rules.direction_lock not in {"delivery_day_period", "delivery_day", "none"}:
            raise ValueError("unsupported direction_lock")
        if rules.matching_priority not in {"price_time", "time_price"}:
            raise ValueError("unsupported matching priority")
        if rules.execution_price not in {"midpoint", "resting", "incoming"}:
            raise ValueError("unsupported matching rule")
        if rules.order_lifetime not in {"trading_day", "until_cancelled"}:
            raise ValueError("unsupported order lifetime")
        if not 0 <= rules.fusion_price_min <= rules.fusion_price_max:
            raise ValueError("invalid fusion price limits")
        if not 0 <= rules.spot_price_min <= rules.spot_price_max:
            raise ValueError("invalid spot price limits")
        if not 0 <= rules.initial_user_contract_ratio <= 1:
            raise ValueError("invalid initial user contract ratio")
        if not rules.fusion_price_min <= rules.initial_user_contract_price <= rules.fusion_price_max:
            raise ValueError("initial contract price outside fusion limits")
        if rules.max_user_contract_to_forecast_ratio < 1:
            raise ValueError("invalid user contract ceiling")
        for name in ("recovery_threshold", "recovery_price_coefficient"):
            value = getattr(rules, name)
            if type(value) not in (int, float) or not isfinite(value) or not 0 <= value <= 1:
                raise ValueError(f"invalid {name}")
        return rules


def load_rules(path: str | Path) -> MarketRules:
    return MarketRules.from_dict(json.loads(Path(path).read_text(encoding="utf-8")))


def load_rules_for_date(day: date) -> MarketRules:
    """Choose the regulatory snapshot at match start; saved matches retain it."""
    root = Path(__file__).resolve().parent.parent / "config"
    filename = ("qinghai-2026-10-01.json" if day >= date(2026, 10, 1)
                else "qinghai-draft-v0.3.json")
    return load_rules(root / filename)
