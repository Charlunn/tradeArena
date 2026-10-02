"""Agent boundary: policies see observations and return intents, not market internals."""

from dataclasses import dataclass
from datetime import date
from typing import Protocol


@dataclass(frozen=True)
class VisibleOrder:
    id: int
    side: str
    price: float
    remaining_mwh: float
    own: bool = False


def visible_book(market, agent_id, day, period) -> tuple[VisibleOrder, ...]:
    return tuple(VisibleOrder(o.id, o.side, o.price, o.remaining_mwh, o.agent_id == agent_id)
                 for o in market.orders_for(day, period) if o.status == "open" and o.market_type == "continuous"
                 and o.delivery_day == day and o.period == period)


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
    book: tuple[VisibleOrder, ...] = ()
    max_order_quantity_mwh: float = float("inf")


@dataclass(frozen=True)
class OrderIntent:
    side: str = "buy"
    price: float = 0.0
    quantity_mwh: float = 0.0
    action: str = "submit"
    order_id: int | None = None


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


@dataclass
class AdaptiveAgent:
    """Interpretable baseline, not a trained or equilibrium-guaranteed strategy.

    Reprice stale exposure, stage new volume and wait when existing quotes suffice.
    Only immutable public/own observations cross this boundary.
    """
    side: str
    margin: float = .008
    fraction: float = .4

    def decide(self, observation: Observation) -> list[OrderIntent]:
        if observation.actions_remaining <= 0:
            return [OrderIntent(action="wait")]
        signal = observation.private_expected_spot_price
        target = signal + (-self.margin if self.side == "buy" else self.margin)
        target = max(observation.fusion_price_min, min(observation.fusion_price_max, target))
        own = [o for o in observation.book if o.own and o.side == self.side]
        desired = max(0., observation.private_expected_volume_mwh)
        for order in own:
            if abs(order.price - target) > .008 or sum(o.remaining_mwh for o in own) > desired + 1e-6:
                return [OrderIntent(action="cancel", order_id=order.id)]
        remaining = desired - sum(o.remaining_mwh for o in own)
        if remaining <= .001:
            return [OrderIntent(action="wait")]
        opposite = [o for o in observation.book if not o.own and o.side != self.side]
        if opposite:
            best = min(o.price for o in opposite) if self.side == "buy" else max(o.price for o in opposite)
            # Cross only an economically acceptable visible quote.
            if (self.side == "buy" and best <= target) or (self.side == "sell" and best >= target):
                target = best
        quantity = round(min(remaining * self.fraction, observation.max_order_quantity_mwh), 3)
        if quantity <= 0:
            return [OrderIntent(action="wait")]
        return [OrderIntent(self.side, round(target, 4), quantity)]
