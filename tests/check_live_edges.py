"""Targeted admission-starvation and immutable-derived-cache regressions."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from datetime import date
from copy import deepcopy
from types import SimpleNamespace,MethodType
from unittest.mock import patch
from arena.arrival_ingress import IngressGate
from arena.training_clock import TrainingClock
from arena import server
from arena.room import TrainingRoom,token_hash
from arena.config import load_rules_for_date
from tests.unified_fixture import WorldAPITestCase

gate=IngressGate();day='2026-10-01';clock=TrainingClock('timed',60)
clock.begin();clock._anchor=0
room=SimpleNamespace(uses_enterprise_arrivals=False,clock=clock,trading_day=date.fromisoformat(day),current_point=40)
early=gate.admit('gate00000001',lambda now:(day,40,0,'','trading'))
late=[gate.admit('gate00000001',lambda now:(day,40,0,'','transition')) for _ in range(50)]
with patch.object(server,'ARRIVAL_GATE',gate),patch.object(server,'_advance_clock_once') as advance:
 assert not server._drain_room_clock('gate00000001',room)
 gate.release(early)
 assert server._drain_room_clock('gate00000001',room)
 assert advance.call_count==1
for t in late:gate.release(t)
print('PASS late request backlog does not starve a due clock')

def make():
 return TrainingRoom(load_rules_for_date(date.fromisoformat(day)),date.fromisoformat(day),73,token_hash('host'),token_hash('invite'),roster_saved=WorldAPITestCase.small_roster(),horizon_days=1,clock_options={'preparation_seconds':5},physical_options={'npc_enabled':False})
a,b=make(),make()
def plain_breakdown(self,key,day,curtail=True):
 m=self.production[key];signature=(key,day,curtail,m.plans.get(day),m.recovery_targets.get(day),len(m.curtailments))
 if signature not in self._production_cache:self._production_cache[signature]=m.actual_breakdown(day,apply_curtail=curtail)
 return self._production_cache[signature]
b.physical._breakdown=MethodType(plain_breakdown,b.physical)
a.start();b.start()
c=deepcopy(a);key=next(iter(a.physical._production_cache));old=a.physical._production_cache[key]['gross_mwh'][0]
assert c.physical._production_cache[key] is a.physical._production_cache[key]
try:c.physical._production_cache[key]['gross_mwh'][0]=old+1
except TypeError:pass
else:raise AssertionError('shared cache allowed mutation')
assert a.physical._production_cache[key]['gross_mwh'][0]==old
while not a.finished:a.advance_day();b.advance_day()
assert a.physical.rows==b.physical.rows
assert a.interval_ledger==b.interval_ledger
assert a.monthly_adjustment_ledger==b.monthly_adjustment_ledger
print('PASS frozen-derived-cache run equals original mutable cache; shared mutation rejected')
