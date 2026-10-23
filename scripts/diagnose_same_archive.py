"""Frozen per-source archive, fresh HTTP processes, balanced ABBA/mode controls.

Isolated virtual fixtures only. No cache purge, CPU/security setting, solver
option or persistence setting is changed. All samples and artifacts retained.
"""
import argparse
from pathlib import Path
import hashlib,json,os,platform,shutil,socket,subprocess,sys,time
from urllib.request import Request,urlopen
from urllib.error import HTTPError,URLError
ROOT=Path(__file__).resolve().parents[1]
RID='samearchive1'


def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()


def relative_key(path,root):return path.relative_to(root).as_posix()


def file_manifest(root):return {relative_key(p,root):sha(p) for p in root.rglob('*') if p.is_file()}


def imports(source):
    sys.path.insert(0,str(source))
    from arena import server
    from arena.room import TrainingRoom,token_hash
    from arena.management import Management
    from arena.config import load_rules_for_date
    from arena.engine_version import ENGINE_FINGERPRINT
    from scripts.benchmark_room_restore import record_digest
    assert Path(server.__file__).resolve()==source/'arena/server.py'
    return server,TrainingRoom,token_hash,Management,load_rules_for_date,ENGINE_FINGERPRINT,record_digest


def build(source,out):
    from datetime import date
    from itertools import count
    from uuid import UUID
    from unittest.mock import patch
    api,Room,token_hash,Management,rules,fp,digest=imports(source)
    out.mkdir(parents=True,exist_ok=False);data=out/'template';data.mkdir()
    manager=Management(data/'management.json');seq=count(73250000)
    with patch('arena.management.token_bytes',side_effect=lambda n:b'\x73'*n):
        accounts=manager.read()
        for user,role in (('teacher','super_admin'),('member','member')):manager.create_account(accounts,user,'virtual-restart-password',user,role,'assigned')
    accounts['room_id']=RID;accounts['accounts']['member'].update(room_id=RID,seat_id='load_cement_002');manager.save(accounts)
    day=date(2026,10,28)
    room=Room(rules(day),day,73,token_hash(manager.room_token(accounts,RID,'teacher')),token_hash('virtual-invite'),training_end_day=date(2026,10,31),clock_options={'mode':'manual'},roster_settings={'physical_quantity_multiplier':30},physical_options={'npc_enabled':True,'npc_policy':'enterprise-reconstruction-v1','npc_arrivals':True,'synthetic_mixed_generation':True})
    room.managed=True;room.room_id=RID;room.record_decisions=True
    with patch('arena.decision_data.uuid4',side_effect=lambda:UUID(int=next(seq))),patch('arena.decision_data.utc_now',return_value='2026-10-28T00:00:00.000+00:00'),patch.object(api,'utc_now',return_value='2026-10-28T00:00:00.000+00:00'):
        room.assign_seat('load_cement_002','member',token_hash(manager.room_token(accounts,RID,'member')))
        room.start();room.advance_day();api.save_room(RID,room,directory=data/'rooms')
    manifest={'source':str(source),'commit':subprocess.check_output(['git','rev-parse','HEAD'],cwd=source,text=True).strip(),'engine_fingerprint':fp,'seed':73,'subjects':len(room.roster),'points':room.physical.step,'business_digest':digest(room),'commands_sha256':hashlib.sha256(json.dumps(room.commands,sort_keys=True).encode()).hexdigest(),'cursor':room.clock_cursor(),'positions':room.snapshot(manager.room_token(accounts,RID,'member'))['own']['positions_mwh'],'files':file_manifest(data),'scope':__doc__}
    (out/'manifest.json').write_text(json.dumps(manifest,indent=2));print(json.dumps({k:manifest[k] for k in ('commit','business_digest','subjects','points')}))


