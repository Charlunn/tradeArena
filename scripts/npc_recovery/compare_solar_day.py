"""One-day causal diagnostic; run unchanged with old and candidate import roots."""
import json,sys,time
from datetime import date
from pathlib import Path
from arena.room import TrainingRoom,token_hash
from arena.config import load_rules_for_date
from arena.engine_version import ENGINE_FINGERPRINT
start=time.monotonic();day=date(2026,10,12)
r=TrainingRoom(load_rules_for_date(day),day,42,token_hash('diagnostic-host'),token_hash('diagnostic-invite'),roster_settings={'physical_quantity_multiplier':30},physical_options={'npc_enabled':False},training_end_day=day)
r.start()
while not r.finished:r.advance_tick()
rows=[]
for row in r.physical.rows:
 solar=[k for k,a in r.physical.assets.items() if a['kind']=='solar']
 thermal=[k for k,a in r.physical.assets.items() if a['kind']=='thermal']
 rows.append({'point':row['point'],'cloud':row['cloud'],'wind':row['wind_factor'],'solar_available_mw':sum(row['generation_bounds'][k][1] for k in solar),'solar_generated_mw':sum(row['asset_generation_mw'][k] for k in solar),'thermal_mw':sum(row['asset_generation_mw'][k] for k in thermal),'imports_mw':row['asset_generation_mw']['physical_import'],'net_demand_mw':sum(row['requested_mw'].values()),'shortage_mw':sum(row['unserved_mw'].values()),'rt_yuan_per_mwh':row['user_price_yuan_per_mwh'],'da_yuan_per_mwh':r.day_ahead_results[str(day)]['prices'][row['point']]*1000,'dump_mw':sum(row['dump_mw'].values()),'balance_mwh':sum(row['meters_mwh'].values()),'line_utilization':{l['id']:abs(row['flows_mw'][l['id']])/l['capacity_mw'] for l in row['lines']}})
res={'fingerprint':ENGINE_FINGERPRINT,'day':str(day),'seed':42,'participants':len(r.roster),'npc_enabled':False,'quantity_multiplier':30,'elapsed_seconds':time.monotonic()-start,'points':rows}
Path(sys.argv[1]).write_text(json.dumps(res,indent=2))
print(json.dumps({k:v for k,v in res.items() if k!='points'}),flush=True)
