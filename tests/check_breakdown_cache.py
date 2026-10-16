"""Exact per-actor cache equivalence and invalidation, without shared observations."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from datetime import date,timedelta
from types import SimpleNamespace
from arena.config import load_rules_for_date
from arena.room import TrainingRoom,token_hash
from tests.unified_fixture import WorldAPITestCase
from copy import deepcopy
day=date(2026,10,1)
r=TrainingRoom(load_rules_for_date(day),day,73,token_hash('host'),token_hash('invite'),roster_saved=WorldAPITestCase.small_roster())
w=r.physical
for key,m in w.production.items():
 a=w._breakdown(key,day,True);b=w._breakdown(key,day,False)
 assert a is b
 assert dict(a)==m.actual_breakdown(day)
 m.curtailments.append(SimpleNamespace(day=day,start_point=0,end_point=4,fraction=.5))
 for mode in (True,False):
  got=w._breakdown(key,day,mode)
  assert dict(got)==m.actual_breakdown(day,apply_curtail=mode)
 assert w._breakdown(key,day,True) is not w._breakdown(key,day,False)
 other=day+timedelta(days=1)
 assert w._breakdown(key,other,False) is w._breakdown(key,other,True)
 clone=deepcopy(w)
 assert clone._production_cache is not w._production_cache
print({'passed':True,'actors':len(w.production),'checks':'identical no-event views, event invalidation, other-date isolation, copy container isolation'})