def probe(source,snapshot,out,mode):
    api,Room,token_hash,Management,rules,fp,digest=imports(source)
    manifest=json.loads((snapshot/'manifest.json').read_text());assert fp==manifest['engine_fingerprint']
    out.mkdir(parents=True,exist_ok=False);data=out/'data';held=out/'held-parent-data'
    shutil.copytree(snapshot/'template',data);shutil.copytree(snapshot/'template',held)
    before=file_manifest(data);assert before==manifest['files']
    # Replicate the previous probe's live parent-room footprint, in a separate
    # copy so parent validation never modifies child input bytes.
    parent=api.load_room(RID,directory=held/'rooms',management=Management(held/'management.json'));assert digest(parent)==manifest['business_digest']
    archive=data/'rooms'/(RID+'.json');archive_before=sha(archive)
    wrapper=out/'server_wrapper.py';profile=out/'profile.json'
    wrapper.write_text("import sys,importlib.util\nsys.path.insert(0,"+repr(str(source))+")\nfrom arena import server\nfrom arena.room import TrainingRoom\nfrom scripts.benchmark_room_restore import record_digest\nspec=importlib.util.spec_from_file_location('recovery_observer',"+repr(str(ROOT/'scripts/recovery_observer.py'))+")\nmodule=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)\nmodule.install(server,TrainingRoom,"+repr(str(profile))+","+repr(mode)+",lambda room:{'business_digest':record_digest(room),'cursor':room.clock_cursor()})\nserver.main()\n",encoding='utf-8')
    with socket.socket() as reserve:reserve.bind(('127.0.0.1',0));port=reserve.getsockname()[1]
    origin=f'http://127.0.0.1:{port}'
    requests=[]
    def call(path,body=None,token=None):
        start=time.perf_counter();request=Request(origin+path,data=None if body is None else json.dumps(body).encode(),headers={'Content-Type':'application/json',**({'Authorization':'Bearer '+token} if token else {})})
        try:
            with urlopen(request,timeout=20) as r:status,value=r.status,json.load(r)
        except HTTPError as r:status,value=r.code,json.load(r)
        requests.append({'path':path,'status':status,'seconds':time.perf_counter()-start});return status,value
    with (out/'service.log').open('w') as log:
        launch_began=time.perf_counter()
        process=subprocess.Popen([sys.executable,str(wrapper),'--host','127.0.0.1','--port',str(port),'--data-dir',str(data)],cwd=source,stdout=log,stderr=log)
        spawn_seconds=time.perf_counter()-launch_began
        try:
            began=time.perf_counter();deadline=began+30
            while time.perf_counter()<deadline:
                try:
                    if call('/api/manage/bootstrap')[0]==200:break
                except URLError:pass
                assert process.poll() is None,'service exited';time.sleep(.1)
            else:raise AssertionError('startup exceeded original30s deadline')
            startup=time.perf_counter()-began
            status,login=call('/api/manage/login',{'username':'member','password':'virtual-restart-password'});assert status==200;token=login['token']
            began=time.perf_counter();status,_=call('/api/manage/overview',token=token);assert status==202
            status,_=call('/api/manage/login',{'username':'teacher','password':'virtual-restart-password'});assert status==200
            deadline=time.perf_counter()+90
            while time.perf_counter()<deadline:
                status,payload=call('/api/manage/overview',token=token)
                if status==200:break
                assert status==202;time.sleep(.2)
            else:raise AssertionError('restore exceeded original90s deadline')
            ready=time.perf_counter()-began
            assert payload['room']['clock_cursor']==manifest['cursor'];status,s=call('/api/rooms/'+RID,token=payload['room_session']['token']);assert status==200 and s['own']['positions_mwh']==manifest['positions']
        finally:
            process.terminate()
            try:process.wait(timeout=15)
            except subprocess.TimeoutExpired:process.kill();process.wait()
    report=json.loads(profile.read_text());assert report['validated']['business_digest']==manifest['business_digest'] and report['validated']['cursor']==manifest['cursor'];assert sha(archive)==archive_before==manifest['files']['rooms/'+RID+'.json']
    report.update(runtime_commit=subprocess.check_output(['git','rev-parse','HEAD'],cwd=source,text=True).strip(),commit=manifest['commit'],fingerprint=fp,archive_sha256=archive_before,input_files_equal=True,archive_unchanged=True,positions_equal=True,cursor_equal=True,ready_seconds=ready,startup_seconds=startup,spawn_seconds=spawn_seconds,process_to_health_seconds=startup+spawn_seconds,timing_scope='Parent spawn-to-health includes Popen and child scheduling/import/startup/polling; ready starts at first overview and includes restore queue scheduling and validation; child load excludes pre-call queue scheduling but includes descheduling during call. Not OS disk-cold.',requests=requests,parent_holds_live_room=True,platform=platform.platform(),python=sys.version)
    (out/'result.json').write_text(json.dumps(report,indent=2));print(json.dumps({'commit':report['commit'],'mode':mode,'load':report['load'],'ready':ready}))


