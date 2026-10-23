"""Pure NPC planning boundary: caller supplies only permitted observations.

These are synthetic risk preferences, not fitted participant probabilities.
Scoring uses the same point settlement formula as the simulation. It does not
predict fills, inspect the room, or claim that a quoted plan is an executed hedge.
"""

from dataclasses import dataclass
from math import fsum, isfinite

from tests.reference.settlement_before_compact import volume_difference_point


@dataclass(frozen=True)
class PriceLoadScenario:
    probability: float
    meters_mwh: tuple[float, ...]
    prices_yuan_per_kwh: tuple[float, ...]


@dataclass(frozen=True)
class HedgeObservation:
    side: str
    subject_type: str
    contracts_mwh: tuple[float, ...]
    contract_values_yuan: tuple[float, ...]
    scenarios: tuple[PriceLoadScenario, ...]
    quote_price: float
    quantity_limit_mwh: float
    working_same_side_mwh: float = 0.0
    risk_aversion: float = 0.0
    tail_probability: float = 0.2
    minimum_quantity_mwh: float = 0.001
    fallback_reference_price: float | None = None
    min_contract_price: float = 0.0
    max_contract_price: float = 1.0
    retail_mode: str | None = None
    retail_rate_yuan_per_mwh: float = 0.0


@dataclass(frozen=True)
class HedgeChoice:
    quantity_mwh: float
    expected_cost_yuan: float | None
    tail_cost_yuan: float | None
    objective_yuan: float | None
    reason: str


def upper_tail_mean(costs, tail_probability):
    """Weighted CVaR, including a fractional probability at the boundary."""
    remaining = tail_probability
    terms = []
    for cost, probability in sorted(costs, reverse=True):
        take = min(remaining, probability)
        terms.append(cost * take)
        remaining -= take
        if remaining <= 1e-12:
            break
    if remaining > 1e-9:
        raise ValueError("scenario probabilities do not cover the requested tail")
    return fsum(terms) / tail_probability


def _validate(obs):
    if obs.side not in {"buy", "sell"}:
        raise ValueError("invalid side")
    if obs.subject_type not in {"user", "generator", "exempt_generator"}:
        raise ValueError("invalid settlement subject type")
    n = len(obs.contracts_mwh)
    if n != 4 or len(obs.contract_values_yuan) != n or not obs.scenarios:
        raise ValueError("an hourly plan requires four quarter-hour points")
    scalars = (obs.quote_price, obs.quantity_limit_mwh,
               obs.working_same_side_mwh, obs.risk_aversion,
               obs.tail_probability, obs.minimum_quantity_mwh,
               obs.retail_rate_yuan_per_mwh,
               obs.min_contract_price, obs.max_contract_price,
               *obs.contracts_mwh, *obs.contract_values_yuan)
    if any(not isfinite(x) for x in scalars):
        raise ValueError("nonfinite observation")
    if (obs.quantity_limit_mwh < 0 or obs.working_same_side_mwh < 0 or
            obs.risk_aversion < 0 or not 0 < obs.tail_probability <= 1 or
            obs.minimum_quantity_mwh <= 0 or obs.min_contract_price < 0 or
            not obs.min_contract_price <= obs.quote_price <= obs.max_contract_price):
        raise ValueError("invalid planning bounds")
    if (obs.retail_mode not in {None, "fixed_price", "cost_plus"} or
            obs.retail_rate_yuan_per_mwh < 0 or
            (obs.retail_mode is not None and obs.subject_type != "user")):
        raise ValueError("invalid retail objective")
    if obs.fallback_reference_price is not None and (
            not isfinite(obs.fallback_reference_price) or obs.fallback_reference_price < 0):
        raise ValueError("invalid fallback reference")
    for scenario in obs.scenarios:
        if (len(scenario.meters_mwh) != n or len(scenario.prices_yuan_per_kwh) != n or
                any(not isfinite(x) for x in (scenario.probability,
                    *scenario.meters_mwh, *scenario.prices_yuan_per_kwh)) or
                scenario.probability <= 0 or min(scenario.prices_yuan_per_kwh) < 0):
            raise ValueError("invalid scenario")
    if abs(fsum(s.probability for s in obs.scenarios) - 1.0) > 1e-9:
        raise ValueError("scenario probabilities must sum to one")


def score_hedge(obs: HedgeObservation, quantity_mwh: float, spot_rules) -> HedgeChoice:
    """Evaluate a hypothetical fully filled NEW order, excluding working orders.

    Working orders reserve capacity but are never treated as executed contracts.
    A pending settlement reference yields an explicit unscorable result.
    """
    _validate(obs)
    _validate_recovery(spot_rules)
    return _score_validated(obs, quantity_mwh, spot_rules)


def _validate_recovery(spot_rules):
    if spot_rules:
        for key in ("user_over", "user_under", "generator_over", "generator_under"):
            item = spot_rules["recovery"][key]
            if any(not isfinite(item[name]) or not 0 <= item[name] <= 1 for name in ("k", "lambda")):
                raise ValueError("invalid recovery parameters")


