"""Disposable new-process restart probe; not office LAN acceptance."""
import sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from pathlib import Path
from datetime import date
from tempfile import TemporaryDirectory
import hashlib,json,socket,subprocess,time
from urllib.request import Request,urlopen
from urllib.error import HTTPError,URLError
import argparse
p=argparse.ArgumentParser(description='Fresh synthetic service process startup, authenticated cold restore and exact replay.')
p.add_argument('--output',type=Path,required=True)
p.add_argument('--source-root',type=Path,default=ROOT)
p.add_argument('--profile-restore',action='store_true')
a=p.parse_args();ROOT=a.source_root.resolve();sys.path.insert(0,str(ROOT))
from arena import server
from arena.room import TrainingRoom,token_hash
from arena.management import Management
from arena.config import load_rules_for_date
from arena.engine_version import ENGINE_FINGERPRINT
from scripts.benchmark_room_restore import record_digest
assert Path(server.__file__).resolve()==ROOT/'arena/server.py'
if a.output.exists():raise ValueError('refuse to overwrite evidence')
a.output.parent.mkdir(parents=True,exist_ok=True)
root=ROOT
with TemporaryDirectory(prefix='process-restart-perf-') as td:
 data=Path(td);manager=Management(data/'management.json');accounts=manager.read();rid='restartperf1'
 # Only this disposable loopback fixture: stabilize room-token hashes so raw
 # command/event digests compare exactly across probes; real auth is untouched.
 accounts['secret']=hashlib.sha256(b'virtual-restart-benchmark-seed73-only').hexdigest()
 for user,role in [('teacher','super_admin'),('member','member')]:
  manager.create_account(accounts,user,'virtual-restart-password',user,role,'assigned')
 accounts['room_id']=rid;accounts['accounts']['member'].update(room_id=rid,seat_id='load_cement_002');manager.save(accounts)
 day=date(2026,10,28)
 room=TrainingRoom(load_rules_for_date(day),day,73,token_hash(manager.room_token(accounts,rid,'teacher')),token_hash('virtual-invite'),
  training_end_day=date(2026,10,31),clock_options={'mode':'manual'},roster_settings={'physical_quantity_multiplier':30},
  physical_options={'npc_enabled':True,'npc_policy':'enterprise-reconstruction-v1','npc_arrivals':True,'synthetic_mixed_generation':True})
 room.managed=True;room.room_id=rid;room.record_decisions=True
 member_token=manager.room_token(accounts,rid,'member');room.assign_seat('load_cement_002','member',token_hash(member_token))
 room.start();room.advance_day();server.save_room(rid,room,directory=data/'rooms')
 expected=record_digest(room);cursor=room.clock_cursor();own=room.snapshot(member_token)['own']['positions_mwh']
 archive=data/'rooms'/(rid+'.json');before=hashlib.sha256(archive.read_bytes()).hexdigest()
 with socket.socket() as reserve:reserve.bind(('127.0.0.1',0));port=reserve.getsockname()[1]
 origin=f'http://127.0.0.1:{port}'
 def call(path,body=None,token=None):
  t=time.perf_counter();request=Request(origin+path,data=None if body is None else json.dumps(body).encode(),headers={'Content-Type':'application/json',**({'Authorization':'Bearer '+token} if token else {})})
  try:
   with urlopen(request,timeout=20) as response:return response.status,json.load(response),time.perf_counter()-t
  except HTTPError as response:return response.code,json.load(response),time.perf_counter()-t
 began=time.perf_counter()
 with open(a.output.with_suffix('.service.log'),'w',encoding='utf-8') as log:
  command=[sys.executable,'-m','arena.server']
  profile=data/'restore-profile.json'
  if a.profile_restore:
   wrapper=data/'observed_server.py'
   wrapper.write_text("import sys\nsys.path.insert(0,"+repr(str(root))+")\n"+"""
import json
from pathlib import Path
from time import perf_counter,process_time,thread_time
from arena import server
from arena.room import TrainingRoom
stages={}
def measured(name,fn):
 def call(*args,**kwargs):
  wall,cpu,thread=perf_counter(),process_time(),thread_time()
  try:return fn(*args,**kwargs)
  finally:
   row=stages.setdefault(name,{'calls':0,'seconds':0.,'process_cpu_seconds':0.,'thread_cpu_seconds':0.})
   row['calls']+=1;row['seconds']+=perf_counter()-wall;row['process_cpu_seconds']+=process_time()-cpu;row['thread_cpu_seconds']+=thread_time()-thread
 return call
for owner,attribute,name in ((server,'_room_from_archive','construct'),(server,'_prepare_export_records','freeze_export'),(TrainingRoom,'start','start'),(TrainingRoom,'advance_day','advance_day')):
 setattr(owner,attribute,measured(name,getattr(owner,attribute)))
original=server.load_room
def load(*args,**kwargs):
 try:return measured('load_room',original)(*args,**kwargs)
 finally:Path(PROFILE_PATH).write_text(json.dumps(stages,indent=2))
server.load_room=load
server.main()
""".replace('PROFILE_PATH',repr(str(profile))),encoding='utf-8')
   command=[sys.executable,str(wrapper)]
  process=subprocess.Popen([*command,'--host','127.0.0.1','--port',str(port),'--data-dir',str(data)],cwd=root,stdout=log,stderr=log)
  try:
   deadline=time.perf_counter()+30
   while time.perf_counter()<deadline:
    try:
     if call('/api/manage/bootstrap')[0]==200:break
    except URLError:pass
    if process.poll() is not None:raise AssertionError('service exited during startup')
    time.sleep(.1)
   else:raise AssertionError('startup exceeded deadline')
   startup=time.perf_counter()-began
   status,login,login_seconds=call('/api/manage/login',{'username':'member','password':'virtual-restart-password'});assert status==200
   token=login['token'];began=time.perf_counter()
   first,payload,first_seconds=call('/api/manage/overview',token=token);assert first==202,(first,payload)
   status,_,during_seconds=call('/api/manage/login',{'username':'teacher','password':'virtual-restart-password'});assert status==200
   deadline=time.perf_counter()+90
   while time.perf_counter()<deadline:
    status,payload,_=call('/api/manage/overview',token=token)
    if status==200:break
    assert status==202,(status,payload);time.sleep(.2)
   else:raise AssertionError('restore exceeded deadline')
   ready=time.perf_counter()-began
   assert payload['seat']['id']=='load_cement_002'
   assert payload['room']['clock_cursor']==cursor
   status,snapshot,_=call('/api/rooms/'+rid,token=payload['room_session']['token']);assert status==200
   assert snapshot['own']['positions_mwh']==own
  finally:
   process.terminate()
   try:process.wait(timeout=15)
   except subprocess.TimeoutExpired:process.kill();process.wait()
 assert hashlib.sha256(archive.read_bytes()).hexdigest()==before
 restored=server.load_room(rid,directory=data/'rooms',management=manager);assert record_digest(restored)==expected
 report={'engine_fingerprint':ENGINE_FINGERPRINT,'uncommitted_engine_changes':subprocess.run(['git','diff','--quiet','HEAD','--','arena'],cwd=root).returncode!=0,'commit':subprocess.check_output(['git','rev-parse','HEAD'],cwd=root,text=True).strip(),'subjects':1350,'physical_steps':room.physical.step,
  'startup_health_seconds':startup,'login_seconds':login_seconds,'first_overview_status':first,'first_overview_seconds':first_seconds,
  'teacher_login_during_restore_seconds':during_seconds,'ready_seconds':ready,'positions_equal':True,'cursor_equal':True,
  'archive_unchanged':True,'archive_sha256':before,'independent_replay_digest':expected,'exact_replay':True,
  'restore_profile':json.loads(profile.read_text()) if a.profile_restore else None,
  'profiled':a.profile_restore,
  'scope':'single fresh local service process, virtual accounts; not office LAN or OS disk-cold measurement'}
 a.output.write_text(json.dumps(report,indent=2),encoding='utf-8');print(json.dumps(report,indent=2))
