"""NOT_RUN preparation. Creates ONLY fresh initial state after explicit SHA/FP guards.

Arena constructors/account assignment serialize the fixture, not expected values.
No start, advancement, physical proposal, plan submission, or order submission.
No existing management/room/auth is read. All writes stay in this tools directory.
"""
from __future__ import annotations
import argparse
from datetime import date
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from uuid import uuid4

ROOT=Path(__file__).resolve().parent
SCENARIOS={'baseline':'normal','contract':'normal','hydro75':'normal',
           'avoid_peak':'normal','catch_up':'normal','cloudy':'cloudy','outage':'outage'}
SUBJECTS={'hydro':'gen_hydro_001','buyer':'retailer_001','load':'load_cement_002',
          'solar':'gen_solar_001','thermal':'gen_thermal_001'}

def projected_fixture(scope,prefix):
    labels=['baseline','contract'] if scope=='contract' else list(SCENARIOS)
    return {'status':'NOT_RUN','scope':scope,'seed':73,'roster_count':1350,
            'start_day':'2026-10-29','training_end_day':'2026-11-05',
            'clock':{'mode':'manual'},'npc_enabled':False,
            'teacher_username':prefix+'_teacher',
            'variants':[{'label':label,'scenario':SCENARIOS[label],
                'members':{role:{'username':prefix+'_'+label+'_'+role,'seat_id':seat} for role,seat in SUBJECTS.items()},
                'physical_plans_at_fixture':{},'new_trades_at_fixture':0,
                'later_UI_only_difference':{'baseline':'none','contract':'one matched small hydro/buyer trade',
                    'hydro75':'one future-day hydro available_fraction=.75',
                    'avoid_peak':'one future-day load production mode=avoid_peak',
                    'catch_up':'one future-day load production mode=catch_up',
                    'cloudy':'scenario only','outage':'scenario only'}[label]} for label in labels]}

def fingerprint(repo):
    digest=hashlib.sha256(); arena=repo/'arena'
    for path in sorted([*arena.glob('*.py'),repo/'worldpilot'/'world.py']):
        digest.update(path.name.encode());digest.update('\n'.join(path.read_text(encoding='utf-8').splitlines()).encode())
    return digest.hexdigest()

def guarded_paths(args):
    repo=Path(args.repo).resolve(strict=True);target=Path(args.data_dir).resolve();out=Path(args.business_out).resolve()
    if not target.is_relative_to(ROOT) or target==ROOT: raise ValueError('fresh data-dir must be a child of physical-final-tools')
    if not out.is_relative_to(ROOT) or out==ROOT or out.is_relative_to(target): raise ValueError('business metadata must be separate from data-dir and inside physical-final-tools')
    if target.exists(): raise ValueError('data-dir already exists; refuse even empty target')
    if out.exists(): raise ValueError('business metadata exists; refuse overwrite')
    if not re.fullmatch('[a-f0-9]{40}',args.expected_sha) or not re.fullmatch('[a-f0-9]{64}',args.expected_fingerprint): raise ValueError('explicit final full HEAD and FP required')
    actual=subprocess.check_output(['git','-C',str(repo),'rev-parse','HEAD'],text=True).strip()
    if actual!=args.expected_sha: raise ValueError('final HEAD guard failed')
    dirty=subprocess.check_output(['git','-C',str(repo),'status','--porcelain','--untracked-files=no'],text=True)
    if dirty.strip(): raise ValueError('tracked source dirty; final frozen code required')
    if fingerprint(repo)!=args.expected_fingerprint: raise ValueError('final engine fingerprint guard failed')
    if sys.version_info[:2] != (3,12) or not sys.flags.utf8_mode or not sys.dont_write_bytecode: raise ValueError('Python3.12 -B -X utf8 required')
    identity=subprocess.check_output(['whoami'],text=True,encoding='utf-8').strip()
    if identity.lower()!=args.expected_identity.lower() or not identity.lower().endswith('\\lenovo'): raise ValueError('exact normal full Windows identity required')
    password=os.environ.get(args.password_env)
    if not password or not 8<=len(password)<=128: raise ValueError('root must supply a new virtual password through the named environment variable')
    return repo,target,out,password

