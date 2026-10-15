"""Construction-only generic generation cache preserves each actor's plan."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from datetime import date,timedelta
from arena.room import TrainingRoom,token_hash
from arena.config import load_rules_for_date
r=TrainingRoom(load_rules_for_date(date(2026,10,1)),date(2026,10,1),73,token_hash('h'),token_hash('i'))
r._opening_baseline_cache={};checks=0
for d in [r.start_day,r.start_day+timedelta(days=30)]:
 for p in r.roster:
  if p.kind!='generator':continue
  r.generation_plans[p.id,d]=.73 if p.id.endswith('1') else 1.
  for h in range(24):
   assert r._initial_contract_forecast(p.id,d,h)==r._forecast(p.id,d,h);checks+=1
 assert len(r._opening_baseline_cache['generators'])<=16*24
assert r._opening_baseline_cache['day']==d
del r._opening_baseline_cache
assert r._initial_contract_forecast(p.id,d,0)==r._forecast(p.id,d,0) if p.kind=='generator' else True
print({'passed':True,'exact_hourly_comparisons':checks,'cache_scope':'one synchronous opening construction, one date'})
