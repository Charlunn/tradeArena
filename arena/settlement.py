"""Replaceable settlement boundary.

The included implementation is illustrative and omits Qinghai-specific
recoveries, fees, and other settlement items. It is not a production tariff.
"""

from dataclasses import dataclass
from datetime import date
from typing import Protocol

from .core import Market


@dataclass(frozen=True)
class SettlementResult:
    agent_id: str
    delivery_day: date
    spot_energy_yuan: float
    contract_adjustment_yuan: float
    total_yuan: float
    actual_load_mwh: float = 0.0
    net_contract_mwh: float = 0.0
    over_contract_exposure_mwh: float = 0.0
    under_contract_exposure_mwh: float = 0.0
    point_rows: tuple[dict, ...] = ()
    recovery_charge_yuan: float = 0.0
    settlement_mode: str = "price_difference_illustration"
    spot_only_yuan: float = 0.0


class SettlementPolicy(Protocol):
    def settle(
        self, market: Market, agent_id: str, delivery_day: date,
        spot_prices: list[float], net_consumption_mwh: list[float],
        base_contract_mwh: list[float] | None = None,
        base_contract_price: float = 0.0,
        with_point_rows: bool = True,
    ) -> SettlementResult: ...


class IllustrativeTwoSettlement:
    """Physical net consumption plus financial contract hedge, for demos only."""

    def settle(
        self, market: Market, agent_id: str, delivery_day: date,
        spot_prices: list[float], net_consumption_mwh: list[float],
        base_contract_mwh: list[float] | None = None,
        base_contract_price: float = 0.0,
        with_point_rows: bool = True,
    ) -> SettlementResult:
        point_count = market.rules.periods_per_day * market.rules.points_per_period
        if len(spot_prices) != point_count or len(net_consumption_mwh) != point_count:
            raise ValueError(f"expected {point_count} spot and consumption points")
        if any(not market.rules.spot_price_min <= p <= market.rules.spot_price_max for p in spot_prices):
            raise ValueError("spot price outside configured limits")
        if base_contract_mwh is not None and len(base_contract_mwh) != market.rules.periods_per_day:
            raise ValueError("base contract must have one quantity per period")
        base = list(base_contract_mwh or [0.0] * market.rules.periods_per_day)
        contracts = list(base)
        fusion = [0.0] * market.rules.periods_per_day
        contract_value = [quantity * base_contract_price * 1000 for quantity in base]
        for trade in market.trades:
            if trade.delivery_day != delivery_day or agent_id not in (trade.buyer_id, trade.seller_id):
                continue
            signed_quantity = trade.quantity_mwh if trade.buyer_id == agent_id else -trade.quantity_mwh
            contracts[trade.period] += signed_quantity
            fusion[trade.period] += signed_quantity
            contract_value[trade.period] += signed_quantity * trade.price * 1000
        point_rows = []
        spot_energy = 0.0
        adjustment = 0.0
        for point, (meter, price) in enumerate(zip(net_consumption_mwh, spot_prices)):
            period = point // market.rules.points_per_period
            divisor = market.rules.points_per_period
            spot_cost = meter * price * 1000
            contract_cost = contract_value[period] / divisor
            hedge = contract_cost - contracts[period] / divisor * price * 1000
            spot_energy += spot_cost
            adjustment += hedge
            if with_point_rows:
                point_rows.append({"point": point, "period": period,
                                   "meter_mwh": round(meter, 6),
                                   "spot_price_yuan_per_kwh": round(price, 4),
                                   "base_contract_mwh": round(base[period] / divisor, 6),
                                   "fusion_contract_mwh": round(fusion[period] / divisor, 6),
                                   "net_contract_mwh": round(contracts[period] / divisor, 6),
                                   "spot_energy_yuan": round(spot_cost, 4),
                                   "contract_value_yuan": round(contract_cost, 4),
                                   "contract_adjustment_yuan": round(hedge, 4),
                                   "total_yuan": round(spot_cost + hedge, 4)})
        actual_by_period = [sum(net_consumption_mwh[
            period * market.rules.points_per_period:(period + 1) * market.rules.points_per_period
        ]) for period in range(market.rules.periods_per_day)]
        band = market.rules.recovery_threshold
        over = sum(max(contract - actual * (1 + band), 0)
                   for contract, actual in zip(contracts, actual_by_period))
        under = sum(max(actual * (1 - band) - contract, 0)
                    for contract, actual in zip(contracts, actual_by_period))
        return SettlementResult(
            agent_id, delivery_day, round(spot_energy, 2),
            round(adjustment, 2), round(spot_energy + adjustment, 2),
            round(sum(net_consumption_mwh), 3), round(sum(contracts), 3),
            round(over, 3), round(under, 3), tuple(point_rows),
        )



