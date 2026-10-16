"""Full synthetic month and exact command replay on the packaged runtime."""
import sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
import faulthandler,gc,hashlib,json,os,platform,time,math
from datetime import date
faulthandler.enable()
from arena.room import TrainingRoom,token_hash
from arena.config import load_rules_for_date
from arena.engine_version import ENGINE_FINGERPRINT
from arena.preseason import open_bidding,close_bidding
from arena.server import save_room,load_room
OUT=ROOT/'output/live-month-windows';OUT.mkdir(parents=True,exist_ok=True)

def peak_bytes():
 if os.name!='nt':
  import resource
  return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss*1024
 import ctypes
 from ctypes import wintypes
 class Counters(ctypes.Structure):
  _fields_=[('cb',wintypes.DWORD),('PageFaultCount',wintypes.DWORD)]+[(key,ctypes.c_size_t) for key in ('PeakWorkingSetSize','WorkingSetSize','QuotaPeakPagedPoolUsage','QuotaPagedPoolUsage','QuotaPeakNonPagedPoolUsage','QuotaNonPagedPoolUsage','PagefileUsage','PeakPagefileUsage')]
 p=Counters();p.cb=ctypes.sizeof(p)
 kernel=ctypes.WinDLL('kernel32');kernel.GetCurrentProcess.restype=wintypes.HANDLE
 psapi=ctypes.WinDLL('psapi');psapi.GetProcessMemoryInfo.argtypes=[wintypes.HANDLE,ctypes.POINTER(Counters),wintypes.DWORD]
 if not psapi.GetProcessMemoryInfo(kernel.GetCurrentProcess(),ctypes.byref(p),p.cb):raise ctypes.WinError()
 return p.PeakWorkingSetSize

def digest(value):
 h=hashlib.sha256()
 for part in json.JSONEncoder(sort_keys=True,default=str,separators=(',',':')).iterencode(value):h.update(part.encode())
 return h.hexdigest()

def hashes(room):
 return {key:digest(value) for key,value in {'preseason':room.preseason,'opening':room.contract_book.records,'market':room.market.events,'day_ahead':room.day_ahead_results,'ledger':room.interval_ledger}.items()}

def save(name,value):
 (OUT/name).write_text(json.dumps(value,indent=2),encoding='utf-8')

metadata={'engine_fingerprint':ENGINE_FINGERPRINT,'python':sys.version,'platform':platform.platform(),'cpu_count':os.cpu_count(),'scope':'1350-entity 31-day synthetic economic engine and independent authoritative replay; UI acceptance is separate'}
save('runtime.json',metadata);print('RUNTIME',json.dumps(metadata),flush=True)
began=time.monotonic();day=date(2026,10,1)
room=TrainingRoom(load_rules_for_date(day),day,73,token_hash('synthetic-host'),token_hash('synthetic-invite'),roster_settings={'physical_quantity_multiplier':30},clock_options={'mode':'manual','preparation_seconds':30,'auto_continue':True},physical_options={'preseason_auction':True,'npc_enabled':True,'npc_policy':'enterprise-reconstruction-v1','npc_arrivals':True})
print('OPENING SEALED AUCTION',flush=True);open_bidding(room)
print('CLEARING SEALED AUCTION',flush=True);close_bidding(room)
print('STARTING PREPARATION',flush=True);room.start()
while not room.finished:
 room.advance_day();print('FORWARD',room.trading_day,room.physical.step,len(room.market.trades),round(time.monotonic()-began,1),flush=True)
assert room.physical.step==2976
for row in room.interval_ledger:
 assert all(math.isfinite(row[key]) for key in ('cash_balance_yuan','sum_meter_mwh','sum_contract_mwh','sum_contract_cash_yuan'))
 assert abs(row['cash_balance_yuan'])<1e-6
 assert abs(row['sum_contract_mwh'])<1e-6
 assert abs(row['sum_contract_cash_yuan'])<1e-5
for order in room.market.orders.values():
 assert math.isfinite(order.price) and math.isfinite(order.quantity_mwh)
 if order.market_type=='continuous':assert room.rules.fusion_price_min<=order.price<=room.rules.fusion_price_max

assert max(room.market.actions_used(actor) for actor in room.seats)<=room.rules.max_monthly_actions
save_room('livemonth001',room,directory=OUT)
expected=hashes(room)
if os.environ.get("PERFORMANCE_EQUIVALENCE")=="1":
 baseline=json.loads((ROOT/"tests/reference/live_baseline_hashes.json").read_text())
 assert expected==baseline, "performance changes altered baseline economic hashes"
result={**metadata,'finished':room.finished,'points':room.physical.step,'entities':len(room.roster),'trading_seats':len(room.seats),'orders':len(room.market.orders),'fusion_trades':len(room.market.trades),'opening_matched_mwh':sum(v['quantity_units'] for v in room.preseason['results'].values())/1e9,'max_actions':max(room.market.actions_used(actor) for actor in room.seats),'seconds':time.monotonic()-began,'process_peak_bytes':peak_bytes(),'hashes':expected}
save('simulation.json',result);print('SIMULATION COMPLETE',json.dumps(result),flush=True)
del room;gc.collect();began=time.monotonic()
room=load_room('livemonth001',directory=OUT,progress=lambda done,total:print('REPLAY',done,total,round(time.monotonic()-began,1),flush=True))
actual=hashes(room)
if actual!=expected:
 save('mismatch.json',{'expected':expected,'actual':actual});raise AssertionError('authoritative replay hashes differ')
replay={**metadata,'exact':True,'seconds':time.monotonic()-began,'hashes':actual,'process_lifetime_peak_bytes':peak_bytes()}
save('replay.json',replay);print('REPLAY COMPLETE',json.dumps(replay),flush=True)
