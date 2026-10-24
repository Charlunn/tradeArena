"""Bounded synthetic price beliefs from exactly participant-public information.

Weather coefficients are teaching assumptions, NOT fitted Qinghai estimates.
Use changes from the frozen published DA weather vintage, not an additional
absolute solar discount. No private capacity, controls, future prices or actuals.
"""
from dataclasses import dataclass, asdict
from math import isfinite
from .public_forecast import delivery_forecast, published_notices

METHOD = 'public-weather-delta-v1'


@dataclass(frozen=True)
class PublicBelief:
    method: str
    issued_step: int
    delivery_day: str
    hour: int
    persistence: float
    reference: float
    uncertainty: float
    weather_delta: float
    notice_ids: tuple
    fallback: str | None
    scenario_prices: tuple
    forecast_publication_id: str | None = None
    baseline_publication_id: str | None = None
    forecast_publication_status: str | None = None

    def export(self):
        result=asdict(self)
        for key in ("forecast_publication_id","baseline_publication_id","forecast_publication_status"):
            if result[key] is None:result.pop(key)
        return result


def _weather_hour(points, hour, origin):
    expected = set(range(origin + hour * 4, origin + hour * 4 + 4))
    found = {}
    for p in points:
        if p.get('step') in expected:
            values = (p.get('solar_factor'), p.get('wind_factor'))
            if any(type(x) not in (int, float) or not isfinite(x) or x < 0 for x in values):
                return None
            if p['step'] in found:
                return None
            found[p['step']] = values
    if set(found) != expected:
        return None
    return tuple(sum(v[i] for v in found.values()) / 4 for i in (0, 1))


def calculate_belief(*, persistence, low, high, issued_step, target_day,
                     target_origin, hour, lead_days, forecast, baseline,
                     notices):
    """Pure public-input function, also used for boundary/information audits."""
    if not (isfinite(persistence) and isfinite(low) and isfinite(high) and low <= high):
        raise ValueError('invalid public price reference')
    delta = 0.; fallback = None
    target = (_weather_hour(forecast.get('points', []), hour, target_origin)
              if forecast.get('issued_step') == issued_step else None)
    base = (_weather_hour(baseline.get('points', []), hour, baseline.get('issued_step', -999999))
            if type(baseline.get('issued_step')) is int and baseline['issued_step'] <= issued_step else None)
    if target is None or base is None:
        fallback = 'missing_or_unpublished_weather_vintage'
    else:
        # A drop in renewable availability increases the synthetic price belief.
        # 0.8 is a synthetic weather-response damping factor (not a fitted
        # DA weight; the persistence anchor can be all DA when RT is absent).
        delta = max(-.06, min(.06, .8 * (.12*(base[0]-target[0]) + .08*(base[1]-target[1]))))
    start = target_origin + hour*4; end = start+4
    relevant = []
    risk = 0.; seen = set()
    for e in notices:
        identity = e.get('id')
        if not isinstance(identity, str) or not identity or identity in seen:
            continue
        pub, effective, returned = (e.get(k) for k in ('published_step', 'effective_step', 'expected_return_step'))
        if (any(type(x) is not int for x in (pub, effective, returned)) or pub > issued_step
                or returned <= effective or effective >= end or returned <= start):
            continue  # No known validity end means no invented long-term outage.
        amount = {'thermal_outage': .015, 'cloudy_supply': .01,
                  'line_capacity_reduction': .02}.get(e.get('kind'), 0.)
        if amount:
            seen.add(identity); relevant.append(identity); risk += amount
    uncertainty = min(.06, .006+.002*max(0, lead_days)) + min(.03, risk)
    reference = min(high, max(low, persistence+delta))
    prices = tuple(min(high, max(low, reference+x*uncertainty)) for x in (-1, 0, 1))
    from .weather_publication import references
    publication_refs=references(forecast,baseline)
    return PublicBelief(METHOD, issued_step, target_day, hour, persistence, reference,
                        uncertainty, delta, tuple(sorted(set(relevant))), fallback, prices,*publication_refs)


def public_beliefs(room, day):
    """One common daily projection per physical step, shared by every subject.

    The cache contains public data only. A new step invalidates it, so it is
    bounded by the remaining monthly delivery dates, not number of NPCs.
    """
    version = (room.physical.step, room.trading_day)
    if getattr(room, '_npc_public_belief_version', None) != version:
        room._npc_public_belief_version = version
        room._npc_public_belief_cache = {}
    cache = room._npc_public_belief_cache
    if day not in cache:
        forecast = delivery_forecast(room, day)
        vintage = room.day_ahead_results.get(room.trading_day.isoformat(), {})
        baseline = vintage.get('weather_reference', {}) if vintage.get('published_step', float('inf')) <= room.physical.step else {}
        notices = published_notices(room)
        cache[day] = tuple(calculate_belief(
            persistence=room._public_hour_price_reference(h), low=room.rules.spot_price_min,
            high=room.rules.spot_price_max, issued_step=room.physical.step,
            target_day=day.isoformat(), target_origin=(day-room.start_day).days*96,
            hour=h, lead_days=(day-room.trading_day).days, forecast=forecast,
            baseline=baseline, notices=notices) for h in range(24))
    return cache[day]
