"""Eight bounded paired opt-in scenarios. Evidence additions never change strategy or ledger."""
import argparse,sys,json,time,subprocess
from pathlib import Path
from copy import deepcopy
from dataclasses import asdict
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from tests.test_data_center_cooling import room,config,OWNER,RID,state,verify_retail
from arena.room import TrainingRoom
from arena import server
from arena.management import Management
from arena.decision_data import DecisionStore
from scripts.check_long_enterprise import audit_fixture

def make(mode,cooling,weather,enabled):
 t=room(mode,config(35.,20.) if cooling else None,native=True);options=deepcopy(t.physical_options)
 if weather:options['weather_forecast_protocol']='immutable-weather-v1'
 if enabled:options['npc_forecast_evidence']={'protocol_version':1,'actor_id':OWNER}
 r=TrainingRoom(t.rules,t.start_day,t.seed,t.host_digest,t.invite_digest,training_end_day=t.training_end_day,
    roster_saved=[asdict(p) for p in t.roster],roster_settings=t.roster_settings,clock_options={'mode':'manual'},physical_options=options)
 r.room_id=RID;r.record_decisions=True;return r

def run(out):
 out.mkdir(parents=True,exist_ok=False);results=[]
 for mode in ('cost_plus','fixed_price'):
  for cooling in (False,True):
   for weather in (False,True):
    case=f'{mode}-cool{int(cooling)}-weather{int(weather)}';pair=[]
    for enabled in (False,True):
     data=out/case/('on' if enabled else 'off');data.mkdir(parents=True);r=make(mode,cooling,weather,enabled);start=time.perf_counter()
     with audit_fixture():
      r.start()
      while r.physical.step<136:r.advance_tick()
      server.save_room(RID,r,directory=data);before=state(r);r=server.load_room(RID,directory=data,management=Management(data/'management.json'));assert state(r)==before
      while not r.finished:r.advance_tick()
      server.save_room(RID,r,directory=data);verify_retail(r)
     audit=list(DecisionStore(data/'decisions.sqlite3').iter_decisions(RID));sizes=[]
     for record in audit:
      evidence=record['observation'].get('forecast_evidence')
      if evidence:
       assert enabled and record['seat_id']==OWNER and record['kind']=='enterprise_assessment'
       assert 'actual_celsius' not in json.dumps(evidence) and len(evidence['periods'])==24
       assert len(evidence['load_vectors_mwh'])<=24 and len(evidence['price_vectors_yuan_per_kwh'])<=24
       assert (evidence['weather_protocol'] is not None)==weather
       if not weather:assert 'forecast_publication_id' not in json.dumps(evidence)
       sizes.append(len(json.dumps(evidence,separators=(',',':')).encode()))
     if enabled:assert sizes
     expected=state(r);(data/'expected.json').write_text(json.dumps(expected));(data/'expected-audit.json').write_text(json.dumps(audit))
     code="from tests.test_data_center_cooling import *;p=Path(sys.argv[1]);r=server.load_room(RID,directory=p,management=Management(p/'management.json'));assert state(r)==json.loads((p/'expected.json').read_text());assert list(DecisionStore(p/'decisions.sqlite3').iter_decisions(RID))==json.loads((p/'expected-audit.json').read_text())"
     subprocess.run([sys.executable,'-c',code,str(data)],cwd=ROOT,check=True)
     pair.append({'business':expected,'audit':audit,'evidence_bytes':sizes,'archive_bytes':(data/(RID+'.json')).stat().st_size,'sqlite_bytes':(data/'decisions.sqlite3').stat().st_size,'seconds':time.perf_counter()-start})
    normalized=deepcopy(pair[1]['audit'])
    for record in normalized:record['observation'].pop('forecast_evidence',None)
    assert normalized==pair[0]['audit'];assert pair[0]['business']==pair[1]['business']
    for p in pair:p.pop('audit')
    results.append({'case':case,'paired':pair,'audit_equal_except_forward_evidence':True});print(case,'passed',flush=True)
 (out/'result.json').write_text(json.dumps({'status':'passed','paired_cases':8,'rooms':16,'subjects_each':7,'days_each':4,'results':results,'scope':'small correctness/size samples; sequential wall times are not ABBA performance claims'},indent=2))
if __name__=='__main__':
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',type=Path,required=True);a=p.parse_args();run(a.output.resolve())
