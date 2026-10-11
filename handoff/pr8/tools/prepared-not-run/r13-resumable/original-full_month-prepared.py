"""Run the actual default 1350-subject engine; never used as browser proof."""
from datetime import date
from pathlib import Path
import json, sys, time, subprocess, hashlib, argparse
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

parser=argparse.ArgumentParser()
parser.add_argument('--repo',type=Path,required=True)
parser.add_argument('--expected-sha',required=True)
parser.add_argument('--output',type=Path,required=True)
args=parser.parse_args()
REPO=args.repo.resolve()
sha=source_guard(REPO,args.expected_sha)
out=args.output.resolve()
if out.exists():
    raise SystemExit('Output must be absent; preserve all prior and partial evidence: '+str(out))
out.mkdir(parents=True,exist_ok=False)
sys.path.insert(0,str(REPO))
from arena.config import load_rules_for_date
from arena.room import TrainingRoom, token_hash
from arena.server import save_room, load_room
source_guard(REPO,args.expected_sha)
start=time.monotonic()
room=TrainingRoom(load_rules_for_date(date(2026,10,1)),date(2026,10,1),73,
    token_hash('synthetic-month-host'),token_hash('synthetic-month-invite'),
    physical_options={'scenario':'normal','npc_enabled':True},
    horizon_days=None,training_end_day=date(2026,10,31))
def digest(r):
    data={'physics':r.physical.rows,'ledger':r.interval_ledger,'commands':r.commands,
          'events':r.market.events,'adjustments':r.settlement_adjustments,
          'adjustment_pool':r.monthly_adjustment_ledger}
    h=hashlib.sha256()
    for chunk in json.JSONEncoder(sort_keys=True,default=str,allow_nan=False).iterencode(data):
        h.update(chunk.encode())
    return h.hexdigest()
assert len(room.roster)==1350, 'Required actual default1350 roster'
assert room.npc_enabled is True, 'Required NPC enabled'
assert room.training_end_day==date(2026,10,31) and room.start_day==date(2026,10,1)
room.start()
while not room.finished:
    room.advance_day()
    print(json.dumps({'sha':sha,'day':str(room.trading_day),'points':len(room.physical.rows),
                     'trades':len(room.market.trades),'elapsed':round(time.monotonic()-start,1)}),flush=True)
assert room.finished and len(room.physical.rows)==2976 and len(room.interval_ledger)==2976, 'Required finished31-day2976-point room'
source_guard(REPO,args.expected_sha)
save_room('fullmonth001',room,directory=out)
before=digest(room)
summary={'sha':sha,'repo':str(REPO),'python_version':sys.version.split()[0],'utf8_mode':sys.flags.utf8_mode,'npc_enabled':room.npc_enabled,'start_day':str(room.start_day),'training_end_day':str(room.training_end_day),'roster':len(room.roster),'points':len(room.physical.rows),'intervals':len(room.interval_ledger),
 'trades':len(room.market.trades),'orders':len(room.market.orders),'adjustments':sum(map(len,room.settlement_adjustments.values())),
 'pending':sum(r['pending_reference_accounts'] for r in room.monthly_adjustment_ledger),
 'finished':room.finished,'financial_finalized':room.financial_finalized,'digest':before,
 'max_meter_residual':max(abs(r['sum_meter_mwh']) for r in room.interval_ledger),
 'max_contract_residual':max(abs(r['sum_contract_mwh']) for r in room.interval_ledger),
 'max_cash_residual':max(abs(r['cash_balance_yuan']) for r in room.interval_ledger)}
with (out/'summary.json').open('x',encoding='utf-8') as stream:
    stream.write(json.dumps(summary,indent=2))
print(json.dumps(summary),flush=True)
