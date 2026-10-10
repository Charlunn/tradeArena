"""PREPARED_NOT_RUN: default1350/NPCtrue/31day2976 with daily normal checkpoints."""
from datetime import date, datetime, timezone
from pathlib import Path
import argparse, contextlib, ctypes, hashlib, json, os, shutil, sqlite3, subprocess, sys, time, traceback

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


def fingerprint(repo):
    h=hashlib.sha256()
    for path in sorted([*(repo/'arena').glob('*.py'),repo/'worldpilot'/'world.py']):
        h.update(path.name.encode());h.update('\n'.join(path.read_text(encoding='utf-8').splitlines()).encode())
    return h.hexdigest()


def utc():
    return datetime.now(timezone.utc).isoformat()


def file_hash(path):
    h=hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda:stream.read(65536),b''):
            h.update(chunk)
    return h.hexdigest()


def free_bytes():
    if os.name!='nt':raise SystemExit('Windows resource guard required')
    class Memory(ctypes.Structure):
        _fields_=[('length',ctypes.c_ulong),('load',ctypes.c_ulong)]+[(n,ctypes.c_ulonglong) for n in ['totalPhys','availPhys','totalPage','availPage','totalVirtual','availVirtual','availExtended']]
    value=Memory();value.length=ctypes.sizeof(value)
    call=ctypes.WinDLL('kernel32',use_last_error=True).GlobalMemoryStatusEx
    call.argtypes=[ctypes.POINTER(Memory)];call.restype=ctypes.c_int
    if not call(ctypes.byref(value)):raise ctypes.WinError(ctypes.get_last_error())
    return int(value.availPhys)


def atomic_progress(value):
    # Mutable checkpoint index only. Immutable attempts/first errors are separate.
    tmp=out/'progress.pending.json'
    with tmp.open('w',encoding='utf-8') as stream:
        json.dump(value,stream,indent=2);stream.flush();os.fsync(stream.fileno())
    tmp.replace(out/'progress.json')


def record_error(kind):
    value={'time':utc(),'kind':kind,'original_error':traceback.format_exc(),
           'sha':sha,'engine_fingerprint':fp,'last_durable':durable}
    with (out/'errors.jsonl').open('a',encoding='utf-8') as stream:stream.write(json.dumps(value)+'\n')
    first=out/'first-error.json'
    if not first.exists():
        with first.open('x',encoding='utf-8') as stream:json.dump(value,stream,indent=2)


def write_phase(phase,**extra):
    atomic_progress({'schema':1,'time':utc(),'sha':sha,'engine_fingerprint':fp,
        'repo':str(REPO),'room_id':'fullmonth001','phase':phase,'last_durable':durable,**extra})


def checkpoint(completed_day=None,phase='checkpoint_complete'):
    global durable
    source_guard(REPO,args.expected_sha)
    save_room('fullmonth001',room,directory=out)
    durable={'physical_points':len(room.physical.rows),'intervals':len(room.interval_ledger),
        'last_completed_day':completed_day if completed_day is not None else (durable or {}).get('last_completed_day'),
        'trading_day':str(room.trading_day),'finished':room.finished,
        'command_count':len(room.commands),'archive_sha256':file_hash(out/'fullmonth001.json'),
        'pending_decisions_in_memory':len(room.pending_decisions),
        'decision_sqlite_present':(out/'decisions.sqlite3').is_file()}
    write_phase(phase)


def resource_guard(phase):
    available=free_bytes()
    if available<1073741824:
        raise MemoryError('Resource guard at '+phase+': free physical bytes='+str(available)+' <1GiB; no next day operation admitted')
    return available


def digest(r):
    data={'physics':r.physical.rows,'ledger':r.interval_ledger,'commands':r.commands,
          'events':r.market.events,'adjustments':r.settlement_adjustments,
          'adjustment_pool':r.monthly_adjustment_ledger}
    h=hashlib.sha256()
    for chunk in json.JSONEncoder(sort_keys=True,default=str,allow_nan=False).iterencode(data):
        h.update(chunk.encode())
    return h.hexdigest()


parser=argparse.ArgumentParser()
parser.add_argument('--repo',type=Path,required=True)
parser.add_argument('--expected-sha',required=True)
parser.add_argument('--output',type=Path,required=True)
parser.add_argument('--resume-from',type=Path)
args=parser.parse_args()
REPO=args.repo.resolve();sha=source_guard(REPO,args.expected_sha);fp=fingerprint(REPO)
out=args.output.resolve()
if out.exists():raise SystemExit('Unique absent output required; never overwrite previous attempts')
resume=args.resume_from.resolve() if args.resume_from else None
if resume==out:raise SystemExit('Resume source and new output must differ')
if resume:
    prior=json.loads((resume/'progress.json').read_text(encoding='utf-8'))
    if prior.get('sha')!=sha or prior.get('engine_fingerprint')!=fp:raise SystemExit('Resume HEAD/Fingerprint mismatch; no replay')
    if prior.get('phase') not in {'checkpoint_complete','resource_guard_stopped','completed'}:raise SystemExit('Unresolved in-flight command/checkpoint; normal read-only reconciliation required, no blind repeat')
    previous=prior.get('last_durable')
    if not previous or file_hash(resume/'fullmonth001.json')!=previous['archive_sha256']:raise SystemExit('Checkpoint archive does not match durable progress; no replay')
    if previous.get('decision_sqlite_present') and not (resume/'decisions.sqlite3').is_file():raise SystemExit('Previously saved Decision SQLite is missing; never drop prior decisions')
