"""Synthetic call auction: price/time priority, no self trade, uniform marginal price."""
from datetime import date, timedelta
from .core import MarketError, Trade

RULE_LABEL = "合成训练规则：买高卖低、同价先报优先、禁止自成交、边际买卖报价中点统一价"


def clear_market(market, delivery_day: date) -> list[dict]:
    earliest = market.trading_day + timedelta(days=market.rules.earliest_delivery_offset_days)
    if delivery_day < earliest or (market.rules.delivery_until_month_end and
            (delivery_day.year, delivery_day.month) != (market.trading_day.year, market.trading_day.month)):
        raise MarketError("auction delivery day outside open trading window")
    if any(e["type"] == "auction_clear" and e["delivery_day"] == delivery_day.isoformat() for e in market.events):
        raise MarketError("auction delivery day already cleared")
    selected = [o for o in market.orders.values() if o.market_type == "auction"
                and o.status == "open" and o.delivery_day == delivery_day]
    if not selected:
        raise MarketError("no active auction declarations")
    market.events.append({"type": "auction_clear", "delivery_day": delivery_day.isoformat()})
    results = []
    for period in sorted({o.period for o in selected}):
        orders = [o for o in selected if o.period == period]
        buys = sorted((o for o in orders if o.side == "buy"), key=lambda o: (-o.price, o.sequence))
        sells = sorted((o for o in orders if o.side == "sell"), key=lambda o: (o.price, o.sequence))
        remaining = {o.id: o.remaining_mwh for o in orders}
        fills = []
        lower, upper = float("-inf"), float("inf")
        while True:
            pair = next(((b, s) for b in buys for s in sells
                         if remaining[b.id] > 1e-9 and remaining[s.id] > 1e-9
                         and b.agent_id != s.agent_id
                         and max(lower, s.price) <= min(upper, b.price)), None)
            if pair is None:
                break
            buy, sell = pair
            quantity = min(remaining[buy.id], remaining[sell.id])
            remaining[buy.id] = round(remaining[buy.id] - quantity, 9)
            remaining[sell.id] = round(remaining[sell.id] - quantity, 9)
            lower, upper = max(lower, sell.price), min(upper, buy.price)
            fills.append((buy, sell, quantity))
        price = round((lower + upper) / 2, 6) if fills else None
        for buy, sell, quantity in fills:
            trade = Trade(next(market._trade_ids), buy.agent_id, sell.agent_id,
                          delivery_day, period, quantity, price, buy.id, sell.id)
            market.trades.append(trade)
            market.events.append({"type": "trade", "trade_id": trade.id,
                "buyer_id": trade.buyer_id, "seller_id": trade.seller_id,
                "delivery_day": delivery_day.isoformat(), "period": period,
                "quantity_mwh": quantity, "price": price})
        for order in orders:
            order.remaining_mwh = remaining[order.id]
            order.status = "filled" if remaining[order.id] <= 1e-9 else "expired"
            if order.status == "expired":
                market.events.append({"type": "expire", "order_id": order.id})
        result = {"type": "auction_result", "delivery_day": delivery_day.isoformat(),
                  "period": period, "price": price,
                  "quantity_mwh": round(sum(q for _, _, q in fills), 9)}
        market.events.append(result)
        results.append(result)
    return results


def snapshot(room, seat_id=None, is_host=False, delivery_day=None):
    orders = [o for o in room.market.orders.values() if o.market_type == "auction"]
    return {"rule_label": RULE_LABEL,
            "delivery_days": sorted({o.delivery_day.isoformat() for o in orders}),
            "orders": [{**room._order(o), "market_type": "auction"} for o in orders
                       if (is_host or o.agent_id == seat_id)
                       and (delivery_day is None or o.delivery_day == delivery_day)],
            "results": [e for e in room.market.events if e["type"] == "auction_result"
                        and (delivery_day is None or e["delivery_day"] == delivery_day.isoformat())]}
