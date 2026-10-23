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
    settlement_status: str = "provisional"
    pending_reference_points: int = 0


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



def volume_difference_point(meter, contract, contract_value, price, spot_rules, subject_type="user", base_contract_price=0.0,
                            *, fallback_reference=None, min_contract_price=0.0,
                            max_contract_price=None, reference_phase="provisional", _cost_only=False):
    """Canonical unrounded V6 interval calculation, shared by room and daily bills.

    Inputs use MWh, yuan/kWh and yuan. Physical engines validate their own nodal
    prices before calling this; this helper does not clip a dispatch result.
    """
    import math

    tolerance = 1e-12
    lower_tolerance = tolerance * max(1.0, abs(min_contract_price))
    upper_tolerance = (tolerance * max(1.0, abs(max_contract_price))
                       if max_contract_price is not None else 0.0)
    def valid_price(value):
        try:
            candidate = float(value)
        except (TypeError, ValueError):
            return None
        if (not math.isfinite(candidate) or candidate < min_contract_price - lower_tolerance
                or (max_contract_price is not None and candidate > max_contract_price + upper_tolerance)):
            return None
        return candidate

    is_generator = subject_type != "user"
    own_direction_valid = contract < -1e-9 if is_generator else contract > 1e-9
    contract_price = valid_price(contract_value / (contract * 1000)) if own_direction_valid else None
    price_source = "own_contract" if contract_price is not None else "missing_reference"
    reference = fallback_reference or {}
    if contract_price is None and reference.get("price_yuan_per_kwh") is not None:
        contract_price = valid_price(reference.get("price_yuan_per_kwh"))
        if contract_price is not None:
            price_source = "reference"
    actual_q = -meter if is_generator else meter
    contract_q = max(0.0, -contract if is_generator else contract)
    charge = 0.0
    if subject_type == "exempt_generator" or not spot_rules:
        over_qty = under_qty = charge = 0.0
    else:
        key = "generator" if is_generator else "user"
        over_spec = spot_rules["recovery"][key + "_over"]
        under_spec = spot_rules["recovery"][key + "_under"]
        over_qty = max(contract_q * (1-over_spec["k"])-actual_q, 0.0)
        under_qty = max(actual_q-contract_q * (1+under_spec["k"]), 0.0)
        if contract_price is not None:
            over_spread = contract_price-price if is_generator else price-contract_price
            under_spread = price-contract_price if is_generator else contract_price-price
            charge = 1000*(over_qty*max(over_spread,0)*over_spec["lambda"] + under_qty*max(under_spread,0)*under_spec["lambda"])
    recovery_pending = contract_price is None and (over_qty > 0 or under_qty > 0)
    settlement_status = ("pending_reference" if recovery_pending else
                         "not_required" if subject_type == "exempt_generator" or (over_qty == 0 and under_qty == 0)
                         else reference_phase)
    deviation = (meter-contract)*price*1000
    # NPC hypothetical scoring needs only these two values. Keep exactly the
    # canonical arithmetic above, but avoid allocating a complete audit row for
    # every candidate/scenario/interval. Actual settlement always keeps its row.
    if _cost_only:
        return deviation+contract_value+charge, recovery_pending
    return {"contract_price_yuan_per_kwh":contract_price,"contract_price_source":price_source,
            "price_source":price_source,"settlement_status":settlement_status,
            "recovery_pending":recovery_pending,
            "reference_scope":reference.get("scope"),"reference_version":reference.get("version"),
            "reference_as_of_trade_count":reference.get("as_of_trade_count"),
            "reference_phase":reference_phase,
            "recovery_note":"0 is the known subtotal; recovery remains pending reference price" if recovery_pending else None,
            "spot_energy_yuan":deviation,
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
               with_point_rows: bool = True, *,
               base_contract_values: list[float] | None = None,
               fallback_references: list[dict] | None = None,
               min_contract_price: float = 0.0,
               max_contract_price: float | None = None,
               reference_phase: str = "provisional") -> SettlementResult:
        periods = market.rules.periods_per_day
        divisor = market.rules.points_per_period
        point_count = periods * divisor
        if base_contract_values is not None and len(base_contract_values) != periods:
            raise ValueError("base contract values must have one signed cash value per period")
        if fallback_references is not None and len(fallback_references) != point_count:
            raise ValueError(f"expected {point_count} fallback references")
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
        pending_points = 0
        overall_status = "provisional"
        # Legacy presentation rows round for display. Financial formulas must
        # consume original quantities and prices, including the uniform user
        # reference produced by the shared physical engine.
        contracts = list(base_contract_mwh or [0.0] * periods)
        values = (list(base_contract_values) if base_contract_values is not None else
                  [q * base_contract_price * 1000 for q in contracts])
        for trade in market.trades:
            if trade.delivery_day != delivery_day or agent_id not in (trade.buyer_id, trade.seller_id): continue
            sign = 1 if trade.buyer_id == agent_id else -1
            contracts[trade.period] += sign * trade.quantity_mwh
            values[trade.period] += sign * trade.quantity_mwh * trade.price * 1000
        for row in legacy.point_rows:
            point = row["point"]
            meter = net_consumption_mwh[point]
            price = spot_prices[point]
            period = point // divisor
            contract = contracts[period] / divisor
            contract_value = values[period] / divisor
            reference = fallback_references[point] if fallback_references is not None else None
            calculation = volume_difference_point(meter, contract, contract_value, price,
                                                  self.spot_rules, self.subject_type, base_contract_price,
                                                  fallback_reference=reference,
                                                  min_contract_price=min_contract_price,
                                                  max_contract_price=max_contract_price,
                                                  reference_phase=reference_phase)
            contract_price = calculation["contract_price_yuan_per_kwh"]
            over_qty = calculation["over_contract_exposure_mwh"]
            under_qty = calculation["under_contract_exposure_mwh"]
            charge = calculation["recovery_charge_yuan"]
            if calculation["recovery_pending"]:
                pending_points += 1
                overall_status = "pending_reference"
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
                             "contract_price_yuan_per_kwh": round(contract_price, 6) if contract_price is not None else None,
                             "contract_price_source": calculation["contract_price_source"],
                             "price_source": calculation["price_source"],
                             "settlement_status": calculation["settlement_status"],
                             "recovery_pending": calculation["recovery_pending"],
                             "reference_scope": calculation["reference_scope"],
                             "reference_version": calculation["reference_version"],
                             "reference_as_of_trade_count": calculation["reference_as_of_trade_count"],
                             "reference_phase": calculation["reference_phase"],
                             "recovery_note": calculation["recovery_note"],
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
            overall_status, pending_points,
        )
