"""Deterministic order book. Agents never change rules or market state directly."""

from collections import defaultdict
from copy import copy, deepcopy
from dataclasses import dataclass
from datetime import date, timedelta
from itertools import count
from math import isfinite

from .config import MarketRules


_COPY_ATOMIC = frozenset((str, int, float, bool, bytes, type(None), date))


def _detached_record(record, memo):
    """Copy mutable record identity while preserving aliases in market indexes."""
    clone = copy(record)
    memo[id(record)] = clone
    state = record.__dict__
    if id(state) in memo:
        detached = memo[id(state)]
    elif all(type(value) in _COPY_ATOMIC for value in state.values()):
        detached = state.copy()
        memo[id(state)] = detached
    else:
        detached = deepcopy(state, memo)
    object.__setattr__(clone, "__dict__", detached)
    # Subclasses are not used by the engine, but must not silently share slots.
    for cls in type(record).__mro__:
        slots = cls.__dict__.get("__slots__", ())
        for slot in (slots,) if isinstance(slots, str) else slots:
            if slot.startswith("__") and not slot.endswith("__"):
                slot = "_" + cls.__name__.lstrip("_") + slot
            if slot not in {"__dict__", "__weakref__"} and hasattr(record, slot):
                object.__setattr__(clone, slot, deepcopy(getattr(record, slot), memo))
    return clone


class MarketError(ValueError):
    pass


@dataclass
class Order:
    id: int
    agent_id: str
    side: str
    delivery_day: date
    period: int
    price: float
    quantity_mwh: float
    remaining_mwh: float
    sequence: int
    submitted_day: date
    status: str = "open"
    market_type: str = "continuous"

    def __deepcopy__(self, memo):
        return _detached_record(self, memo)


@dataclass(frozen=True)
class Trade:
    id: int
    buyer_id: str
    seller_id: str
    delivery_day: date
    period: int
    quantity_mwh: float
    price: float
    buy_order_id: int
    sell_order_id: int

    def __deepcopy__(self, memo):
        if type(self) is Trade and all(type(value) in _COPY_ATOMIC for value in self.__dict__.values()):
            memo[id(self)] = self
            return self
        return _detached_record(self, memo)


