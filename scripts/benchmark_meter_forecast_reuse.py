"""Local hot-read ABBA experiment, not full recovery or real-world calibration."""
import argparse,hashlib,json,statistics,struct,sys,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from arena.room import TrainingRoom
from tests.reference.meter_points_before_reuse import planned_meter_points as before
from tests.test_shared_physical import tiny_room
from datetime import timedelta
from unittest.mock import patch


def fixture():
    r=tiny_room();r.physical.step=40
    r.physical.set_battery_plan('vpp_001',-.5)
    r.physical.batteries['vpp_001']['stored_mwh']=.8
    r.generation_plans[('gen_solar_001',r.start_day+timedelta(days=2))]=.37
    return r


def run(output,iterations,rounds):
    output.mkdir(parents=True,exist_ok=False)
    functions={'A':before,'B':TrainingRoom.planned_meter_points};r=fixture()
    cases=[(actor,r.start_day+timedelta(days=offset),hour) for actor in r.participants for offset in (0,2) for hour in (0,7,12,18)]
    reference=[struct.pack('!4d',*before(r,*c)) for c in cases]
    assert reference==[struct.pack('!4d',*functions['B'](r,*c)) for c in cases]
    counts={}
    for tag,fn in functions.items():
        room=fixture()
        with patch.object(room,'_forecast',wraps=room._forecast) as read:
            for c in cases:fn(room,*c)
            counts[tag]=read.call_count
    assert counts=={'A':len(cases)*2,'B':len(cases)}
    expected=hashlib.sha256(b''.join(reference)*iterations).hexdigest();samples=[]
    for repeat in range(rounds):
        for tag in 'ABBA':
            room=fixture();fn=functions[tag]
            for c in cases:fn(room,*c)  # Identical published-input cache warmup.
            rows=[];w=time.perf_counter();cpu=time.process_time()
            for _ in range(iterations):
                for c in cases:rows.append(fn(room,*c))
            elapsed=time.perf_counter()-w;used=time.process_time()-cpu
            digest=hashlib.sha256(b''.join(struct.pack('!4d',*row) for row in rows)).hexdigest();assert digest==expected
            sample={'round':repeat+1,'tag':tag,'wall_seconds':elapsed,'cpu_seconds':used,'calls':len(rows),'output_sha256':digest};samples.append(sample)
            (output/'samples.json').write_text(json.dumps(samples,indent=2)+'\n');print(json.dumps(sample),flush=True)
    medians={tag:{key:statistics.median(s[key] for s in samples if s['tag']==tag) for key in ('wall_seconds','cpu_seconds')} for tag in functions}
    result={'status':'passed','conditions':{'seed':73,'subjects':len(r.participants),'fixed_issued_step':40,'cases':len(cases),'iterations':iterations,'rounds':rounds,'order':'ABBA each round','same_process':True,'warm_existing_weather_cache':True,'no_new_cross_call_cache':True,'scope':'hot own-forecast queries only, not whole recovery','python':sys.version},'forecast_calls_one_case_cycle':counts,'all_output_bits_equal':True,'samples_per_version':rounds*2,'medians':medians,'median_wall_reduction_fraction':1-medians['B']['wall_seconds']/medians['A']['wall_seconds'],'median_cpu_reduction_fraction':1-medians['B']['cpu_seconds']/medians['A']['cpu_seconds'],'samples':samples}
    (output/'result.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps({k:v for k,v in result.items() if k!='samples'}),flush=True)


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--output',type=Path,required=True);p.add_argument('--iterations',type=int,default=400);p.add_argument('--rounds',type=int,default=4);a=p.parse_args();run(a.output,a.iterations,a.rounds)
