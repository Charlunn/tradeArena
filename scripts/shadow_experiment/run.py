"""Isolated feasibility only. Neither save_room nor load_room is replaced."""
import sys,json,shutil,subprocess,hashlib
from pathlib import Path
from copy import deepcopy
from dataclasses import asdict,replace
from datetime import date
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
from scripts.shadow_experiment import checkpoint as cp
from tests.test_data_center_cooling import room,config,OWNER,START,END,RID,state,verify_retail
from arena.room import TrainingRoom,token_hash
from arena.roster import make_roster
from arena import server,request_receipts
from arena.management import Management
from arena.decision_data import DecisionStore
from scripts.check_long_enterprise import audit_fixture,digest


def fullstate(r):
 return {'identity':[r.managed,r.room_id,r.additional_host_digests],'business':state(r),'queue':r.npc_arrival_queue.export(),'budget':r.npc_arrival_budgets,'receipts':r.request_receipts,
 'day_ahead':r.day_ahead_results,'opening':r.contract_book.records,'seats':[(k,s.human_name,s.token_digest,s.telemetry_mode) for k,s in r.seats.items()],
 'clock':r.clock.export(),'revision':len(r.commands)+len(r.market.events),'final_bills':[(actor,day,cutoff,asdict(p.unpack())) for (actor,day),(cutoff,p) in sorted(r._final_settlements.items())],'production_models':{k:[m.plans,m.recovery_targets,m.curtailments] for k,m in r.production.items()},
 'stocks':[r.physical.generator_state,r.physical.production_state,r.physical.batteries],
 'counter_probe':[r.market._ids.__reduce__()[1],r.market._trade_ids.__reduce__()[1],r.market._sequence.__reduce__()[1]]}

def fingerprint(r):return digest([fullstate(r)])
def fixture(mode,path):
 template=room(mode,config(35.,20.),native=True);roster=[asdict(x) for x in template.roster];vpp=next(x for x in make_roster() if x.id=='vpp_001');roster.append(asdict(replace(vpp,client_ids=())))
 manager=Management(path/'management.json');d=manager.read();d['room_id']=RID
 for user,role,seat in [('teacher','super_admin',None),('trader','member','gen_thermal_001'),('storage','member','vpp_001')]:
  manager.create_account(d,user,'Synthetic-Only-2026',user,role,'assigned');d['accounts'][user].update(room_id=RID,seat_id=seat)
 manager.save(d)
 cooling=config(35.,20.);cooling['actual_celsius']=[20.]*(8*96);cooling['forecast_batches'][0]['celsius']=[35.]*(8*96)
 r=TrainingRoom(template.rules,START,73,token_hash(manager.room_token(d,RID,'teacher')),template.invite_digest,training_end_day=date(2026,11,5),
   roster_saved=roster,roster_settings=template.roster_settings,clock_options={'mode':'manual'},physical_options={**template.physical_options,'data_center_cooling':cooling,'weather_forecast_protocol':'immutable-weather-v1','npc_forecast_evidence':{'protocol_version':1,'actor_id':OWNER}})
 r.room_id=RID;r.record_decisions=True;r.managed=True
 for user,seat in [('trader','gen_thermal_001'),('storage','vpp_001')]:r.assign_seat(seat,user,token_hash(manager.room_token(d,RID,user)))
 return r,manager,d

