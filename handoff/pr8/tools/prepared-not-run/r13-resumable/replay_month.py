from pathlib import Path
import ctypes,os,hashlib,json,sys,subprocess,time,argparse,shutil,sqlite3,contextlib
def source_guard(repo, expected_sha):
    if sys.version_info[:2] != (3, 12):
        raise SystemExit('Required Python3.12 before engine import')
    if sys.flags.utf8_mode != 1 or sys.stdout.encoding.lower().replace('-', '') != 'utf8':
        raise SystemExit('Required -X utf8 before engine import')
    if len(expected_sha) != 40 or any(c not in '0123456789abcdef' for c in expected_sha):
        raise SystemExit('Expected full lowercase commit SHA')
    actual = subprocess.check_output(['git','-C',str(repo),'rev-parse','HEAD'],text=True,encoding='utf-8').strip()
    if actual != expected_sha:
        raise SystemExit('Source HEAD differs from expected SHA')
    dirty = subprocess.check_output(['git','-C',str(repo),'status','--porcelain','--untracked-files=no'],text=True,encoding='utf-8').strip()
    if dirty:
        raise SystemExit('Tracked source must be clean')
    return actual

def free_bytes():
    if os.name!='nt':raise SystemExit('Windows resource guard required')
    class Memory(ctypes.Structure):
        _fields_=[('length',ctypes.c_ulong),('load',ctypes.c_ulong)]+[(n,ctypes.c_ulonglong) for n in ['totalPhys','availPhys','totalPage','availPage','totalVirtual','availVirtual','availExtended']]
    value=Memory();value.length=ctypes.sizeof(value)
    call=ctypes.WinDLL('kernel32',use_last_error=True).GlobalMemoryStatusEx
    call.argtypes=[ctypes.POINTER(Memory)];call.restype=ctypes.c_int
    if not call(ctypes.byref(value)):raise ctypes.WinError(ctypes.get_last_error())
    return int(value.availPhys)


parser=argparse.ArgumentParser()
parser.add_argument('--repo',type=Path,required=True)
parser.add_argument('--expected-sha',required=True)
parser.add_argument('--input',type=Path,required=True)
parser.add_argument('--output',type=Path,required=True)
args=parser.parse_args()
REPO=args.repo.resolve()
sha=source_guard(REPO,args.expected_sha)
input_dir=args.input.resolve()
out=args.output.resolve()
if out.exists():
    raise SystemExit('Replay output must be absent; preserve prior evidence: '+str(out))
if input_dir == out or not input_dir.is_dir():
    raise SystemExit('Explicit existing full-month input directory required')
summary=json.loads((input_dir/'summary.json').read_text(encoding='utf-8'))
if summary['sha'] != args.expected_sha:
    raise SystemExit('Input summary SHA differs from expected SHA; no engine import or replay')
if summary['roster'] != 1350 or summary['points'] != 2976 or summary['intervals'] != 2976 or summary['finished'] is not True:
    raise SystemExit('Input must be actual completed default1350/31-day2976 output')
if summary.get('npc_enabled') is not True:
    raise SystemExit('Input must explicitly confirm NPC=true')
out.mkdir(parents=True,exist_ok=False)
available=free_bytes()
if available<1073741824:
    with (out/'first-error.json').open('x',encoding='utf-8') as stream:
        json.dump({'kind':'resource_guard','free_physical_bytes':available,'input_unchanged':str(input_dir),'sha':sha,'error':'Below1GiB before normal replay; no engine replay admitted'},stream,indent=2)
    raise SystemExit(75)
sys.path.insert(0,str(REPO))
from arena.server import load_room
start=time.monotonic()
# Normal load can append deferred decisions. Replay a separate complete copy,
# preserving the original completed evidence and its decision index.
replay_data=out/'replay-data'
replay_data.mkdir()
shutil.copy2(input_dir/'fullmonth001.json',replay_data/'fullmonth001.json')
if (input_dir/'decisions.sqlite3').is_file():
    with contextlib.closing(sqlite3.connect((input_dir/'decisions.sqlite3').as_uri()+'?mode=ro',uri=True)) as source_db:
        with contextlib.closing(sqlite3.connect(replay_data/'decisions.sqlite3')) as dest_db:
            source_db.backup(dest_db)
room=load_room('fullmonth001',directory=replay_data)
assert len(room.roster)==1350 and len(room.physical.rows)==2976 and room.finished
assert len(room.interval_ledger)==2976 and room.npc_enabled is True
source_guard(REPO,args.expected_sha)
data={'physics':room.physical.rows,'ledger':room.interval_ledger,'commands':room.commands,
      'events':room.market.events,'adjustments':room.settlement_adjustments,
      'adjustment_pool':room.monthly_adjustment_ledger}
h=hashlib.sha256()
for chunk in json.JSONEncoder(sort_keys=True,default=str,allow_nan=False).iterencode(data): h.update(chunk.encode())
result={'sha':sha,'repo':str(REPO),'input':str(input_dir),'roster':len(room.roster),'finished':room.finished,'npc_enabled':room.npc_enabled,'intervals':len(room.interval_ledger),'financial_finalized':room.financial_finalized,'pending':sum(r['pending_reference_accounts'] for r in room.monthly_adjustment_ledger),
 'fresh_process':True,'expected_digest':summary['digest'],'actual_digest':h.hexdigest(),
 'exact_match':h.hexdigest()==summary['digest'],'points':len(room.physical.rows),
 'elapsed_seconds':time.monotonic()-start}
with (out/'replay.json').open('x',encoding='utf-8') as stream:
    stream.write(json.dumps(result,indent=2))
print(json.dumps(result),flush=True)
if not result['exact_match']: raise SystemExit(1)
