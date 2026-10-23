"""Disposable synthetic room for real HTTP/browser acceptance only."""
import argparse
from datetime import date
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
# Release acceptance may use fixture helpers from checkout, but all production
# imports and rendered static assets must come from the extracted package.
import os
if os.environ.get('TA_PACKAGE_ROOT'):
 package_root=Path(os.environ['TA_PACKAGE_ROOT']).resolve();sys.path.insert(0,str(package_root))
 import arena
 assert Path(arena.__file__).resolve().is_relative_to(package_root), 'fixture imported checkout instead of package'
 print('PASS fixture uses extracted production package',flush=True)
from arena.management import Management
from arena.room import TrainingRoom,token_hash
from arena.config import load_rules_for_date
from tests.unified_fixture import WorldAPITestCase
import arena.server as server
p=argparse.ArgumentParser();p.add_argument('--port',type=int,default=18785);p.add_argument('--full',action='store_true');p.add_argument('--portfolios',action='store_true');p.add_argument('--selection',action='store_true');p.add_argument('--empty',action='store_true');p.add_argument('--npc',action='store_true');p.add_argument('--request-profile',action='store_true');p.add_argument('--days',type=int,default=3);args=p.parse_args()
if args.request_profile:
 import time,json
 print('LISTENER '+json.dumps({'request_queue_size':getattr(server,'ArenaHTTPServer',server.ThreadingHTTPServer).request_queue_size}),flush=True)
 def request_profile(fn):
  def call(handler):
   started=time.perf_counter()
   print('HTTP_ENTRY '+json.dumps({'at_ms':time.time()*1000,'method':handler.command,'path':handler.path}),flush=True)
   try:return fn(handler)
   finally:print('HTTP_EXIT '+json.dumps({'at_ms':time.time()*1000,'method':handler.command,'path':handler.path,'seconds':time.perf_counter()-started}),flush=True)
  return call
 server.ArenaHandler.do_GET=request_profile(server.ArenaHandler.do_GET)
 server.ArenaHandler.do_POST=request_profile(server.ArenaHandler.do_POST)
# Fixture-only timing: preserve behavior and distinguish CPU work from lock wait.
if args.npc:
 import time,threading,json
 def measured(name,fn):
  def call(*a,**kw):
   started=time.perf_counter();cpu_started=time.thread_time()
   try:return fn(*a,**kw)
   finally:
    elapsed=time.perf_counter()-started
    if elapsed>=.05:print('STAGE '+json.dumps({'name':name,'seconds':round(elapsed,4),'thread_cpu_seconds':round(time.thread_time()-cpu_started,4),'thread':threading.current_thread().name,'at':round(time.time(),3)}),flush=True)
  return call
 import arena.day_ahead as day_ahead
 import arena.npc_arrival_adapter as arrivals
 day_ahead.clear_day=measured('clear_day',day_ahead.clear_day)
 arrivals.initialize_day=measured('initialize_day',arrivals.initialize_day)
 TrainingRoom._commit_interval=measured('commit_interval',TrainingRoom._commit_interval)
 TrainingRoom.trace=measured('trace',TrainingRoom.trace)
 server._prepare_export_records=measured('prepare_exports',server._prepare_export_records)
 server.DecisionStore.append=measured('decision_index_append',server.DecisionStore.append)
 import sqlite3
 class TimedConnection(sqlite3.Connection):
  def __exit__(self,*a):
   return measured('sqlite_commit_or_rollback',super().__exit__)(*a)
  def executemany(self,*a,**kw):
   return measured('sqlite_executemany',super().executemany)(*a,**kw)
 original_connect=sqlite3.connect
 def timed_connect(*a,**kw):
  kw.setdefault('factory',TimedConnection)
  return original_connect(*a,**kw)
 sqlite3.connect=timed_connect

 server.json.dump=measured('json_dump',server.json.dump)
 server.deepcopy=measured('deepcopy',server.deepcopy)
 server.save_room=measured('save_room',server.save_room)
 TrainingRoom.snapshot=measured('snapshot',TrainingRoom.snapshot)
 TrainingRoom.advance_arrivals=measured('advance_arrivals',TrainingRoom.advance_arrivals)
 server._advance_clock_once=measured('advance_clock_once',server._advance_clock_once)
with TemporaryDirectory(prefix='live-ui-') as td:
 root=Path(td);management=Management(root/'management.json');data=management.read()
 for user in ['organizer','buyer','seller','buyer2']:
  management.create_account(data,user,'fixture-password-123',user,'super_admin' if user=='organizer' else 'member','assigned')
 if args.empty:
  management.save(data)
  sys.argv=['arena.server','--host','127.0.0.1','--port',str(args.port),'--home','room','--data-dir',str(root)]
  server.main()
  raise SystemExit
 rid='fixture00001';data['room_id']=rid;day=date(2026,10,1)
 room=TrainingRoom(load_rules_for_date(day),day,73,token_hash(management.room_token(data,rid,'organizer')),token_hash('fixture-invite'),
   roster_saved=None if args.full else WorldAPITestCase.small_roster(),roster_settings={'physical_quantity_multiplier':30 if args.full else 1},training_end_day=date(2026,10,args.days),clock_options={'mode':'timed','trading_seconds':300,'preparation_seconds':30,'auto_continue':True},physical_options={'npc_enabled':args.npc,'synthetic_mixed_generation':args.portfolios,**({'npc_policy':'enterprise-reconstruction-v1','npc_arrivals':True} if args.npc else {})})
 room.managed=True;room.room_id=rid
 for user,actor in [('buyer','load_cement_002'),('seller','gen_hydro_001'),('buyer2','vpp_001')]:
  data['accounts'][user].update(room_id=rid,seat_id=actor)
  room.assign_seat(actor,user,token_hash(management.room_token(data,rid,user)))
 
 if args.selection:
  for username in ['chooser1','chooser2','chooser3','chooser4','chooser5']:
   management.create_account(data,username,'fixture-password-123',username,'member','self')
   data['accounts'][username]['room_id']=rid
 management.save(data);server.save_room(rid,room,directory=root/'rooms')
 sys.argv=['arena.server','--host','127.0.0.1','--port',str(args.port),'--home','room','--data-dir',str(root)]
 server.main()
