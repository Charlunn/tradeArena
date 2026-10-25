"""Opt-in forward-only NPC inputs. Not a user observation or reconstructed history."""
import json
from hashlib import sha256
OPTION='npc_forecast_evidence'

def selected(room,actor):
    raw=room.physical_options.get(OPTION)
    return bool(raw and raw['actor_id']==actor and room.record_decisions)

def validate(room):
    raw=room.physical_options.get(OPTION)
    if raw is None:return
    if (not isinstance(raw,dict) or set(raw)!={'protocol_version','actor_id'} or
        type(raw['protocol_version']) is not int or raw['protocol_version']!=1 or
        not isinstance(raw['actor_id'],str) or raw['actor_id'] not in room.participants or
        room.participants[raw['actor_id']].kind!='retailer'):
        raise ValueError('forecast evidence requires protocol1 and one existing retailer')

def capture(room,actor,day,assessments):
    """Use only values already passed to the scorer; do not query a forecast here."""
    loads=[];prices=[];beliefs=[];periods=[]
    def intern(table,value):
        if value not in table:table.append(value)
        return table.index(value)
    for assessment in assessments:
        observation=assessment.get('observation');li=pi=bi=None
        if observation:
            li=intern(loads,list(observation.scenarios[1].meters_mwh))
            pi=intern(prices,[s.prices_yuan_per_kwh[0] for s in observation.scenarios])
            belief=assessment.get('public_belief',{})
            bi=intern(beliefs,{k:belief[k] for k in ('method','issued_step','forecast_publication_id','baseline_publication_id','forecast_publication_status','fallback') if k in belief})
        periods.append([assessment['period'],assessment.get('planned_meter_mwh'),li,pi,bi,assessment['reason']])
    body={'schema_version':1,'source':'synthetic_training','origin':'model_consumed_at_decision_not_user_view',
        'room_id':room.room_id,'actor_id':actor,'as_of_step':room.physical.step,'target_day':day.isoformat(),
        'load_source':'planned_meter_points_consumed_by_hedge_scorer','price_source':'actor_adjusted_hedge_scenarios',
        'time_basis':'room_step_15m','algorithm':'enterprise-decisions-v2',
        'weather_protocol':room.physical_options.get('weather_forecast_protocol'),
        'batch_identity_status':'versioned_if_consumed' if room.physical_options.get('weather_forecast_protocol') else 'unversioned',
        'period_columns':['hour','planned_hour_mwh','load_vector','price_vector','belief_ref','reason'],
        'load_vectors_mwh':loads,'price_vectors_yuan_per_kwh':prices,'belief_refs':beliefs,
        'scenario_probabilities':[.2,.6,.2],'load_multipliers':[.9,1.,1.1],'periods':periods,
        'missing_semantics':'null index means not consumed; absent historical evidence remains unknown'}
    body['evidence_id']='forecast-evidence-v1:'+sha256(json.dumps(body,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()
    return body
