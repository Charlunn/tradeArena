"""Isolated cross-day attendance balancing with exact baseline pool/size quotas.

Same-context restore/replay only. No default archive compatibility promise.
Only prior legally assessable days count; no forecasts, books or future outcomes.
"""
import argparse
from collections import Counter, defaultdict
from contextlib import contextmanager
from datetime import date, timedelta
from hashlib import sha256
import inspect
import json
from math import isfinite
from pathlib import Path
import sys
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from scripts import check_market_outcomes as outcomes
hour=outcomes.hour
ORIGINAL=hour.room_module.TrainingRoom._active_ai
SOURCE_PIN='14915b74d1609ba5626e7a8a6e8ab61fb0677fe33079ca784ce87f64b3518853'


def digest(value):
    return sha256(json.dumps(value,sort_keys=True,separators=(',',':')).encode()).hexdigest()


def freeze(room):
    rows=tuple(sorted((r.id,r.archetype if r.kind in ('generator','industrial') else r.kind,
        r.size,r.size_weight,r.claimable,room.seats[r.id].is_human) for r in room.roster))
    quotas=tuple(sorted(room.roster_settings['ai_daily_quota'].items()))
    if len({r[0] for r in rows})!=len(rows) or any(not isfinite(r[3]) or r[3]<=0 for r in rows):
        raise ValueError('invalid frozen roster')
    if any(type(v) is not int or v<0 for _,v in quotas) or 'industrial_per_sector' not in dict(quotas):
        raise ValueError('invalid quotas')
    return (rows,quotas,room.seed,room.start_day,room.training_end_day,
            room.rules.trading_weekdays_only,room.rules.earliest_delivery_offset_days)


def legal_day(day,end,weekdays,offset):
    ceiling=date(day.year+(day.month==12),day.month%12+1,1)-timedelta(days=1)
    return (not weekdays or day.weekday()<5) and day+timedelta(days=offset)<=min(end,ceiling)


def schedule(frozen, through, mode):
    if mode not in ('balanced','baseline'):
        raise ValueError('invalid attendance mode')
    rows,quotas,seed,start,end,weekdays,offset=frozen
    if not start<=through<=end or type(offset) is not int or offset<0:
        raise ValueError('invalid schedule date or delivery offset')
    quota=dict(quotas); pools=defaultdict(list)
    for row in rows:
        if row[4] and not row[5]:pools[row[1]].append(row)
    counts=Counter(); daily=[]
    day=start
    while day<=through:
        if legal_day(day,end,weekdays,offset):
            layers=[]; selected=[]; baseline=[]; priors={}
            for pool,members in sorted(pools.items()):
                scores={r[0]:hour.ORIGINAL_RNG(seed,day,r[0],'activity').random()/max(r[3],.1)**.5 for r in members}
                ranked=sorted(members,key=lambda r:(scores[r[0]],r[0]))
                old=ranked[:quota.get(pool,quota['industrial_per_sector'])]
                baseline.extend(r[0] for r in old)
                sizes=Counter(r[2] for r in old)
                for size,n in sorted(sizes.items()):
                    eligible=[r for r in ranked if r[2]==size]
                    chosen=([r for r in old if r[2]==size] if mode=='baseline' else
                        sorted(eligible,key=lambda r:(counts[r[0]],scores[r[0]],r[0]))[:n])
                    ids=[r[0] for r in chosen]
                    layers.append(dict(pool=pool,size=size,quota=n,pool_size=len(eligible),selected=ids,
                        baseline_selected=[r[0] for r in old if r[2]==size]))
                    for actor in ids:priors[actor]=counts[actor]
                    selected.extend(ids)
            daily.append(dict(day=day.isoformat(),selected=sorted(selected),baseline_selected=sorted(baseline),
                layers=layers,prior_counts=priors))
            daily[-1]['plan_sha256']=digest(daily[-1])
            counts.update(selected)
        day+=timedelta(days=1)
    return daily


