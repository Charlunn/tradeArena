"""Bounded same-seed physical diagnostics, not empirical calibration or UI acceptance."""
import json,time,argparse
from datetime import date
from pathlib import Path
from arena.room import TrainingRoom,token_hash
from arena.config import load_rules_for_date
from arena.engine_version import ENGINE_FINGERPRINT
parser=argparse.ArgumentParser();parser.add_argument('--output',type=Path,default=Path('output/calibration-20261015'));args=parser.parse_args()
out=args.output;out.mkdir(parents=True,exist_ok=True)
for month,scenario in [(1,'normal'),(8,'normal'),(10,'normal'),(10,'light_load'),(10,'tight'),(10,'cloudy')]:
 day=date(2026,month,12);start=time.monotonic()
 r=TrainingRoom(load_rules_for_date(day),day,42,token_hash('causal-diagnostic-host'),token_hash('causal-diagnostic-invite'),roster_settings={'physical_quantity_multiplier':30},physical_options={'npc_enabled':False,'scenario':scenario},training_end_day=day)
 r.start()
 while not r.finished:r.advance_tick()
 rows=[]
 for row in r.physical.rows:
  kinds={kind:[k for k,a in r.physical.assets.items() if a['kind']==kind] for kind in ('solar','wind','hydro','thermal')}
  rows.append({'point':row['point'],'rt':row['user_price_yuan_per_mwh'],'da':r.day_ahead_results[str(day)]['prices'][row['point']]*1000,'demand_mw':sum(row['requested_mw'].values()),'shortage_mw':sum(row['unserved_mw'].values()),'imports_mw':row['asset_generation_mw']['physical_import'],'dump_mw':sum(row['dump_mw'].values()),'generation_mw':{kind:sum(row['asset_generation_mw'][k] for k in keys) for kind,keys in kinds.items()},'available_mw':{kind:sum(row['generation_bounds'][k][1] for k in keys) for kind,keys in kinds.items()},'balance_mwh':sum(row['meters_mwh'].values())})
 summary={}
 for name,subset in [('all',rows),('midday_10_17',rows[40:68]),('evening_18_23',rows[72:92])]:
  summary[name]={k:sum(x[k] for x in subset)/len(subset) for k in ('rt','da','demand_mw','shortage_mw','imports_mw','dump_mw')}
  summary[name].update(rt_floor_fraction=sum(abs(x['rt']-80)<1e-6 for x in subset)/len(subset),da_floor_fraction=sum(abs(x['da']-80)<1e-6 for x in subset)/len(subset))
 result={'fingerprint':ENGINE_FINGERPRINT,'day':str(day),'scenario':scenario,'seed':42,'quantity_multiplier':30,'npc_enabled':False,'synthetic_not_empirical':True,'seconds':time.monotonic()-start,'summary':summary,'rows':rows}
 (out/f'{day}-{scenario}.json').write_text(json.dumps(result,indent=2)+'\n')
 print(json.dumps({k:v for k,v in result.items() if k!='rows'}),flush=True)
