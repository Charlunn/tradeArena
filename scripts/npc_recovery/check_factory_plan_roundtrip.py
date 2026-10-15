"""Isolated four-day actual NPC/physical run and authoritative archive replay."""
from collections import Counter
from datetime import date
from hashlib import sha256
from pathlib import Path
import json,time
from arena.room import TrainingRoom,token_hash
from arena.config import load_rules_for_date
from arena.server import save_room,load_room
from arena.engine_version import ENGINE_FINGERPRINT
root=Path('output/npc-recovery/factory-plan-four-day');root.mkdir(parents=True,exist_ok=True)
archive=root/'factoryplan1.json'
if archive.exists():raise RuntimeError('refusing to overwrite existing primary archive')
def digest(value):return sha256(json.dumps(value,sort_keys=True,separators=(',',':')).encode()).hexdigest()
start=time.monotonic();day=date(2026,10,28)
r=TrainingRoom(load_rules_for_date(day),day,42,token_hash('synthetic-plan-host'),token_hash('synthetic-plan-invite'),roster_settings={'physical_quantity_multiplier':30},physical_options={'npc_policy':'enterprise-reconstruction-v1','npc_arrivals':True,'npc_production_plans':True})
r.start()
while not r.finished:r.advance_day()
save_room('factoryplan1',r,directory=root)
records=[a for state in r.npc_states.values() for a in state.production_assessments.values()]
result={'fingerprint':ENGINE_FINGERPRINT,'synthetic_fixture':True,'participants':len(r.roster),'points':r.physical.step,'orders':len(r.market.orders),'trades':len(r.market.trades),'production_decision_reasons':dict(Counter(x['reason'] for x in records)),'chosen_modes':dict(Counter(x['mode'] for x in records if x.get('applied'))),'run_save_seconds':time.monotonic()-start,'events_sha256':digest(r.market.events),'npc_states_sha256':digest({k:v.export() for k,v in r.npc_states.items()}),'production_plans_sha256':digest({k:{str(d):mode for d,mode in v.plans.items()} for k,v in r.production.items()}),'archive_sha256':sha256(archive.read_bytes()).hexdigest(),'statements':{a:r.statement_totals(a) for a in ('load_cement_002','gen_hydro_001')}}
assert result['chosen_modes'].get('avoid_peak',0)>0
assert not any(c['type']=='production_plan' for c in r.commands)
restored_start=time.monotonic();q=load_room('factoryplan1',directory=root)
assert digest(q.market.events)==result['events_sha256']
assert digest({k:v.export() for k,v in q.npc_states.items()})==result['npc_states_sha256']
assert digest({k:{str(d):mode for d,mode in v.plans.items()} for k,v in q.production.items()})==result['production_plans_sha256']
for a,value in result['statements'].items():assert q.statement_totals(a)==value
assert sha256(archive.read_bytes()).hexdigest()==result['archive_sha256']
result.update(replay_seconds=time.monotonic()-restored_start,status='four_day_kernel_and_authoritative_replay_passed_not_full_acceptance')
(root/'result.json').write_text(json.dumps(result,indent=2));print(json.dumps(result),flush=True)
