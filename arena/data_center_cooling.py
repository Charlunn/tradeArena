"""Opt-in, room-frozen synthetic temperature inputs; not calibrated cooling physics.

One existing data-center client. No external feed, publication commands, hidden
fallback, thermal inertia or optimal control. Actuals are used by dispatch only.
"""
from copy import deepcopy
from hashlib import sha256
import json
from math import isfinite

OPTION='data_center_cooling'
UNITS={'temperature':'degC','power':'MW','response':'MW/degC'}


def _number(value):
    if type(value) not in (int,float) or not isfinite(value):raise ValueError('cooling inputs must be finite numbers')
    return float(value)


def _integer(value):
    if type(value) is not int or value<0:raise ValueError('invalid temperature step')
    return value


def build(world,raw,points=None):
    if raw is None:return None
    if isinstance(raw,dict) and set(raw)=={'enabled'} and raw['enabled'] is False:return None
    return DataCenterCooling(world,raw,points)


class DataCenterCooling:
    def __init__(self,world,raw,points):
        if not isinstance(raw,dict) or raw.get('enabled') is not True or type(raw.get('protocol_version')) is not int or raw.get('protocol_version')!=1 or raw.get('source')!='training_assumption' or raw.get('units')!=UNITS:
            raise ValueError('explicit synthetic cooling protocol/source/units required')
        allowed={'enabled','protocol_version','source','units','client_id','reference_celsius','reference_cooling_mw','response_mw_per_celsius','max_cooling_mw','forecast_batches','actual_celsius'}
        if set(raw)!=allowed:raise ValueError('missing or unknown cooling configuration fields')
        self.world=world;self.client_id=raw['client_id']
        if not isinstance(self.client_id,str):raise ValueError('invalid cooling client')
        model=world.production.get(self.client_id)
        if model is None or model.profile_id!='data_center' or model.profile['flex_hours']!=24:raise ValueError('cooling requires one existing continuous data-center client')
        client=next(p for p in world.roster if p.id==self.client_id)
        owner=next((p for p in world.roster if p.id==client.retailer_id),None)
        if client.kind!='retail_customer' or owner is None or owner.kind!='retailer' or self.client_id not in owner.client_ids:
            raise ValueError('cooling client must belong to its existing retailer')
        self.reference=_number(raw['reference_celsius']);self.base=_number(raw['reference_cooling_mw']);self.response=_number(raw['response_mw_per_celsius']);self.maximum=_number(raw['max_cooling_mw'])
        rated=model.profile['rated_mw']*model.load_factor
        if not 0<=self.base<rated or not 0<=self.base<=self.maximum or self.response<0:raise ValueError('invalid cooling/IT power bounds')
        self.it_fraction=(rated-self.base)/rated;self.it_reference_mw=rated-self.base
        self.energy_enabled=bool(self.base or (self.response and self.maximum))
        actual=raw['actual_celsius']
        if not isinstance(actual,list) or not actual or len(actual)%96 or (points is not None and len(actual)!=points):raise ValueError('complete actual temperature horizon required')
        self._actual=tuple(_number(t) for t in actual);self.points=len(actual)
        batches=raw['forecast_batches']
        if not isinstance(batches,list) or not batches:raise ValueError('initial temperature forecast required')
        self.batches=[];issued=set()
        for b in batches:
            if not isinstance(b,dict) or set(b)!={'issued_step','target_start_step','celsius'}:raise ValueError('invalid temperature batch fields')
            at=_integer(b['issued_step']);start=_integer(b['target_start_step']);values=b['celsius']
            if at in issued or at>=self.points or start<at or not isinstance(values,list) or not values or start+len(values)>self.points:raise ValueError('invalid/ambiguous temperature issuance window')
            issued.add(at);values=tuple(_number(t) for t in values)
            body={'protocol_version':1,'source':'training_assumption','units':UNITS,
                  'start_day':world.start_day.isoformat(),'time_basis':'room_step_15m','visibility':'room_public',
                  'client_id':self.client_id,'issued_step':at,'target_start_step':start,'celsius':values}
            identity='temperature-v1:'+sha256(json.dumps(body,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()
            self.batches.append((at,start,values,identity))
        self.batches=tuple(sorted(self.batches))
        if not any(at==0 and start==0 and len(values)==self.points for at,start,values,_ in self.batches):raise ValueError('initial published forecast must cover training horizon')
        for value in self._actual:self.power(value)
        for _,_,values,_ in self.batches:
            for value in values:self.power(value)

    def power(self,temperature):
        value=self.base+self.response*(_number(temperature)-self.reference)
        if not isfinite(value):raise ValueError('nonfinite cooling response')
        return min(self.maximum,max(0.,value))

    def forecast(self,target):
        if type(target) is not int or not 0<=target<self.points:raise ValueError('temperature forecast outside configured horizon')
        for issued,start,values,identity in reversed(self.batches):
            if issued<=self.world.step and start<=target<start+len(values):
                return {'temperature_celsius':values[target-start],'publication_id':identity,'issued_step':issued,'target_step':target,'source':'training_assumption','protocol_version':1}
        raise ValueError('no published temperature forecast')

    def actual(self):
        if not 0<=self.world.step<len(self._actual):raise ValueError('actual temperature missing at current dispatch point')
        return self._actual[self.world.step]

    def references(self,day):
        start=(day-self.world.start_day).days*96
        points=[self.forecast(i) for i in range(start,start+96)]
        return {'source':'training_assumption','protocol_version':1,'client_id':self.client_id,'units':dict(UNITS),
                'publication_ids':sorted({p['publication_id'] for p in points}),
                'as_of_step':self.world.step,'reference_cooling_mw':self.base,'max_cooling_mw':self.maximum,
                'it_reference_mw':self.it_reference_mw,'model':'bounded_instantaneous_linear_no_thermal_feedback'}

    def for_actor(self,actor,day):
        if actor.id==self.client_id or self.client_id in actor.client_ids:return self.references(day)
        return None


def public_options(options,step):
    """Configuration APIs never disclose the future actual tape or unpublished inputs.

    Private authoritative save files retain all frozen inputs for exact replay.
    """
    raw=options.get(OPTION)
    if isinstance(raw,dict) and raw.get('enabled') is True:
        result={k:deepcopy(v) for k,v in options.items() if k!=OPTION}
        safe={k:deepcopy(v) for k,v in raw.items() if k not in {'actual_celsius','forecast_batches'}}
        safe['forecast_batches']=[{'issued_step':b['issued_step'],'target_start_step':b['target_start_step'],
                                  'celsius':list(b['celsius'])} for b in raw['forecast_batches'] if b['issued_step']<=step]
        safe['actual_visibility']='committed_physical_rows_only';result[OPTION]=safe
        return result
    return deepcopy(options)