def run(a):
    out=a.output.resolve();out.mkdir(parents=True,exist_ok=False)
    tools={str(p):sha(p) for p in (Path(__file__).resolve(),ROOT/'scripts/recovery_observer.py')}
    (out/'instrumentation.json').write_text(json.dumps(tools,indent=2))
    sources={'baseline':a.baseline.resolve(),'candidate':a.candidate.resolve()}
    for name,source in sources.items():subprocess.run([sys.executable,__file__,'build','--source',str(source),'--output',str(out/name)],check=True)
    manifests={k:json.loads((out/k/'manifest.json').read_text()) for k in sources}
    assert manifests['baseline']['business_digest']==manifests['candidate']['business_digest']
    assert manifests['baseline']['commands_sha256']==manifests['candidate']['commands_sha256']
    schedule=[]
    for cycle in range(a.cycles):
        for mode in (('minimal','full') if cycle%2==0 else ('full','minimal')):
            for source in (('baseline','candidate','candidate','baseline') if cycle%2==0 else ('candidate','baseline','baseline','candidate')):schedule.append((source,mode))
    results=[]
    for ordinal,(name,mode) in enumerate(schedule):
        assert all(sha(Path(p))==fingerprint for p,fingerprint in tools.items()),'instrumentation changed during batch'
        case=out/f'{ordinal:02d}-{name}-{mode}'
        subprocess.run([sys.executable,__file__,'probe','--source',str(sources[name]),'--snapshot',str(out/name),'--output',str(case),'--mode',mode],check=True)
        results.append({'ordinal':ordinal,'source':name,'mode':mode,'path':str(case),'result':json.loads((case/'result.json').read_text())})
        (out/'progress.json').write_text(json.dumps({'results':results},indent=2))
    (out/'results.json').write_text(json.dumps({'schedule':schedule,'results':results,'manifests':manifests,'scope':__doc__},indent=2))


def main():
    p=argparse.ArgumentParser(description=__doc__);sub=p.add_subparsers(dest='command',required=True)
    for name in ('build','probe'):
        q=sub.add_parser(name);q.add_argument('--source',type=Path,required=True);q.add_argument('--output',type=Path,required=True)
        if name=='probe':q.add_argument('--snapshot',type=Path,required=True);q.add_argument('--mode',choices=('minimal','full','startup'),required=True)
    q=sub.add_parser('run');q.add_argument('--baseline',type=Path,required=True);q.add_argument('--candidate',type=Path,default=ROOT);q.add_argument('--output',type=Path,required=True);q.add_argument('--cycles',type=int,default=2)
    a=p.parse_args()
    if a.command=='build':build(a.source.resolve(),a.output.resolve())
    elif a.command=='probe':probe(a.source.resolve(),a.snapshot.resolve(),a.output.resolve(),a.mode)
    else:run(a)


if __name__=='__main__':main()
