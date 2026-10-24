"""Participant-visible weather projection; never sample a future actual path."""
from copy import deepcopy
from .physical_world import MAX_FORECAST_POINTS


def _legacy_delivery_forecast(room, target):
    target_step = (target - room.start_day).days * 96
    current = room.physical.step
    if target_step < current:
        return {'issued_step': current, 'kind': 'past_day_no_new_forecast',
                'delivery_day': target.isoformat(), 'points': []}
    if target_step + 96 - current > MAX_FORECAST_POINTS:
        return {'issued_step': current, 'kind': 'beyond_forecast_horizon',
                'delivery_day': target.isoformat(), 'points': [],
                'maximum_lead_points': MAX_FORECAST_POINTS}
    # One monthly projection per issuance, not 29 overlapping long horizons.
    # Each point depends on its lead only, not on the requested horizon length.
    end = max(target_step + 96, (room.month_end - room.start_day).days * 96 + 96)
    end = min(end, current + MAX_FORECAST_POINTS)
    cached = getattr(room, '_public_delivery_weather', None)
    if cached is None or cached['issued_step'] != current or cached['end_step'] < end:
        forecast = room.physical.forecast(end - current)
        cached = {**forecast, 'end_step': end}
        room._public_delivery_weather = cached
    forecast = {k: v for k, v in cached.items() if k != 'end_step'}
    return {**forecast, 'delivery_day': target.isoformat(),
            'points': [dict(p) for p in forecast['points'] if target_step <= p['step'] < target_step + 96]}


def published_notices(room):
    return [deepcopy(e) for e in room.physical.events
            if e.get('published_step', float('inf')) <= room.physical.step]


def delivery_forecast(room, target):
    """One public reader, optionally returning immutable full-day identity."""
    from .weather_publication import bind_batch
    return bind_batch(room,target,_legacy_delivery_forecast(room,target))