class Market:
    def __init__(self, rules: MarketRules, trading_day: date):
        self.rules = rules
        self.trading_day = trading_day
        self.orders: dict[int, Order] = {}
        self.trades: list[Trade] = []
        self.events: list[dict] = []
        self._ids = count(1)
        self._trade_ids = count(1)
        self._sequence = count(1)
        self._actions: dict[tuple[str, int, int], int] = {}
        self._directions: dict[tuple, str] = {}
        self._orders_by_slot = defaultdict(list)
        self._positions = defaultdict(float)
        self._indexed_trades = 0

    def orders_for(self, delivery_day: date, period: int):
        """References to historical orders for one slot, in submission order."""
        return self._orders_by_slot.get((delivery_day, period), ())

    def advance_to(self, day: date) -> None:
        if day <= self.trading_day:
            raise MarketError("trading day must advance")
        if self.rules.order_lifetime == "trading_day":
            self.expire_open_orders()
        else:
            self.expire_open_orders(delivery_on_or_before=day)
        self.trading_day = day
        self.events.append({"type": "advance", "trading_day": day.isoformat()})

    def expire_open_orders(self, delivery_on_or_before: date | None = None) -> None:
        for order in self.orders.values():
            if order.status == "open" and (
                delivery_on_or_before is None or order.delivery_day <= delivery_on_or_before
            ):
                order.status = "expired"
                self.events.append({"type": "expire", "order_id": order.id})

    @classmethod
    def replay(cls, rules: MarketRules, initial_day: date, events: list[dict]) -> "Market":
        """Replay commands and verify every generated event, including trades."""
        market = cls(rules, initial_day)
        for event in events:
            kind = event["type"]
            if kind == "submit":
                market.submit(
                    event["agent_id"], event["side"], date.fromisoformat(event["delivery_day"]),
                    event["period"], event["price"], event["quantity_mwh"],
                    _charge=event.get("charge_action", True),
                    market_type=event.get("market_type", "continuous"),
                )
            elif kind == "auction_clear":
                from .auction import clear_market
                clear_market(market, date.fromisoformat(event["delivery_day"]))
            elif kind == "cancel":
                market.cancel(event["agent_id"], event["order_id"], _charge=event.get("charge_action", True))
            elif kind == "advance":
                market.advance_to(date.fromisoformat(event["trading_day"]))
            elif kind not in {"trade", "expire", "auction_result"}:
                raise MarketError(f"unknown event type: {kind}")
        if market.events != events:
            raise MarketError("replayed event log does not match")
        return market

    def actions_used(self, agent_id: str) -> int:
        key = (agent_id, self.trading_day.year, self.trading_day.month)
        return self._actions.get(key, 0)

    @property
    def is_trading_day(self) -> bool:
        return not self.rules.trading_weekdays_only or self.trading_day.weekday() < 5

    def _charge_action(self, agent_id: str, enabled: bool) -> None:
        if not enabled:
            return
        key = (agent_id, self.trading_day.year, self.trading_day.month)
        used = self._actions.get(key, 0)
        if used >= self.rules.max_monthly_actions:
            raise MarketError("monthly action limit reached")
        self._actions[key] = used + 1

    def submit(
        self, agent_id: str, side: str, delivery_day: date, period: int,
        price: float, quantity_mwh: float, *, _charge: bool = True,
        market_type: str = "continuous",
    ) -> Order:
        if market_type not in {"continuous", "auction"}:
            raise MarketError("unknown market type")
        if market_type == "auction" and any(event["type"] == "auction_clear" and event["delivery_day"] == delivery_day.isoformat() for event in self.events):
            raise MarketError("auction delivery day already cleared")
        if not agent_id:
            raise MarketError("agent_id is required")
        if not self.is_trading_day:
            raise MarketError("market is closed today")
        if side not in {"buy", "sell"}:
            raise MarketError("side must be buy or sell")
        if type(period) is not int or not 0 <= period < self.rules.periods_per_day:
            raise MarketError("invalid delivery period")
        if type(price) not in (int, float) or not isfinite(price) or not self.rules.fusion_price_min <= price <= self.rules.fusion_price_max:
            raise MarketError("price outside fusion limits")
        if type(quantity_mwh) not in (int, float) or not isfinite(quantity_mwh) or quantity_mwh <= 0:
            raise MarketError("quantity_mwh must be positive")
        if quantity_mwh > self.rules.max_order_quantity_mwh:
            raise MarketError("order quantity exceeds limit")
        earliest = self.trading_day + timedelta(days=self.rules.earliest_delivery_offset_days)
        if delivery_day < earliest:
            raise MarketError("delivery day is too early")
        if self.rules.delivery_until_month_end and (
            delivery_day.year != self.trading_day.year or delivery_day.month != self.trading_day.month
        ):
            raise MarketError("delivery must remain in current month")
        direction_key = None
        if self.rules.direction_lock == "delivery_day_period":
            direction_key = (agent_id, self.trading_day, delivery_day, period)
        elif self.rules.direction_lock == "delivery_day":
            direction_key = (agent_id, self.trading_day, delivery_day)
        if direction_key is not None and self._directions.get(direction_key, side) != side:
            raise MarketError("opposite direction already chosen for delivery day and period")
        gross = sum(
            (order.quantity_mwh - order.remaining_mwh)
            + (order.remaining_mwh if order.status == "open" else 0)
            for order in self.orders_for(delivery_day, period)
            if order.agent_id == agent_id and order.delivery_day == delivery_day
            and order.period == period
        )
        if gross + quantity_mwh > self.rules.max_hourly_gross_mwh + 1e-9:
            raise MarketError("hourly gross quantity exceeds limit")
        self._charge_action(agent_id, self.rules.count_submit and _charge)
        if direction_key is not None:
            self._directions[direction_key] = side
        order = Order(
            next(self._ids), agent_id, side, delivery_day, period,
            price, quantity_mwh, quantity_mwh, next(self._sequence), self.trading_day,
        )
        self.orders[order.id] = order
        self._orders_by_slot[(delivery_day, period)].append(order)
        order.market_type = market_type
        self.events.append({
            "type": "submit", "order_id": order.id, "agent_id": agent_id,
            "side": side, "delivery_day": delivery_day.isoformat(), "period": period,
            "price": price, "quantity_mwh": quantity_mwh,
        })
        if not _charge:
            self.events[-1]["charge_action"] = False
        if market_type == "auction":
            self.events[-1]["market_type"] = "auction"
        else:
            self._match(order)
        return order

    def cancel(self, agent_id: str, order_id: int, *, _charge: bool = True) -> None:
        if type(order_id) is not int:
            raise MarketError("invalid order id")
        if not self.is_trading_day:
            raise MarketError("market is closed today")
        order = self.orders.get(order_id)
        if order is None or order.agent_id != agent_id or order.status != "open":
            raise MarketError("order is not cancellable by this agent")
        self._charge_action(agent_id, self.rules.count_cancel and _charge)
        order.status = "cancelled"
        self.events.append({"type": "cancel", "order_id": order_id, "agent_id": agent_id})
        if not _charge:
            self.events[-1]["charge_action"] = False

    def submit_batch(self, agent_id: str, declarations: list[dict]) -> list[Order]:
        """One day's distinct periods, one action, with an in-place undo journal.

        The enclosing room serializes mutations. Only this batch's books can
        change; do not deepcopy the entire month for every NPC declaration.
        Existing Order references retain their identity on success and rollback.
        """
        if not isinstance(declarations, list) or not 1 <= len(declarations) <= 24:
            raise MarketError("batch requires 1 through 24 declarations")
        days = {item["delivery_day"] for item in declarations}
        periods = [item["period"] for item in declarations]
        if len(days) != 1 or len(set(periods)) != len(periods):
            raise MarketError("batch requires one delivery day and unique periods")
        if any(type(period) is not int for period in periods):
            raise MarketError("invalid delivery period")
        slots = [(item["delivery_day"], item["period"]) for item in declarations]
        lengths = {slot: len(self._orders_by_slot.get(slot, ())) for slot in slots}
        prior_orders = [(order, order.remaining_mwh, order.status)
                        for slot in slots for order in self._orders_by_slot.get(slot, ())
                        if order.status == "open"]
        action_key = (agent_id, self.trading_day.year, self.trading_day.month)
        previous_action = self._actions.get(action_key)
        directions = {(agent_id, self.trading_day, item["delivery_day"], item["period"])
                      if self.rules.direction_lock == "delivery_day_period" else
                      (agent_id, self.trading_day, item["delivery_day"])
                      for item in declarations}
        previous_directions = {key: self._directions.get(key) for key in directions}
        counters = (copy(self._ids), copy(self._trade_ids), copy(self._sequence))
        trade_length, event_length = len(self.trades), len(self.events)
        try:
            return [self.submit(agent_id, item["side"], item["delivery_day"], item["period"],
                                item["price"], item["quantity_mwh"], _charge=index == 0)
                    for index, item in enumerate(declarations)]
        except BaseException:
            # Also restore an order inserted before a matching exception.
            for slot, length in lengths.items():
                orders = self._orders_by_slot.get(slot, [])
                for order in orders[length:]:
                    self.orders.pop(order.id, None)
                del orders[length:]
                if not orders:
                    self._orders_by_slot.pop(slot, None)
            for order, remaining, status in prior_orders:
                order.remaining_mwh, order.status = remaining, status
            del self.trades[trade_length:]
            del self.events[event_length:]
            self._positions.clear()
            self._indexed_trades = 0
            self._ids, self._trade_ids, self._sequence = counters
            if previous_action is None:
                self._actions.pop(action_key, None)
            else:
                self._actions[action_key] = previous_action
            for key, previous in previous_directions.items():
                if previous is None:
                    self._directions.pop(key, None)
                else:
                    self._directions[key] = previous
            raise

    def _match(self, incoming: Order) -> None:
        if incoming.market_type != "continuous":
            return
        opposite = "sell" if incoming.side == "buy" else "buy"
        while incoming.remaining_mwh > 1e-9:
            candidates = [
                order for order in self.orders_for(incoming.delivery_day, incoming.period)
                if order.id != incoming.id and order.status == "open"
                and order.market_type == "continuous"
                and order.agent_id != incoming.agent_id and order.side == opposite
                and order.delivery_day == incoming.delivery_day and order.period == incoming.period
                and (incoming.price >= order.price if incoming.side == "buy" else order.price >= incoming.price)
            ]
            if not candidates:
                break
            if self.rules.matching_priority == "time_price":
                resting = min(candidates, key=lambda order: order.sequence)
            elif incoming.side == "buy":
                resting = min(candidates, key=lambda order: (order.price, order.sequence))
            else:
                resting = min(candidates, key=lambda order: (-order.price, order.sequence))
            quantity = min(incoming.remaining_mwh, resting.remaining_mwh)
            buyer = incoming if incoming.side == "buy" else resting
            seller = incoming if incoming.side == "sell" else resting
            if self.rules.execution_price == "resting":
                trade_price = resting.price
            elif self.rules.execution_price == "incoming":
                trade_price = incoming.price
            else:
                trade_price = (buyer.price + seller.price) / 2
            trade = Trade(
                next(self._trade_ids), buyer.agent_id, seller.agent_id,
                incoming.delivery_day, incoming.period, quantity,
                round(trade_price, 6), buyer.id, seller.id,
            )
            self.trades.append(trade)
            self.events.append({
                "type": "trade", "trade_id": trade.id, "buyer_id": trade.buyer_id,
                "seller_id": trade.seller_id, "delivery_day": trade.delivery_day.isoformat(),
                "period": trade.period, "quantity_mwh": quantity, "price": trade.price,
            })
            for order in (incoming, resting):
                order.remaining_mwh = round(order.remaining_mwh - quantity, 9)
                if order.remaining_mwh <= 1e-9:
                    order.remaining_mwh = 0.0
                    order.status = "filled"

    def position_mwh(self, agent_id: str, delivery_day: date, period: int) -> float:
        # Both continuous and auction matching append to the same trade ledger.
        # Index that append-only ledger lazily so both paths remain identical.
        if self._indexed_trades > len(self.trades):
            self._positions.clear()
            self._indexed_trades = 0
        for trade in self.trades[self._indexed_trades:]:
            self._positions[(trade.buyer_id, trade.delivery_day, trade.period)] += trade.quantity_mwh
            self._positions[(trade.seller_id, trade.delivery_day, trade.period)] -= trade.quantity_mwh
        self._indexed_trades = len(self.trades)
        return self._positions[(agent_id, delivery_day, period)]