def create(args):
    repo,target,out,password=guarded_paths(args)
    plan=projected_fixture(args.scope,args.prefix)
    plan['variants']=[v for v in plan['variants'] if v['label']==args.variant]
    if len(plan['variants'])!=1: raise ValueError('exactly one frozen variant per fresh data directory required')
    sys.path.insert(0,str(repo))
    # Import after read-only source guards. Server import does not read its
    # default Management object; replace directories before any save is called.
    from arena import server
    from arena.management import Management
    from arena.room import TrainingRoom,token_hash
    from arena.config import load_rules_for_date
    from arena.roster import make_roster,roster_snapshot,roster_config
    from arena.state_lock import StateDirectoryLock
    if Path(server.__file__).resolve()!=repo/'arena'/'server.py': raise ValueError('wrong arena import path')
    if server.ENGINE_FINGERPRINT!=args.expected_fingerprint: raise ValueError('imported engine FP differs')
    roster=make_roster()
    if len(roster)!=1350: raise ValueError('public fixture requires exactly1350 roster')
    seat_map={p.id:p for p in roster}
    if any(seat not in seat_map or not seat_map[seat].claimable for seat in SUBJECTS.values()): raise ValueError('required claimable virtual subject is absent')
    target.mkdir(parents=True,exist_ok=False)
    result={k:v for k,v in plan.items() if k!='variants'}
    result.update(status='INITIAL_FIXTURE_CREATED_NOT_UI_ACCEPTANCE',frozen_commit_sha=args.expected_sha,
                  engine_fingerprint=args.expected_fingerprint,data_dir=str(target),repo=str(repo),rooms=[])
    with StateDirectoryLock(target):
        server.DATA=target/'matches';server.ROOM_DATA=target/'rooms'
        manager=Management(target/'management.json');server.MANAGEMENT=manager
        data=manager.read()  # Only this brand-new absent management path.
        teacher=manager.create_account(data,plan['teacher_username'],password,'虚拟对照教师','super_admin')
        for variant in plan['variants']:
            rid=uuid4().hex[:12]
            room=TrainingRoom(load_rules_for_date(date(2026,10,29)),date(2026,10,29),73,
                token_hash(Management.room_token(data,rid,teacher['username'])),
                token_hash(uuid4().hex),roster_saved=roster_snapshot(roster),roster_settings=dict(roster_config()),
                clock_options={'mode':'manual'},training_end_day=date(2026,11,5),
                physical_options={'scenario':variant['scenario'],'npc_enabled':False})
            room.managed=True;room.room_id=rid;room.record_decisions=True
            members={}
            for role,member in variant['members'].items():
                account=manager.create_account(data,member['username'],password,'虚拟对照'+role,'member','assigned')
                account['room_id']=rid;account['seat_id']=member['seat_id']
                room.assign_seat(member['seat_id'],account['name'],
                    token_hash(Management.room_token(data,rid,account['username'])),'delayed')
                members[role]={'username':account['username'],'seat_id':member['seat_id'],'role':'member','mode':'assigned'}
            if room.started or room.physical.rows or room.market.trades or room.generation_plans or any(m.plans for m in room.production.values()):
                raise ValueError('fixture must remain initial; no plans/trades/physical realization')
            server.save_room(rid,room,directory=target/'rooms')
            result['rooms'].append({'label':variant['label'],'room_id':rid,'scenario':variant['scenario'],
                'members':members,'initial_committed_physical_steps':0,'started':False,
                'planned_UI_only_difference':variant['later_UI_only_difference'],
                'organizer_URL':'/manage/world?room='+rid,'member_URL':'/enterprise?room='+rid})
        data['room_id']=result['rooms'][0]['room_id'];manager.save(data)
    # Re-check source freeze after fixture writes; no attempt to repair/retry.
    if subprocess.check_output(['git','-C',str(repo),'rev-parse','HEAD'],text=True).strip()!=args.expected_sha or fingerprint(repo)!=args.expected_fingerprint:
        raise ValueError('source changed during creation; retain new evidence for root review')
    out.parent.mkdir(parents=True,exist_ok=True)
    with out.open('x',encoding='utf-8') as f:json.dump(result,f,ensure_ascii=False,indent=2);f.write('\n')
    print(json.dumps({'status':result['status'],'business_metadata':str(out),'room_ids':{r['label']:r['room_id'] for r in result['rooms']},
                      'boundary':'initial state/account linkage only; no UI creation/start/plan/trade PASS; no token or digest output'},ensure_ascii=False))

def main():
    p=argparse.ArgumentParser();p.add_argument('--scope',choices=('contract','all'),default='contract');p.add_argument('--prefix',default='qcf73')
    p.add_argument('--variant',required=True,choices=tuple(SCENARIOS));p.add_argument('--expected-identity',required=True);p.add_argument('--describe',action='store_true');p.add_argument('--repo');p.add_argument('--data-dir');p.add_argument('--business-out')
    p.add_argument('--expected-sha');p.add_argument('--expected-fingerprint');p.add_argument('--password-env',default='PR8_SYNTHETIC_PASSWORD')
    a=p.parse_args()
    if not re.fullmatch('[a-z][a-z0-9_]{2,7}',a.prefix):p.error('prefix must be 3-8 lowercase ASCII characters')
    if a.describe:print(json.dumps(projected_fixture(a.scope,a.prefix),ensure_ascii=False,indent=2));return
    if any(getattr(a,k) is None for k in ('repo','data_dir','business_out','expected_sha','expected_fingerprint')):p.error('creation requires explicit repo/data-dir/business-out/final SHA/final FP')
    create(a)

if __name__=='__main__':main()
