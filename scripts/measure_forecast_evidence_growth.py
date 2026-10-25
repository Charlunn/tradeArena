"""Seven-subject12-day storage/saving and fresh-process replay cost. No cold-cache claim."""
import argparse,json,sys,time,subprocess,hashlib,resource
from pathlib import Path
from datetime import timedelta
from dataclasses import asdict
from copy import deepcopy
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from scripts.check_forecast_evidence import make,OWNER,RID,state,verify_retail,audit_fixture
from arena.room import TrainingRoom
from arena import server
from arena.management import Management
from arena.decision_data import DecisionStore
from arena.public_forecast import delivery_forecast
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()

def load_sample(data,output):
 started=time.perf_counter();cpu=time.process_time();r=server.load_room(RID,directory=data,management=Management(data/'management.json'))
 elapsed=time.perf_counter()-started;cpu=time.process_time()-cpu
 assert state(r)==json.loads((data/'expected.json').read_text())
 records=list(DecisionStore(data/'decisions.sqlite3').iter_decisions(RID));assert records==json.loads((data/'expected-audit.json').read_text())
 output.write_text(json.dumps({'wall_seconds':elapsed,'cpu_seconds':cpu,'maxrss_kib':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,'state_and_original_audit_equal':True,'scope':'new process; OS filesystem pages uncontrolled/warm; wall/CPU exclude validation; maxrss is whole child including validation and may retain fork/exec highwater floor'},indent=2))

def generate(mode,enabled,data):
 data.mkdir(parents=True);t=make(mode,False,True,enabled)
 r=TrainingRoom(t.rules,t.start_day,t.seed,t.host_digest,t.invite_digest,training_end_day=t.start_day+timedelta(days=11),
    roster_saved=[asdict(p) for p in t.roster],roster_settings=t.roster_settings,clock_options={'mode':'manual'},physical_options=deepcopy(t.physical_options))
 r.room_id=RID;r.record_decisions=True;daily=[];day=-1;start=time.perf_counter()
 with audit_fixture():
  r.start()
  while True:
   current=r.physical.step//96
   if current!=day or r.finished:
    day=current
    pending=list(r.pending_decisions);payload_bytes=sum(len(json.dumps(x['observation'].get('forecast_evidence'),separators=(',',':')).encode()) for x in pending if 'forecast_evidence' in x['observation'])
    before=state(r);pending_ids=[x['id'] for x in pending];commands=len(r.commands)
    for _ in range(3):
     delivery_forecast(r,r.earliest_delivery or r.month_end);r.world_snapshot(OWNER);server.subject_analysis(r,{})
    assert before==state(r) and pending_ids==[x['id'] for x in r.pending_decisions] and len(r.commands)==commands
    st=time.perf_counter();cpu=time.process_time();server.save_room(RID,r,directory=data);save_wall=time.perf_counter()-st;save_cpu=time.process_time()-cpu
    archive=data/(RID+'.json');raw=json.loads(archive.read_text());audit=list(DecisionStore(data/'decisions.sqlite3').iter_decisions(RID));evidence=[x['observation']['forecast_evidence'] for x in audit if 'forecast_evidence' in x['observation']]
    assert len({x['id'] for x in audit})==len(audit)
    daily.append({'step':r.physical.step,'trading_day':str(r.trading_day),'audit_records':len(audit),'forecast_records':len(evidence),'unique_evidence_ids':len({x['evidence_id'] for x in evidence}),'compact_evidence_bytes':sum(len(json.dumps(x,separators=(',',':')).encode()) for x in evidence),'pending_evidence_bytes_before_save':payload_bytes,'archive_bytes':archive.stat().st_size,'archived_outbox_records':len(raw['pending_decisions']),'sqlite_bytes':(data/'decisions.sqlite3').stat().st_size,'save_wall_seconds':save_wall,'save_cpu_seconds':save_cpu,'query_added_records_or_commands':False})
    (data/'daily.json').write_text(json.dumps(daily,indent=2));print(mode,enabled,r.physical.step,len(evidence),flush=True)
   if r.finished:break
   r.advance_tick()
 verify_retail(r);expected=state(r);audit=list(DecisionStore(data/'decisions.sqlite3').iter_decisions(RID));(data/'expected.json').write_text(json.dumps(expected));(data/'expected-audit.json').write_text(json.dumps(audit))
 return {'daily':daily,'seconds':time.perf_counter()-start,'business':expected,'final_archive_sha256':sha(data/(RID+'.json')),'final_sqlite_sha256':sha(data/'decisions.sqlite3')}

def main(out):
 out.mkdir(parents=True,exist_ok=False);results={}
 for mode in ('cost_plus','fixed_price'):
  pair={}
  for enabled in (False,True):pair[str(enabled)]=generate(mode,enabled,out/mode/str(enabled))
  assert pair['False']['business']==pair['True']['business']
  audits=[json.loads((out/mode/str(flag)/'expected-audit.json').read_text()) for flag in (False,True)]
  stripped=deepcopy(audits[1])
  for record in stripped:record['observation'].pop('forecast_evidence',None)
  assert stripped==audits[0]
  samples=[]
  for i,flag in enumerate((False,True,True,False)):
   data=out/mode/str(flag);sample=out/mode/f'load-{i}.json';original=(sha(data/(RID+'.json')),sha(data/'decisions.sqlite3'))
   subprocess.run([sys.executable,__file__,'--load',str(data),'--output',str(sample)],cwd=ROOT,check=True)
   assert original==(sha(data/(RID+'.json')),sha(data/'decisions.sqlite3'))
   samples.append({'enabled':flag,**json.loads(sample.read_text())})
  results[mode]={'pair':pair,'load_ABBA':samples,'audit_equal_except_new_evidence':True}
 (out/'result.json').write_text(json.dumps({'status':'passed','subjects_each':7,'days_each':12,'rooms':4,'seed':73,'weather_protocol':True,'cooling':False,'results':results,'scope':'native NPC;one selected retailer; storage/12days across month; no1350/month or cold filesystem cache claim'},indent=2))
if __name__=='__main__':
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',type=Path,required=True);p.add_argument('--load',type=Path);a=p.parse_args()
 if a.load:load_sample(a.load,a.output)
 else:main(a.output)
