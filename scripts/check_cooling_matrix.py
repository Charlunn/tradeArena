"""Bounded synthetic sensitivity acceptance; no industry calibration or price monotonicity claim."""
import argparse,json,os,sys,time,subprocess
from pathlib import Path
from dataclasses import asdict,replace
from math import fsum,isclose
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from tests.test_data_center_cooling import config,room,CLIENT,OTHER,OWNER,RID,START,END,N,state,verify_retail
from arena import server
from arena.room import TrainingRoom
from arena.management import Management
from arena.decision_data import DecisionStore
from scripts.check_long_enterprise import audit_fixture,plain
from arena.npc_controller import _declaration
from arena.npc_schedule import profile_for_room
CASES=[('low',0.,0.,{}),('reference',20.,20.,{}),('high',35.,35.,{}),('overforecast',35.,20.,{}),('underforecast',20.,35.,{}),('zero_response',35.,35.,{'response_mw_per_celsius':0.}),('zero_auxiliary',35.,35.,{'reference_cooling_mw':0.,'response_mw_per_celsius':0.,'max_cooling_mw':0.}),('capped',100.,100.,{}),('shortage',35.,35.,{})]

def make(mode,name,pred,actual,changes):
 c=config(pred,actual);c.update(changes);r=room(mode,c,native=True)
 if name=='shortage':
  r=TrainingRoom(r.rules,START,73,r.host_digest,r.invite_digest,training_end_day=END,
    roster_saved=[asdict(p) for p in r.roster],roster_settings={**r.roster_settings,'generation_scale':.001},
    scenario_controls={'import_capacity_factor':0.},clock_options={'mode':'manual'},physical_options=r.physical_options)
  r.room_id=RID;r.record_decisions=True
 return r,c

def run(out):
 out.mkdir(parents=True,exist_ok=False);reports={};began=time.monotonic()
 for mode in ('cost_plus','fixed_price'):
  results={}
  for name,pred,actual,changes in CASES:
   data=out/mode/name;data.mkdir(parents=True);r,c=make(mode,name,pred,actual,changes)
   with audit_fixture():
    r.start();target=r.earliest_delivery;assessment={}
    proposal=_declaration(r,OWNER,target,12,profile_for_room(r,OWNER),100,assessment=assessment)
    forecast=r.physical.forecast_factory_points(CLIENT,target,12)
    initial={'customer_grid_mwh':fsum(p['grid_mwh'] for p in forecast),'it_mwh':fsum(p['it_mwh'] for p in forecast),'cooling_mwh':fsum(p['cooling_mwh'] for p in forecast),'proposal':proposal,'assessment':assessment}
    while r.physical.step<136:r.advance_tick()
    server.save_room(RID,r,directory=data);before=state(r);r=server.load_room(RID,directory=data,management=Management(data/'management.json'));assert state(r)==before
    while not r.finished:r.advance_tick()
    bridge=verify_retail(r);rows=list(r.physical.rows);components=[row.get('data_center_cooling',{}).get(CLIENT) for row in rows]
    for row in rows:
     assert abs(fsum(row['meters_mwh'].values()))<1e-7
     assert isclose(r.physical.account_meter(row,r.participants[OWNER]),fsum(row['meters_mwh'][x] for x in (CLIENT,OTHER)),abs_tol=1e-12)
     cpt=row.get('data_center_cooling',{}).get(CLIENT)
     if cpt:
      assert 0<=cpt['cooling_mw']<=c['max_cooling_mw']
      assert isclose(cpt['served_total_mwh'],cpt['it_served_mwh']+cpt['cooling_served_mwh'],abs_tol=1e-12)
      assert isclose(cpt['it_demand_mwh']+cpt['cooling_demand_mwh'],cpt['served_total_mwh']+cpt['unserved_total_mwh'],abs_tol=1e-12)
    for row in r.interval_ledger:assert abs(row['account_cash_yuan']+row['clearing_pool_cash_yuan'])<1e-6
    server.save_room(RID,r,directory=data);audit=list(DecisionStore(data/'decisions.sqlite3').iter_decisions(RID));expected=state(r)
    (data/'expected.json').write_text(json.dumps(expected));(data/'expected-audit.json').write_text(json.dumps(audit))
    code="from tests.test_data_center_cooling import *;p=Path(sys.argv[1]);r=server.load_room(RID,directory=p,management=Management(p/'management.json'));assert state(r)==json.loads((p/'expected.json').read_text());assert list(DecisionStore(p/'decisions.sqlite3').iter_decisions(RID))==json.loads((p/'expected-audit.json').read_text())"
    subprocess.run([sys.executable,'-c',code,str(data)],cwd=ROOT,check=True)
   result={'input':c,'initial':initial,'client_meter_mwh':fsum(row['meters_mwh'][CLIENT] for row in rows),'other_client_meter_mwh':fsum(row['meters_mwh'][OTHER] for row in rows),'cooling_demand_mwh':fsum(x['cooling_demand_mwh'] for x in components if x),'cooling_served_mwh':fsum(x['cooling_served_mwh'] for x in components if x),'unserved_mwh':fsum(x['unserved_total_mwh'] for x in components if x),'it_demand_mwh':fsum(x['it_demand_mwh'] for x in components if x),'orders':len(r.market.orders),'trades':len(r.market.trades),'retail':bridge,'final':expected,'restored_and_independent_replay':True}
   (data/'result.json').write_text(json.dumps(plain(result),indent=2));results[name]=result
   print(mode,name,'passed',round(time.monotonic()-began,2),flush=True)
  # Only these monotonic statements follow from the configured physical response.
  assert results['low']['initial']['cooling_mwh']<results['reference']['initial']['cooling_mwh']<results['high']['initial']['cooling_mwh']<results['capped']['initial']['cooling_mwh']
  for a,b in [('reference','overforecast'),('high','underforecast')]:
   assert results[a]['client_meter_mwh']==results[b]['client_meter_mwh'],(a,b,'same actual demand differs')
   assert results[a]['initial']['cooling_mwh']!=results[b]['initial']['cooling_mwh']
  assert results['shortage']['unserved_mwh']>0
  assert results['capped']['cooling_demand_mwh']==.08*.25*N
  for name in ('low','reference','high','capped','overforecast','underforecast'):
   assert results[name]['initial']['it_mwh']==results['reference']['initial']['it_mwh']
  reports[mode]=results
 (out/'comparison.json').write_text(json.dumps({'status':'passed','source_head':subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip(),'scenarios':len(CASES)*2,'subjects_each':7,'days_each':4,'seed':73,'seconds':time.monotonic()-began,'results':plain(reports),'scope':'synthetic; no price/trade/profit monotonicity imposed; shortage scales generation/network and disables imports, not matched-supply temperature comparison'},indent=2))
if __name__=='__main__':
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',type=Path,required=True);a=p.parse_args();run(a.output.resolve())