@contextmanager
def attendance(mode):
    if mode not in ('baseline','balanced'):raise ValueError('invalid attendance mode')
    if sha256(inspect.getsource(ORIGINAL).encode()).hexdigest()!=SOURCE_PIN:
        raise AssertionError('baseline attendance source changed')
    if hour.room_module.TrainingRoom._active_ai is not ORIGINAL:
        raise AssertionError('attendance already patched')
    state={'frozen':None,'cache':{}}
    def active(room):
        frozen=freeze(room)
        if state['frozen'] is None:state['frozen']=frozen
        if frozen!=state['frozen']:raise ValueError('frozen roster, human eligibility, quotas or calendar changed')
        day=room.trading_day
        if day not in state['cache']:state['cache'][day]=schedule(frozen,day,mode)
        rows=state['cache'][day]
        return set(rows[-1]['selected']) if rows and rows[-1]['day']==day.isoformat() else set()
    with patch.object(hour.room_module.TrainingRoom,'_active_ai',active):
        yield state


def coverage(daily):
    counts=Counter(a for d in daily for a in d['selected'])
    return {'eligible_days':len(daily),'actor_days':sum(counts.values()),'unique_selected_actors':len(counts),
        'attendance_frequency':dict(sorted(Counter(counts.values()).items())),
        'repeat_actor_days':sum(counts.values())-len(counts),'daily_counts':{d['day']:len(d['selected']) for d in daily},
        'schedule_sha256':digest(daily),'additional_public_slot_screens':0,
        'scope':'Exact baseline daily pool/size quotas; lower historical attendance wins within each layer. Selection is not submission/fill/physical supply. Prior counts use only earlier legal assessment days.'}


def run_case(mode='balanced',seed=42,scenario='normal',days=7,resume=True,replay=True):
    with attendance(mode) as state:
        result=outcomes.run_case('rotating',seed,scenario,days,resume,replay)
    if state['frozen'] is None:raise AssertionError('no attendance calls captured')
    daily=schedule(state['frozen'],date.fromisoformat(result['daily'][-1]['day']),mode)
    observed=defaultdict(Counter)
    for r in result['original_quote_decisions']:observed[r['trading_day']][r['seat_id']]+=1
    if set(observed)!={d['day'] for d in daily}:raise AssertionError('observed assessment days mismatch')
    for d in daily:
        if set(observed[d['day']])!=set(d['selected']) or set(observed[d['day']].values())!={24}:
            raise AssertionError('observed actor list or private budget mismatch')
    result['attendance_coverage']={'mode':mode,'daily':daily,'summary':coverage(daily),
        'frozen_inputs':hour.full.joint.fixture.plain(state['frozen'])}
    result['summary']['attendance_coverage']=result['attendance_coverage']['summary']
    result['summary']['attendance_coverage']['mode']=mode
    result['experiment'].update(protocol='size-matched-attendance-v1',mode=mode,vpp_risk_cap_enabled=False,
        default_policy_modified=False,scope='Diagnostic context required for restore/replay; rotating hours and original attention/maturity/price/quantity unchanged. No future data, forecast/book screening or teacher.')
    return result


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--mode',choices=('balanced','baseline'),default='balanced')
    p.add_argument('--seed',type=int,default=42)
    p.add_argument('--scenario',choices=('normal','cloudy','outage'),default='normal')
    p.add_argument('--days',type=int,default=7)
    p.add_argument('--output',type=Path,required=True)
    a=p.parse_args();summary=a.output.with_name(a.output.stem+'-summary.json')
    if a.output.exists() or summary.exists():raise FileExistsError('preserve existing evidence')
    before=hour.full.joint.fixture.source_manifest(ROOT)
    paths=('scripts/check_attendance_coverage.py','scripts/check_market_outcomes.py','scripts/check_hour_rotation.py',
           'scripts/summarize_order_outcomes.py','scripts/check_full_market.py','scripts/check_joint_market.py','scripts/check_multiday_market.py')
    hashes={s:sha256((ROOT/s).read_bytes()).hexdigest() for s in paths}
    result=run_case(a.mode,a.seed,a.scenario,a.days)
    assert before==hour.full.joint.fixture.source_manifest(ROOT)
    assert hashes=={s:sha256((ROOT/s).read_bytes()).hexdigest() for s in paths},'diagnostic source changed during run'
    result.update(source=before,diagnostic_sha256=hashes,baseline_attendance_sha256=SOURCE_PIN,
        baseline_attendance_source=inspect.getsource(ORIGINAL),selector_source=inspect.getsource(schedule))
    a.output.parent.mkdir(parents=True,exist_ok=True)
    hour.full.joint.fixture.write(a.output,result);hour.full.joint.fixture.write(summary,result['summary'])
    print(json.dumps({k:result['summary'][k] for k in ('seed','scenario','total_trades','total_traded_mwh','checks','attendance_coverage')}),flush=True)

if __name__=='__main__':main()
