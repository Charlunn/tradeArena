"""Isolated evidence probe. Observer captures are NOT pre-existing production history."""
import argparse,sys,json,subprocess,hashlib
from pathlib import Path
from dataclasses import asdict
from copy import deepcopy
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from tests.test_data_center_cooling import room,config,CLIENT,OWNER,START,END,RID,state
from arena.room import TrainingRoom
from arena.public_forecast import delivery_forecast
from arena.npc_controller import assess_delivery_plan
from arena.npc_schedule import profile_for_room
from arena.decision_data import DecisionStore
from arena.management import Management
from arena import server
from scripts.check_long_enterprise import plain,audit_fixture

def run(out):
 out.mkdir(parents=True,exist_ok=False);reports=[]
 for protocol in (False,True):
  for shortage in (False,True):
   label=('versioned' if protocol else 'legacy')+('-shortage' if shortage else '-normal');p=out/label;p.mkdir()
   template=room(cooling=config(35.,20.),native=True);options=deepcopy(template.physical_options)
   if protocol:options['weather_forecast_protocol']='immutable-weather-v1'
   r=TrainingRoom(template.rules,START,73,template.host_digest,template.invite_digest,training_end_day=END,
     roster_saved=[asdict(x) for x in template.roster],roster_settings={**template.roster_settings,'generation_scale':.001 if shortage else 1.},
     scenario_controls={'import_capacity_factor':0.} if shortage else None,clock_options={'mode':'manual'},physical_options=options)
   r.room_id=RID;r.record_decisions=True
   with audit_fixture():
    r.start();target=r.earliest_delivery;issued=r.physical.step;first=delivery_forecast(r,target)
    numeric=r.physical.forecast_factory_points(CLIENT,target,12)
    # Explicit fixture diagnostic establishes a known trace at this publication.
    assess_delivery_plan(r,OWNER,target,profile_for_room(r,OWNER),100)
    record=deepcopy(r.pending_decisions[-1]);old_record=json.dumps(record,sort_keys=True)
    old_id=first.get('publication',{}).get('publication_id');baseline=deepcopy(r.day_ahead_results[str(START)]['weather_reference'])
    while r.physical.step<48:r.advance_tick()
    fresh=delivery_forecast(r,target);assert fresh['issued_step']>issued
    assert first['points']!=fresh['points'];assert json.dumps(record,sort_keys=True)==old_record
    assert all(k[0]==r.physical.step for k in r.physical._forecast_vintages)
    if protocol:assert fresh['publication']['publication_id']!=old_id and old_id in json.dumps(record)
    else:assert 'publication' not in first
    server.save_room(RID,r,directory=p);raw=json.loads((p/(RID+'.json')).read_text())
    assert 'observed_snapshots' not in raw
    before=state(r);r=server.load_room(RID,directory=p,management=Management(p/'management.json'));assert state(r)==before
    while not r.finished:r.advance_tick()
    # A historical query is explicitly unavailable, not the old issuance.
    past=delivery_forecast(r,target);assert past['points']==[] and past['kind']=='past_day_no_new_forecast'
    if protocol:assert past['publication']['status']=='unavailable'
    server.save_room(RID,r,directory=p);records=list(DecisionStore(p/'decisions.sqlite3').iter_decisions(RID));saved=next(x for x in records if x['id']==record['id']);assert saved==record
    step=(target-START).days*96+12*4;row=r.physical.rows[step];assert row['step']==step and row['day']==str(target) and row['point']==48
    component=row['data_center_cooling'][CLIENT];account=r._interval_account(OWNER,row)
    assert component['temperature_celsius']==20.
    assert (component['unserved_total_mwh']>0)==shortage
    # Frozen synthetic temperature tape is independently reconstructable as-of.
    temperature_config=r.physical_options['data_center_cooling'];batch=next(x for x in temperature_config['forecast_batches'] if x['issued_step']<=issued and x['target_start_step']<=step<x['target_start_step']+len(x['celsius']))
    assert batch['celsius'][step-batch['target_start_step']]==35.
    assert numeric[0]['temperature_forecast']['publication_id'] in saved['policy']['temperature_cooling']['publication_ids']
    baseline_retained=r.day_ahead_results[str(START)]['weather_reference'];assert baseline_retained==baseline
    expected=state(r);(p/'expected.json').write_text(json.dumps(expected));(p/'expected-audit.json').write_text(json.dumps(records))
    code="from tests.test_data_center_cooling import *;p=Path(sys.argv[1]);r=server.load_room(RID,directory=p,management=Management(p/'management.json'));assert state(r)==json.loads((p/'expected.json').read_text());assert list(DecisionStore(p/'decisions.sqlite3').iter_decisions(RID))==json.loads((p/'expected-audit.json').read_text())"
    subprocess.run([sys.executable,'-c',code,str(p)],cwd=ROOT,check=True)
   finding={'case':label,'room_id':RID,'actor':OWNER,'customer':CLIENT,'issued_step':issued,'target_day':str(target),'target_hour':12,'target_steps':list(range(step,step+4)),
     'observed_original_forecast':first,'observer_only_factory_points':numeric,'persisted_original_decision':record,'frozen_day_ahead_baseline':baseline,
     'later_forecast':fresh,'historical_query':past,'committed_customer_actual':component,'owner_interval_account':account,
     'observations':{'old_working_cache_evicted':True,'day_ahead_numeric_baseline_retained':True,'temperature_batch_reconstructable':True,'weather_identity_in_audit':protocol,'weather_full_96_points_in_this_assessment':False,'factory_4point_numeric_in_this_assessment':False,'fresh_replay_business_and_audit_equal':True},
     'classification':'historical collection gap, not proof of wrong forecast, leakage or replay defect',
     'warning':'Full old weather/factory values above are NEW probe observer captures. Do not claim they already exist in every production audit. Reference ID alone cannot invert a content hash. Exact engine replay is reconstruction, not evidence of a user viewing a forecast. Wholesale account is owner aggregate, not isolated customer profit.'}
   (p/'findings.json').write_text(json.dumps(plain(finding),indent=2));reports.append({k:finding[k] for k in ('case','observations','classification')});print(label,'passed',flush=True)
 (out/'result.json').write_text(json.dumps({'status':'passed','head':subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip(),'cases':reports,'scope':'4 isolated seven-actor four-day synthetic probes; no production change'},indent=2))
if __name__=='__main__':
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',type=Path,required=True);a=p.parse_args();run(a.output.resolve())
