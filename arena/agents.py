"""Agent boundary: policies see observations and return intents, not market internals."""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal, ROUND_CEILING, ROUND_FLOOR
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
        own = [o for o in observation.book if o.own and o.side == self.side]
        # Decide economic feasibility BEFORE clipping to the market price band.
        # Otherwise a seller expecting scarce spot is forced to sell at the cap.
        impossible = ((self.side == "buy" and target < observation.fusion_price_min) or
                      (self.side == "sell" and target > observation.fusion_price_max))
        if impossible:
            return [OrderIntent(action="cancel", order_id=own[0].id)] if own else [OrderIntent(action="wait")]
        target = max(observation.fusion_price_min, min(observation.fusion_price_max, target))
        desired = max(0., observation.private_expected_volume_mwh)
        for order in own:
            uneconomic = (self.side == "buy" and order.price > target) or (self.side == "sell" and order.price < target)
            if uneconomic or abs(order.price - target) > .008 or sum(o.remaining_mwh for o in own) > desired + 1e-6:
                return [OrderIntent(action="cancel", order_id=order.id)]
        remaining = desired - sum(o.remaining_mwh for o in own)
        if remaining <= .001:
            return [OrderIntent(action="wait")]
        # Keep the economic limit so a large incoming order can consume every
        # acceptable price level, in the matching engine's price-time order.
        quantity = round(min(remaining * self.fraction, observation.max_order_quantity_mwh), 3)
        if quantity <= 0:
            return [OrderIntent(action="wait")]
        price = float(Decimal(str(target)).quantize(Decimal("0.0001"), rounding=ROUND_FLOOR if self.side == "buy" else ROUND_CEILING))
        return [OrderIntent(self.side, price, quantity)]