def generate(mode,path):
 path.mkdir(parents=True);r,manager,d=fixture(mode,path)
 with audit_fixture():
  initial_soc=r.physical.batteries['vpp_001']['stored_mwh']
  r.start();target=r.earliest_delivery
  r.set_battery_plan('vpp_001',.02);r.set_production_plan('load_food_processing_010',target,'avoid_peak');r.set_generation_plan('gen_hydro_001',target,.7)
  body={'request_id':'shadow-order-key-0001','delivery_day':str(target),'period':12,'side':'sell','price':.1,'quantity_mwh':.01}
  event_start=len(r.market.events)
  order=r.submit('gen_thermal_001','sell',target,12,.1,.01);identity=request_receipts.identity('world','orders',body)
  receipt=request_receipts.record(r,'gen_thermal_001',identity,'orders',event_start)
  r.trace('gen_thermal_001','human','orders',r.decision_observation('gen_thermal_001',target,12),body,{'accepted':True})
  while r.trading_day<date(2026,11,2):r.advance_day()
  assert r.npc_arrival_queue.export()['pending'],'must cover a live pending NPC queue'
  archive=path/(RID+'.json');server.save_room(RID,r,directory=path,index_decisions=False)
  assert r.physical.batteries['vpp_001']['stored_mwh']!=initial_soc
  assert any(sum(row['produced_units'].values())>0 for row in r.physical.rows)
  assert any(flow['release_m3']>0 for row in r.physical.rows for flow in row['water'].values())
  cp.write(r,archive,path/'shadow.json');prefix=fingerprint(r);prefix_pending=deepcopy(r.pending_decisions)
  assert prefix_pending and not (path/'decisions.sqlite3').exists()
  r.set_battery_plan('vpp_001',-.02)
  while not r.finished:r.advance_tick()
  server.save_room(RID,r,directory=path,index_decisions=False);verify_retail(r)
  assert request_receipts.lookup(r,'gen_thermal_001',identity)==receipt
  (path/'expected.json').write_text(json.dumps({'final_hash':fingerprint(r),'prefix_hash':prefix,'prefix_outbox_records':len(prefix_pending),'final_outbox_records':len(r.pending_decisions),'receipt':receipt,'roles':{u:a['role'] for u,a in d['accounts'].items()}},indent=2))


def verify(path,output):
 expected=json.loads((path/'expected.json').read_text());archive=path/(RID+'.json');original=archive.read_bytes()
 # Each independent target retains its own index, never writes the original fixture.
 normal=output/'normal';shadow=output/'shadow';normal.mkdir(parents=True);shadow.mkdir()
 for dst in (normal,shadow):shutil.copy2(archive,dst/archive.name);shutil.copy2(path/'management.json',dst/'management.json')
 control=server.load_room(RID,directory=normal,management=Management(normal/'management.json'))
 def prefix_check(r):
  assert fingerprint(r)==expected['prefix_hash'],'prefix state differs'
 recovered=cp.read(shadow/archive.name,path/'shadow.json',shadow,prefix_check)
 assert fingerprint(control)==expected['final_hash'];assert fingerprint(recovered)==expected['final_hash']
 a=list(DecisionStore(normal/'decisions.sqlite3').iter_decisions(RID));b=list(DecisionStore(shadow/'decisions.sqlite3').iter_decisions(RID));assert a==b and len(a)==expected['final_outbox_records']
 cp.server._index_room_decisions(RID,recovered,shadow);assert list(DecisionStore(shadow/'decisions.sqlite3').iter_decisions(RID))==b
 manager=Management(shadow/'management.json');d=manager.read();tokens={}
 for user in ('teacher','trader','storage'):
  token,_=manager.login(d,user,'Synthetic-Only-2026');tokens[user]=token
 assert manager.authenticate(d,tokens['teacher'],admin=True)['role']=='super_admin'
 try:manager.authenticate(d,tokens['trader'],admin=True);raise AssertionError('member became admin')
 except PermissionError:pass
 for user in ('teacher','trader','storage'):
  token=manager.room_token(d,RID,user);assert control.authenticate(token)==recovered.authenticate(token)
 for r in (control,recovered):
  assert request_receipts.status(r,'gen_thermal_001','shadow-order-key-0001')==expected['receipt']
  assert request_receipts.status(r,'vpp_001','shadow-order-key-0001') is None
  try:request_receipts.lookup(r,'gen_thermal_001',('shadow-order-key-0001','0'*64));raise AssertionError('conflict accepted')
  except ValueError:pass
 assert archive.read_bytes()==original
 (output/'result.json').write_text(json.dumps({'status':'passed','whole_business_and_counters_equal':True,'original_audits_equal':len(a),'outbox_reindexed_once':True,'receipt_and_role_isolation':True,'source_archive_unchanged':True},indent=2))

if __name__=='__main__':
 import argparse
 p=argparse.ArgumentParser();p.add_argument('--output',type=Path,required=True);p.add_argument('--verify',type=Path);a=p.parse_args()
 if a.verify:verify(a.verify,a.output)
 else:
  a.output.mkdir(parents=True,exist_ok=False)
  for mode in ('cost_plus','fixed_price'):
   path=a.output/mode;generate(mode,path)
   subprocess.run([sys.executable,__file__,'--verify',str(path),'--output',str(path/'fresh-process')],cwd=ROOT,check=True)
   print(mode,'passed',flush=True)