def volume_difference_point(meter, contract, contract_value, price, spot_rules, subject_type="user", base_contract_price=0.0):
    """Canonical unrounded V6 interval calculation, shared by room and daily bills.

    Inputs use MWh, yuan/kWh and yuan. Physical engines validate their own nodal
    prices before calling this; this helper does not clip a dispatch result.
    """
    contract_price = contract_value / (contract * 1000) if abs(contract) > 1e-9 else base_contract_price
    is_generator = subject_type != "user"
    actual_q = -meter if is_generator else meter
    contract_q = max(0.0, -contract if is_generator else contract)
    if subject_type == "exempt_generator" or not spot_rules:
        over_qty = under_qty = charge = 0.0
    else:
        key = "generator" if is_generator else "user"
        over_spec = spot_rules["recovery"][key + "_over"]
        under_spec = spot_rules["recovery"][key + "_under"]
        over_qty = max(contract_q * (1-over_spec["k"])-actual_q, 0.0)
        under_qty = max(actual_q-contract_q * (1+under_spec["k"]), 0.0)
        over_spread = contract_price-price if is_generator else price-contract_price
        under_spread = price-contract_price if is_generator else contract_price-price
        charge = 1000*(over_qty*max(over_spread,0)*over_spec["lambda"] + under_qty*max(under_spread,0)*under_spec["lambda"])
    deviation = (meter-contract)*price*1000
    return {"contract_price_yuan_per_kwh":contract_price,"spot_energy_yuan":deviation,
            "contract_adjustment_yuan":contract_value,"recovery_charge_yuan":charge,
            "over_contract_exposure_mwh":over_qty,"under_contract_exposure_mwh":under_qty,
            "total_yuan":deviation+contract_value+charge,"spot_only_yuan":meter*price*1000}

class V6VolumeDifferenceSettlement(IllustrativeTwoSettlement):
    """V6 trial quantity difference and subject-level recovery before redistribution.

    Prices are synthetic in the arena. The caller supplies the appropriate
    user uniform or generator node price curve; the same curve is currently
    used for both until nodal SCED inputs exist.
    """

    def __init__(self, spot_rules: dict, subject_type: str = "user"):
        if subject_type not in {"user", "generator", "exempt_generator"}:
            raise ValueError("invalid spot settlement subject type")
        self.spot_rules = spot_rules
        self.subject_type = subject_type

    def settle(self, market: Market, agent_id: str, delivery_day: date,
               spot_prices: list[float], net_consumption_mwh: list[float],
               base_contract_mwh: list[float] | None = None,
               base_contract_price: float = 0.0,
               with_point_rows: bool = True) -> SettlementResult:
        legacy = super().settle(market, agent_id, delivery_day, spot_prices,
                                net_consumption_mwh, base_contract_mwh,
                                base_contract_price, True)
        recovery = self.spot_rules["recovery"]
        contract_yuan = 0.0
        deviation_yuan = 0.0
        charge_yuan = 0.0
        over_mwh = 0.0
        under_mwh = 0.0
        rows = []
        spot_only = 0.0
        # Legacy presentation rows round for display. Financial formulas must
        # consume original quantities and prices, including the uniform user
        # reference produced by the shared physical engine.
        contracts = list(base_contract_mwh or [0.0] * market.rules.periods_per_day)
        values = [q * base_contract_price * 1000 for q in contracts]
        for trade in market.trades:
            if trade.delivery_day != delivery_day or agent_id not in (trade.buyer_id, trade.seller_id): continue
            sign = 1 if trade.buyer_id == agent_id else -1
            contracts[trade.period] += sign * trade.quantity_mwh
            values[trade.period] += sign * trade.quantity_mwh * trade.price * 1000
        for row in legacy.point_rows:
            point = row["point"]
            meter = net_consumption_mwh[point]
            price = spot_prices[point]
            period = point // market.rules.points_per_period
            contract = contracts[period] / market.rules.points_per_period
            contract_value = values[period] / market.rules.points_per_period
            calculation = volume_difference_point(meter, contract, contract_value, price,
                                                  self.spot_rules, self.subject_type, base_contract_price)
            contract_price = calculation["contract_price_yuan_per_kwh"]
            over_qty = calculation["over_contract_exposure_mwh"]
            under_qty = calculation["under_contract_exposure_mwh"]
            charge = calculation["recovery_charge_yuan"]
            deviation = calculation["spot_energy_yuan"]
            spot_only += meter * price * 1000
            contract_yuan += contract_value
            deviation_yuan += deviation
            charge_yuan += charge
            over_mwh += over_qty
            under_mwh += under_qty
            if with_point_rows:
                rows.append({**row,
                             "spot_price_yuan_per_kwh": round(price, 9),
                             "net_contract_mwh": round(contract, 9),
                             "contract_value_yuan": round(contract_value, 9),
                             "settlement_mode": "volume_difference",
                             "contract_price_yuan_per_kwh": round(contract_price, 6),
                             "spot_energy_yuan": round(deviation, 4),
                             "contract_adjustment_yuan": round(contract_value, 4),
                             "recovery_charge_yuan": round(charge, 4),
                             "over_contract_exposure_mwh": round(over_qty, 6),
                             "under_contract_exposure_mwh": round(under_qty, 6),
                             "total_yuan": round(deviation + contract_value + charge, 4)})
        return SettlementResult(
            agent_id, delivery_day, round(deviation_yuan, 2),
            round(contract_yuan, 2),
            round(deviation_yuan + contract_yuan + charge_yuan, 2),
            legacy.actual_load_mwh, legacy.net_contract_mwh,
            round(over_mwh, 3), round(under_mwh, 3), tuple(rows),
            round(charge_yuan, 2), "volume_difference",
            round(spot_only, 2),
        )
