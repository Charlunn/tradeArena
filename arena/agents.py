"""Agent boundary: policies see observations and return intents, not market internals."""

from dataclasses import dataclass
from datetime import date
from typing import Protocol


@dataclass(frozen=True)
class Observation:
    trading_day: date
    delivery_day: date
    period: int
    own_position_mwh: float
    actions_remaining: int
    public_spot_history: tuple[float, ...]
    private_expected_spot_price: float
    private_expected_volume_mwh: float
    fusion_price_min: float
    fusion_price_max: float
    load_forecast_mwh: float | None = None
    load_telemetry_mwh: float | None = None
    telemetry_as_of_point: int | None = None
    grid_congested: bool | None = None


@dataclass(frozen=True)
class OrderIntent:
    side: str
    price: float
    quantity_mwh: float


class AgentPolicy(Protocol):
    def decide(self, observation: Observation) -> list[OrderIntent]: ...


@dataclass
class ThresholdAgent:
    """Cheap, deterministic baseline agent; replace with any model adapter."""

    side: str
    margin: float = 0.015

    def decide(self, observation: Observation) -> list[OrderIntent]:
        if observation.actions_remaining <= 0 or observation.private_expected_volume_mwh <= 0:
            return []
        price = observation.private_expected_spot_price
        if self.side == "buy":
            price = price - self.margin
        elif self.side == "sell":
            price = price + self.margin
        else:
            raise ValueError("unknown agent side")
        price = max(observation.fusion_price_min, min(observation.fusion_price_max, price))
        return [OrderIntent(self.side, round(price, 4), observation.private_expected_volume_mwh)]
