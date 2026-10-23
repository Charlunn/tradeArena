"""Canonical full-row reference frozen at25eb31a; independently retained for equivalence."""
def volume_difference_point(meter, contract, contract_value, price, spot_rules, subject_type="user", base_contract_price=0.0,
                            *, fallback_reference=None, min_contract_price=0.0,
                            max_contract_price=None, reference_phase="provisional"):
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
