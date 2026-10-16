"""Candidate queue isolation and immutable-event copy equivalence."""
import sys,time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from copy import deepcopy
from datetime import date
from arena.npc_arrivals import Arrival,ArrivalQueue
q=ArrivalQueue(73,date(2026,10,1))
for i in range(4000):q.push(at=i+1,actor_id='synthetic-'+str(i),kind='attention',payload={'nested':[i]},event_id='event-'+str(i))
a=deepcopy(q)
assert a is not q and a._heap is not q._heap and a._seen is not q._seen
assert all(x is y for x,y in zip(a._heap,q._heap))
event=a.pop_due(10);event.payload()['nested'].append(99)
assert len(q._heap)==4000 and len(a._heap)==3999 and event.payload()['nested']==[0]
original=Arrival.__deepcopy__;start=time.perf_counter();deepcopy(q);optimized=time.perf_counter()-start
del Arrival.__deepcopy__
try:
 start=time.perf_counter();baseline=deepcopy(q);normal=time.perf_counter()-start
finally:Arrival.__deepcopy__=original
assert baseline._heap==q._heap and baseline._seen==q._seen
class Extra(Arrival):pass
extra=Extra(1,'tie','event','actor','attention','{}');object.__setattr__(extra,'mutable',[])
copy=deepcopy(extra);copy.mutable.append(1);assert extra.mutable==[]
changed=Arrival(1,'tie','event','actor','attention','{}');object.__setattr__(changed,'mutable',[])
copy=deepcopy(changed);copy.mutable.append(1);assert changed.mutable==[]
class PrivateSlot(Arrival):
 __slots__=('__cache',)
extra=PrivateSlot(1,'tie','event','actor','attention','{}')
object.__setattr__(extra,'_PrivateSlot__cache',[])
copy=deepcopy(extra);copy._PrivateSlot__cache.append(1);assert extra._PrivateSlot__cache==[]
print({'passed':True,'events':4000,'copy_seconds':optimized,'baseline_seconds':normal})

q.alias=q._seen
copied=deepcopy(q)
assert copied.alias is copied._seen and copied._seen is not q._seen
q._seen['mutable-test']=[]
copied=deepcopy(q);copied._seen['mutable-test'].append(1)
assert q._seen['mutable-test']==[]
class QueueSlot(ArrivalQueue):
 __slots__=('__state',)
sub=QueueSlot(73,date(2026,10,1));sub._QueueSlot__state=[]
copied=deepcopy(sub);copied._QueueSlot__state.append(1)
assert sub._QueueSlot__state==[]
print({'queue_copy_isolation':True,'aliases':True,'mutable_fallback':True,'private_slots':True})

q.state=q.__dict__
copied=deepcopy(q)
assert copied.state is copied.__dict__
class StateQueue(ArrivalQueue):
 def __getstate__(self):
  return {**self.__dict__,'transformed':True}
 def __setstate__(self,state):
  self.__dict__.update(state)
sub=StateQueue(1,date(2026,10,1));assert deepcopy(sub).transformed is True
print({'attribute_dictionary_alias':True,'subclass_reduction':True})