out.mkdir(parents=True,exist_ok=False)
durable=None;room=None;operation_inflight=False;start=time.monotonic()
try:
    if resume:
        shutil.copy2(resume/'fullmonth001.json',out/'fullmonth001.json')
        # Preserve ALL SQLite tables/decisions/annotations; online backup includes WAL state.
        if (resume/'decisions.sqlite3').is_file():
            with contextlib.closing(sqlite3.connect((resume/'decisions.sqlite3').as_uri()+'?mode=ro',uri=True)) as source_db:
                with contextlib.closing(sqlite3.connect(out/'decisions.sqlite3')) as dest_db:source_db.backup(dest_db)
        if file_hash(resume/'fullmonth001.json')!=previous['archive_sha256']:raise RuntimeError('Resume source changed during copy; no continuation')
        durable=previous
    try:
        resource_guard('startup-before-construction-or-replay')
    except MemoryError:
        write_phase('resource_guard_stopped');record_error('startup-resource-guard');raise SystemExit(75)
    sys.path.insert(0,str(REPO))
    from arena.config import load_rules_for_date
    from arena.room import TrainingRoom,token_hash
    from arena.server import save_room,load_room
    from arena.engine_version import ENGINE_FINGERPRINT
    if ENGINE_FINGERPRINT!=fp:raise RuntimeError('Imported engine fingerprint mismatch')
    if resume:
        room=load_room('fullmonth001',directory=out)
        if len(room.physical.rows)!=previous['physical_points'] or len(room.interval_ledger)!=previous['intervals'] or len(room.commands)!=previous['command_count']:
            raise RuntimeError('Normal restored checkpoint prefix differs; no next command')
        durable=previous
    else:
        room=TrainingRoom(load_rules_for_date(date(2026,10,1)),date(2026,10,1),73,
            token_hash('synthetic-month-host'),token_hash('synthetic-month-invite'),
            physical_options={'scenario':'normal','npc_enabled':True},
            horizon_days=None,training_end_day=date(2026,10,31))
        room.room_id='fullmonth001';room.record_decisions=True
    assert len(room.roster)==1350 and room.npc_enabled is True
    assert room.start_day==date(2026,10,1) and room.training_end_day==date(2026,10,31)
    if not room.started:
        try:
            resource_guard('before-normal-start')
        except MemoryError:
            checkpoint(phase='resource_guard_stopped');record_error('before-start-resource-guard');raise SystemExit(75)
        write_phase('start_inflight')
        operation_inflight=True;room.start();operation_inflight=False
    checkpoint()
    while not room.finished:
        try:
            available=resource_guard('before-day-'+str(room.trading_day))
        except MemoryError:
            checkpoint(phase='resource_guard_stopped')
            record_error('resource_guard')
            raise SystemExit(75)
        day=str(room.trading_day)
        write_phase('advance_inflight',attempted_day=day,resource_free_before_day=available)
        operation_inflight=True;room.advance_day();operation_inflight=False
        checkpoint(completed_day=day)
        print(json.dumps({'sha':sha,'engine_fingerprint':fp,'day':day,'points':len(room.physical.rows),
            'checkpoint_saved':True,'trades':len(room.market.trades),'elapsed':round(time.monotonic()-start,1)}),flush=True)
    assert room.finished and len(room.physical.rows)==2976 and len(room.interval_ledger)==2976
    source_guard(REPO,args.expected_sha)
    checkpoint(phase='completed')
    before=digest(room)
    summary={'sha':sha,'engine_fingerprint':fp,'repo':str(REPO),'python_version':sys.version.split()[0],
        'utf8_mode':sys.flags.utf8_mode,'npc_enabled':room.npc_enabled,'start_day':str(room.start_day),
        'training_end_day':str(room.training_end_day),'roster':len(room.roster),'points':len(room.physical.rows),
        'intervals':len(room.interval_ledger),'trades':len(room.market.trades),'orders':len(room.market.orders),
        'adjustments':sum(map(len,room.settlement_adjustments.values())),
        'pending':sum(r['pending_reference_accounts'] for r in room.monthly_adjustment_ledger),
        'finished':room.finished,'financial_finalized':room.financial_finalized,'digest':before,
        'max_meter_residual':max(abs(r['sum_meter_mwh']) for r in room.interval_ledger),
        'max_contract_residual':max(abs(r['sum_contract_mwh']) for r in room.interval_ledger),
        'max_cash_residual':max(abs(r['cash_balance_yuan']) for r in room.interval_ledger),
        'decision_recording':True,'decision_index_pending_in_memory':len(room.pending_decisions),'decision_sqlite_present':(out/'decisions.sqlite3').is_file(),'resume_from':str(resume) if resume else None}
    with (out/'summary.json').open('x',encoding='utf-8') as stream:json.dump(summary,stream,indent=2)
    print(json.dumps(summary),flush=True)
except SystemExit as error:
    # Resource75 already saved/logged. Other guard exits preserve their first error.
    if error.code!=75:
        record_error('source-or-runtime-guard');write_phase('checkpoint_error')
    raise
except BaseException:
    record_error('unresolved-operation' if operation_inflight else 'checkpoint-or-initialization-error')
    # advance_day only appends its command after the whole day succeeds. Never save
    # a partially advanced in-memory prefix as if its command were durable.
    write_phase('unresolved_inflight' if operation_inflight else 'checkpoint_error')
    raise
