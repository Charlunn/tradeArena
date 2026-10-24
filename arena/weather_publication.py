"""Optional content-addressed envelopes for existing simulated public weather.

Derived from one full delivery-day issuance, never a publication command or a
mutable registry. IDs identify content, not permissions or globally unique rooms.
"""
from hashlib import sha256
import json
from math import isfinite

OPTION='immutable-weather-v1'


def _digest(value):
    return sha256(json.dumps(value,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()


def enabled(room):
    value=getattr(room,'physical_options',{}).get('weather_forecast_protocol')
    if value not in (None,OPTION):raise ValueError('unsupported weather forecast protocol')
    return value==OPTION


def rolling_diagnostic(room,forecast):
    """A current rolling view is not a canonical full delivery-day batch."""
    if not enabled(room):return forecast
    return {**forecast,'publication':{'protocol_version':1,'source':'simulation',
        'status':'not_applicable','reason':'rolling_diagnostic_not_delivery_batch'}}


def bind_batch(room,day,forecast):
    if not enabled(room):return forecast
    origin=(day-room.start_day).days*96
    meta={'protocol_version':1,'source':'simulation','visibility':'room_public',
          'time_basis':'room_step_15m','start_day':room.start_day.isoformat(),
          'delivery_day':day.isoformat(),'issued_step':forecast['issued_step'],
          'published_step':forecast['issued_step'],'method':forecast['kind'],
          'target_start_step':origin,'target_end_step_exclusive':origin+96,
          'units':{'solar_factor':'dimensionless','wind_factor':'dimensionless'}}
    points=forecast.get('points',[])
    if not points:
        return {**forecast,'publication':{**meta,'status':'unavailable','reason':forecast['kind']}}
    if (len(points)!=96 or [p.get('step') for p in points]!=list(range(origin,origin+96))
            or forecast['issued_step']>room.physical.step
            or any(type(p.get(k)) not in (int,float) or not isfinite(p[k]) or p[k]<0
                   for p in points for k in ('solar_factor','wind_factor'))):
        raise ValueError('invalid full-day issued weather batch')
    meta.update(status='available',content_sha256=_digest(points))
    meta['publication_id']='weather-v1:'+_digest(meta)
    return {**forecast,'publication':meta}


def references(forecast,baseline):
    """Small immutable references; unversioned legacy remains exactly legacy."""
    current=forecast.get('publication')
    if current is None:return (None,None,None)
    if current.get('protocol_version')!=1:raise ValueError('missing or unsupported weather publication version')
    old=baseline.get('publication')
    if baseline.get('points') and (not old or old.get('protocol_version')!=1):
        raise ValueError('versioned weather decision requires a versioned baseline')
    for data in (forecast,baseline):
        meta=data.get('publication')
        if not meta:continue
        if meta.get('protocol_version')!=1:raise ValueError('unsupported weather publication version')
        if meta.get('status')=='available':
            body={k:v for k,v in meta.items() if k!='publication_id'}
            if (meta.get('content_sha256')!=_digest(data.get('points',[])) or
                    meta.get('publication_id')!='weather-v1:'+_digest(body)):
                raise ValueError('weather publication content identity mismatch')
        elif meta.get('status')!='unavailable' or data.get('points') or meta.get('publication_id'):
            raise ValueError('invalid unavailable weather publication')
    return (current.get('publication_id'),(old or {}).get('publication_id'),current['status'])
