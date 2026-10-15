from arena.room import TrainingRoom,token_hash
from arena.config import load_rules_for_date
from arena.server import save_room,load_room
from arena.engine_version import ENGINE_FINGERPRINT
from arena import finished_checkpoint as cp
from datetime import date
from pathlib import Path
from hashlib import sha256
import time,json,gc,resource
root=Path('output/npc-recovery/arrival-full-month-final')
if (root/'arrivemonth1.json').exists():
 raise RuntimeError('Existing benchmark archive retained; use verify_arrival_month.py or choose a new isolated output directory')
root.mkdir(parents=True,exist_ok=True)
def digest(v):return sha256(json.dumps(v,sort_keys=True,separators=(',',':')).encode()).hexdigest()
def rss():
 for s in Path('/proc/self/status').read_text().splitlines():
  if s.startswith('VmRSS:'):return int(s.split()[1])
start=time.monotonic();day=date(2026,10,1)
r=TrainingRoom(load_rules_for_date(day),day,42,token_hash('synthetic-host'),token_hash('synthetic-invite'),physical_options={'npc_policy':'enterprise-reconstruction-v1','finished_checkpoint':True,'npc_arrivals':True})
r.start();print('engine',ENGINE_FINGERPRINT,flush=True)
while not r.finished:
 r.advance_day();before=time.monotonic();save_room('arrivemonth1',r,directory=root)
 print('day',r.trading_day,'finished',r.finished,'orders',len(r.market.orders),'trades',len(r.market.trades),'save_seconds',round(time.monotonic()-before,3),'rss_kib',rss(),'elapsed',round(time.monotonic()-start,2),flush=True)
 if rss()>3600*1024:raise RuntimeError('memory guard; archive preserved')
summary={'engine_fingerprint':ENGINE_FINGERPRINT,'participants':len(r.roster),'points':r.physical.step,'orders':len(r.market.orders),'trades':len(r.market.trades),'events_sha256':digest(r.market.events),'states_sha256':digest({a:s.export() for a,s in r.npc_states.items()}),'statements':{actor:r.statement_totals(actor) for actor in ('load_cement_002','gen_hydro_001')},'run_save_seconds':time.monotonic()-start,'run_end_rss_kib':rss(),'status':'run_complete_cache_pending'}
(root/'result.json').write_text(json.dumps(summary,indent=2))
worker=cp._CACHE_WORKER;assert worker is not None;worker.join(1800)
if worker.is_alive():raise RuntimeError('cache still running beyond benchmark window; archive retained')
p=root/'arrivemonth1.json';cache=cp.cache_path(root,'arrivemonth1',cp.archive_digest(p));assert cache.exists(),'optional cache failed; see log'
summary.update(cache_ready_elapsed=time.monotonic()-start,cache_bytes=cache.stat().st_size,status='cache_ready_restore_pending');(root/'result.json').write_text(json.dumps(summary,indent=2));print('cache ready',summary['cache_bytes'],summary['cache_ready_elapsed'],flush=True)
del r;gc.collect();t=time.monotonic();q=load_room('arrivemonth1',directory=root)
assert digest(q.market.events)==summary['events_sha256']
assert digest({a:s.export() for a,s in q.npc_states.items()})==summary['states_sha256']
for actor,value in summary['statements'].items():assert q.statement_totals(actor)==value
summary.update(status='full_month_checkpoint_event_state_and_statement_passed',cached_restore_and_verify_seconds=time.monotonic()-t,restore_rss_kib=rss(),peak_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,total_seconds=time.monotonic()-start)
(root/'result.json').write_text(json.dumps(summary,indent=2));print(json.dumps(summary),flush=True)