def _score_validated(obs, quantity_mwh, spot_rules):
    """One observation-local evaluation; input validation belongs to the caller."""
    limit = max(0.0, obs.quantity_limit_mwh - obs.working_same_side_mwh)
    if not isfinite(quantity_mwh) or not 0 <= quantity_mwh <= limit + 1e-9:
        raise ValueError("quantity exceeds unreserved planning limit")
    sign = 1 if obs.side == "buy" else -1
    delta = sign * quantity_mwh / 4
    fallback = ({"price_yuan_per_kwh": obs.fallback_reference_price}
                if obs.fallback_reference_price is not None else None)
    costs = []
    operating_losses = []
    point_results = {}  # Per-call only: never share participant observations.
    for scenario in obs.scenarios:
        points = []
        for i in range(4):
            value = obs.contract_values_yuan[i] + delta * obs.quote_price * 1000
            if not isfinite(value):
                raise ValueError("nonfinite hypothetical contract value")
            key = (scenario.meters_mwh[i], obs.contracts_mwh[i] + delta,
                   value, scenario.prices_yuan_per_kwh[i])
            row = point_results.get(key)
            if row is None:
                row = volume_difference_point(*key, spot_rules, obs.subject_type,
                    fallback_reference=fallback, min_contract_price=obs.min_contract_price,
                    max_contract_price=obs.max_contract_price)
                point_results[key] = row
            if row["recovery_pending"]:
                return HedgeChoice(quantity_mwh, None, None, None, "missing_reference")
            if not isfinite(row["total_yuan"]):
                raise ValueError("nonfinite hypothetical settlement")
            points.append(row["total_yuan"])
        cost = fsum(points)
        costs.append((cost, scenario.probability))
        # Ordinary cost-plus procurement is passed through to represented
        # customers. Zero-meter intervals cannot allocate procurement losses;
        # those remain with the retailer, matching retail_contracts.statement.
        # Fixed-price income varies with the same scenario's metered demand.
        # Expected procurement cost remains the customer-service objective in
        # both modes; a pass-through contract never rewards expensive buying.
        loss = cost
        if obs.retail_mode is not None:
            income = fsum(max(0., meter) * obs.retail_rate_yuan_per_mwh
                          for meter in scenario.meters_mwh)
            passed_cost = (fsum(p for p, meter in zip(points, scenario.meters_mwh)
                               if meter > 0)
                           if obs.retail_mode == "cost_plus" else 0.)
            loss = cost - passed_cost - income
        operating_losses.append((loss, scenario.probability))
    mean = fsum(cost * probability for cost, probability in costs)
    tail = upper_tail_mean(costs, obs.tail_probability)
    loss_mean = fsum(loss * probability for loss, probability in operating_losses)
    loss_tail = upper_tail_mean(operating_losses, obs.tail_probability)
    objective = mean + obs.risk_aversion * max(0.0, loss_tail - loss_mean)
    if not all(isfinite(v) for v in (mean, tail, objective)):
        raise ValueError("nonfinite utility score")
    return HedgeChoice(quantity_mwh, mean, tail, objective, "hypothetical_fill")


def choose_hedge(obs: HedgeObservation, spot_rules, *, actions_remaining: int) -> HedgeChoice:
    """Choose a meaningful block rather than repeatedly halving a residual.

    This ranks a bounded candidate set, not a global continuous optimum: CVaR
    crossings and weighted-price recovery can have interior optima. Execution, attention scheduling,
    multi-day action-budget allocation and retries belong to the room adapter.
    """
    _validate(obs)
    _validate_recovery(spot_rules)
    baseline = _score_validated(obs, 0.0, spot_rules)
    if type(actions_remaining) is not int or actions_remaining < 0:
        raise ValueError("invalid action budget")
    if actions_remaining == 0:
        return HedgeChoice(0.0, baseline.expected_cost_yuan, baseline.tail_cost_yuan,
                           baseline.objective_yuan, "quota_exhausted")
    if baseline.objective_yuan is None:
        return baseline
    limit = max(0.0, obs.quantity_limit_mwh - obs.working_same_side_mwh)
    candidates = {0.0, *(limit * fraction for fraction in (.25, .5, .75, 1.0))}
    # Recovery slope changes occur when contracted volume meets a boundary.
    # Include every scenario/point breakpoint, not just an average load target.
    if spot_rules and obs.subject_type != "exempt_generator":
        key = "user" if obs.subject_type == "user" else "generator"
        sign = 1 if obs.side == "buy" else -1
        direction = 1 if key == "user" else -1
        over_k = spot_rules["recovery"][key + "_over"]["k"]
        under_k = spot_rules["recovery"][key + "_under"]["k"]
        for scenario in obs.scenarios:
            for meter, contract in zip(scenario.meters_mwh, obs.contracts_mwh):
                for divisor in (1 + under_k, 1 - over_k):
                    if divisor > 0:
                        target = max(0.0, direction * meter) / divisor
                        quantity = 4 * (direction * target - contract) / sign
                        if 0 < quantity <= limit:
                            candidates.add(quantity)
    choices = [baseline]
    for quantity in sorted(candidates):
        if quantity >= obs.minimum_quantity_mwh:
            choice = _score_validated(obs, quantity, spot_rules)
            if choice.objective_yuan is not None:
                choices.append(choice)
    best = min(choices, key=lambda c: (c.objective_yuan, c.quantity_mwh))
    if baseline.objective_yuan - best.objective_yuan <= 1e-6:
        return HedgeChoice(0.0, baseline.expected_cost_yuan, baseline.tail_cost_yuan,
                           baseline.objective_yuan, "no_economic_improvement")
    return best
