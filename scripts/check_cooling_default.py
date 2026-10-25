"""Per-version compatible default-scene oracle. Never edits archive fingerprints."""
import argparse,json,sys,time
from pathlib import Path
p=argparse.ArgumentParser();p.add_argument('--source',type=Path,required=True);p.add_argument('--output',type=Path,required=True);p.add_argument('--mode',choices=['cost_plus','fixed_price'],required=True);a=p.parse_args()
sys.path.insert(0,str(a.source.resolve()))
from dataclasses import asdict,replace
from datetime import date
from unittest.mock import patch
from arena import server
from arena.room import TrainingRoom,token_hash
from arena.config import load_rules_for_date
from arena.roster import make_roster
from arena.management import Management
from arena.engine_version import ENGINE_FINGERPRINT
from scripts.check_long_enterprise import audit_fixture
from scripts.matched_cold_metadata import business
from scripts.target_scale_http import audit_digest,sha
assert Path(server.__file__).resolve()==a.source.resolve()/'arena/server.py'
a.output.mkdir(parents=True,exist_ok=False);data=a.output/'data';data.mkdir();roster={p.id:p for p in make_roster()};owner='retailer_033';clients=('load_data_center_008','load_food_processing_010');start=date(2026,10,29)
rows=[roster['gen_'+k+'_001'] for k in ('solar','wind','hydro','thermal')]+[replace(roster[c],kind='retail_customer',side='none',claimable=False,retailer_id=owner) for c in clients]+[replace(roster[owner],client_ids=clients)]
r=TrainingRoom(replace(load_rules_for_date(start),initial_user_contract_ratio=0.),start,73,token_hash('virtual-host'),token_hash('virtual-invite'),training_end_day=date(2026,11,1),roster_saved=[asdict(p) for p in rows],roster_settings={'generation_scale':1,'industry_base_load_factor':.07},clock_options={'mode':'manual'},physical_options={'npc_enabled':True,'npc_arrivals':True,'npc_policy':'enterprise-reconstruction-v1','npc_production_plans':True,'retail_contract':{'mode':a.mode,'rate_yuan_per_mwh':5. if a.mode=='cost_plus' else 260.}})
r.room_id='cooldefault1';r.record_decisions=True;day=0;began=time.perf_counter()
with audit_fixture(),patch.object(server,'utc_now',return_value='2026-10-29T00:00:00.000+00:00'):
 r.start()
 while not r.finished:
  r.advance_tick()
  current=r.physical.step//96
  if current!=day:server.save_room(r.room_id,r,directory=data);day=current
 server.save_room(r.room_id,r,directory=data)
expected=business(r);audit=audit_digest(data/'decisions.sqlite3');archive_sha=sha(data/(r.room_id+'.json'))
restored=server.load_room(r.room_id,directory=data,management=Management(data/'management.json'));assert business(restored)==expected;assert audit_digest(data/'decisions.sqlite3')==audit;assert sha(data/(r.room_id+'.json'))==archive_sha
(a.output/'result.json').write_text(json.dumps({'status':'passed','source':str(a.source),'engine_fingerprint':ENGINE_FINGERPRINT,'mode':a.mode,'business':expected,'audit':audit,'archive_sha256':archive_sha,'sqlite_sha256':sha(data/'decisions.sqlite3'),'points':r.physical.step,'orders':len(r.market.orders),'trades':len(r.market.trades),'seconds':time.perf_counter()-began,'scope':'default absent cooling,7 actors4 days,native NPC,per-version own strict replay; timing not an optimization benchmark'},indent=2)+'\n')
