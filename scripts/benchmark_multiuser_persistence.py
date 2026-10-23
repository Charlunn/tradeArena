"""Isolated full-roster HTTP measurements; simulated clients, never site acceptance."""
import argparse
import hashlib
import gc
import importlib.util
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from datetime import date
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import platform
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Barrier, Lock, Thread, Timer
from time import perf_counter, thread_time, process_time, sleep
from unittest.mock import patch
from urllib.request import Request, urlopen
from urllib.error import HTTPError


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--source-root',type=Path,default=Path(__file__).resolve().parents[1])
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--clients',type=int,default=6)
    p.add_argument('--rounds',type=int,default=3)
    p.add_argument('--lock-seconds',type=float,default=4.)
    p.add_argument('--cold-http',action='store_true')
    a=p.parse_args();source=a.source_root.resolve()
    if a.output.exists():raise ValueError('refuse to overwrite existing evidence')
    sys.path.insert(0,str(source))
    from arena import server as api
    assert Path(api.__file__).resolve().is_relative_to(source), "wrong production checkout"
    from arena.engine_version import ENGINE_FINGERPRINT
    from arena.management import Management
    from arena.room import TrainingRoom, token_hash
    from arena.config import load_rules_for_date
    from arena.decision_data import DecisionStore
    from scripts.benchmark_room_restore import record_digest
    # Helper code comes from this measuring script's checkout; economic imports
    # above still come exclusively from the explicitly selected source root.
    spec=importlib.util.spec_from_file_location('cold_metrics',Path(__file__).with_name('diagnose_cold_restore.py'))
    metrics=importlib.util.module_from_spec(spec);spec.loader.exec_module(metrics)
    restore_profiles=[]
    stages=[];stage_lock=Lock();phase='setup';restore_leases=[]
    def measured(name,fn):
        def call(*args,**kwargs):
            wall=perf_counter();cpu=thread_time()
            try:return fn(*args,**kwargs)
            finally:
                with stage_lock:stages.append(dict(phase=phase,stage=name,seconds=perf_counter()-wall,cpu_seconds=thread_time()-cpu))
        return call
    class ObservedLock:
        def __init__(self,lock,name):self.lock,self.name=lock,name
        def acquire(self,*args,**kwargs):return measured(self.name,self.lock.acquire)(*args,**kwargs)
        def release(self):return self.lock.release()
        def __enter__(self):self.acquire();return self
        def __exit__(self,*args):self.release()
    with TemporaryDirectory(prefix='multiuser-perf-') as td,ExitStack() as stack:
        root=Path(td);rid='perfroom0001';api.ROOM_DATA=root/'rooms';api.ROOMS={};api.RESTORATIONS={}
        api.MANAGEMENT=Management(root/'management.json');data=api.MANAGEMENT.read()
        api.MANAGEMENT.create_account(data,'host','virtual-password-123','host','super_admin','assigned')
        start=perf_counter();day=date(2026,10,28)
        room=TrainingRoom(load_rules_for_date(day),day,73,
            token_hash(api.MANAGEMENT.room_token(data,rid,'host')),token_hash('synthetic-invite'),
            training_end_day=date(2026,10,31),clock_options={'mode':'manual'},
            roster_settings={'physical_quantity_multiplier':30},
            physical_options={'npc_enabled':True,'npc_policy':'enterprise-reconstruction-v1',
                              'npc_arrivals':True,'synthetic_mixed_generation':True})
        room.managed=True;room.room_id=rid;room.record_decisions=True
        actors=[r.id for r in room.roster if r.kind=='industrial' and r.claimable][:a.clients]
        assert len(actors)==a.clients
        data['room_id']=rid
        for i,actor in enumerate(actors):
            name='member'+str(i)
            api.MANAGEMENT.create_account(data,name,'virtual-password-123',name,'member','assigned')
            data['accounts'][name].update(room_id=rid,seat_id=actor)
            room.assign_seat(actor,name,token_hash(api.MANAGEMENT.room_token(data,rid,name)))
        api.MANAGEMENT.save(data);api.ROOMS[rid]=room
        room.start();room.advance_day();api.save_room(rid,room)
        build_seconds=perf_counter()-start
        stack.enter_context(patch.object(api,'ROOM_LOCK',ObservedLock(api.ROOM_LOCK,'room_lock_wait')))
        stack.enter_context(patch.object(api,'MANAGEMENT_LOCK',ObservedLock(api.MANAGEMENT_LOCK,'management_lock_wait')))
        stack.enter_context(patch.object(api,'deepcopy',measured('candidate_copy',api.deepcopy)))
        stack.enter_context(patch.object(api,'save_room',measured('save_room',api.save_room)))
        stack.enter_context(patch.object(api.json,'dump',measured('json_dump',api.json.dump)))
        for owner,attribute,name in ((api,'_room_from_archive','restore_construct'),
            (api,'_prepare_export_records','prepare_export_records'),
            (TrainingRoom,'start','room_start'),(TrainingRoom,'advance_day','advance_day')):
            stack.enter_context(patch.object(owner,attribute,measured(name,getattr(owner,attribute))))
        original_load=api.load_room
        def profiled_load(*args,**kwargs):
            collections=[];active={}
            def observe(event,info):
                generation=info['generation']
                if event=='start':active[generation]=perf_counter()
                else:collections.append({'generation':generation,'seconds':perf_counter()-active.pop(generation),'collected':info['collected']})
            before_peak=metrics.peak_memory_bytes()
            wall,cpu=perf_counter(),process_time();gc.callbacks.append(observe)
            try:return original_load(*args,**kwargs)
            finally:
                elapsed=perf_counter()-wall;cpu_elapsed=process_time()-cpu
                gc.callbacks.remove(observe)
                restore_profiles.append({'phase':phase,'seconds':elapsed,'process_cpu_seconds':cpu_elapsed,
                    'peak_before_bytes':before_peak,'peak_after_bytes':metrics.peak_memory_bytes(),'gc':collections})
        stack.enter_context(patch.object(api,'load_room',profiled_load))
        original_append=DecisionStore.append
        def append(store,records):
            if phase=='cold_restore_contended' and records:
                blocker=sqlite3.connect(store.path,check_same_thread=False);blocker.execute('BEGIN IMMEDIATE')
                timer=Timer(a.lock_seconds,blocker.rollback);timer.start();restore_leases.append((timer,blocker))
            return measured('sqlite_append',original_append)(store,records)
        stack.enter_context(patch.object(DecisionStore,'append',append))
        http=getattr(api,'ArenaHTTPServer',ThreadingHTTPServer)(('127.0.0.1',0),api.ArenaHandler)
        thread=Thread(target=http.serve_forever,daemon=True);thread.start()
        origin=f'http://127.0.0.1:{http.server_port}'
        def call(path,body=None,token=None):
            started=perf_counter()
            req=Request(origin+path,data=None if body is None else json.dumps(body).encode(),
                headers={'Content-Type':'application/json',**({'Authorization':'Bearer '+token} if token else {})})
            try:
                with urlopen(req,timeout=45) as r:status,payload=r.status,json.load(r)
            except HTTPError as r:status,payload=r.code,json.load(r)
            return {'path':path,'status':status,'seconds':perf_counter()-started},payload
        try:
            logins=[];tokens=[]
            phase='login'
            for i in range(a.clients):
                row,payload=call('/api/manage/login',{'username':'member'+str(i),'password':'virtual-password-123'})
                assert row['status']==200;logins.append(row);tokens.append(payload['token'])
            def order(i,j):
                return call(f'/api/world/rooms/{rid}/orders?view=trade',dict(side='buy',hour=j,
                    delivery_day='2026-10-31',quantity_mwh=.001,price_yuan_per_mwh=80,
                    request_id=f'perf-{phase}-{i}-{j}-request'),tokens[i])
            waves=[];receipts=[]
            def wave(j):
                gate=Barrier(a.clients+2)
                def run(i):
                    gate.wait(timeout=10)
                    if i<a.clients:return order(i,j)
                    if i==a.clients:return call('/api/manage/overview',token=tokens[0])
                    return call('/api/manage/login',{'username':'member0','password':'virtual-password-123'})
                with ThreadPoolExecutor(a.clients+2) as pool:values=list(pool.map(run,range(a.clients+2)))
                for row,value in values:
                    assert row['status']==200,(row,value)
                    if 'request_receipt' in value:receipts.append(value['request_receipt'])
                return [row for row,_ in values]
            phase='normal'
            for j in range(a.rounds):waves.extend(wave(j))
            # Hold a real SQLite write transaction, not a mocked sleep in save.
            database=api.ROOM_DATA/'decisions.sqlite3'
            blocker=sqlite3.connect(database,check_same_thread=False);blocker.execute('BEGIN IMMEDIATE')
            release=Timer(a.lock_seconds,blocker.rollback);release.start()
            phase='sqlite_contended'
            try:contended=wave(a.rounds)
            finally:release.join();blocker.close()
            pending_after_contention=len(room.pending_decisions)
            # Repeated ID must still resolve its durable receipt without charge.
            phase='duplicate'
            before_actions=[room.market.actions_used(actor) for actor in actors]
            duplicate=[]
            for i in range(a.clients):
                body=dict(side='buy',hour=a.rounds,delivery_day='2026-10-31',quantity_mwh=.001,
                          price_yuan_per_mwh=80,request_id=f'perf-sqlite_contended-{i}-{a.rounds}-request')
                row,value=call(f'/api/world/rooms/{rid}/orders?view=trade',body,tokens[i])
                assert row['status']==200 and value['request_replayed'];duplicate.append(row)
            assert [room.market.actions_used(actor) for actor in actors]==before_actions
            phase='reconcile';api.save_room(rid,room)
            # A real committed, unindexed own observation must survive restart.
            room.trace(actors[0],'human','performance_probe',{}, {}, {'accepted':True})
            api.save_room(rid,room,index_decisions=False)
            indexed=DecisionStore(database).member_decisions(rid,actors[0],room.pending_decisions)
            all_ids={r['id'] for r in DecisionStore(database).decisions(rid)}|{r['id'] for r in room.pending_decisions}
            assert len({x['id'] for x in indexed})==len(indexed)
            expected=record_digest(room)
            financial=hashlib.sha256()
            for rows in (room.physical.rows,room.interval_ledger,room.monthly_adjustment_ledger):
                for row in rows:financial.update(json.dumps(row,sort_keys=True,default=str).encode())
            for actor in sorted(room.settlements):
                from dataclasses import asdict
                for bill in room.settlements[actor]:financial.update(json.dumps([actor,asdict(bill)],sort_keys=True,default=str).encode())
            phase='cold_restore';started=perf_counter()
            restored=api.load_room(rid)
            cold_seconds=perf_counter()-started
            assert record_digest(restored)==expected
            # Restore must remain available with a locked derived index too.
            phase='cold_restore_contended';started=perf_counter()
            try:
                recovered=api.load_room(rid);cold_contended_seconds=perf_counter()-started
                assert record_digest(recovered)==expected
            finally:
                for timer,blocker in restore_leases:timer.join();blocker.close()
            recovery_pending=len(recovered.pending_decisions)
            phase='recovery_reconcile';api.save_room(rid,recovered)
            assert not recovered.pending_decisions
            assert {x['id'] for x in DecisionStore(database).decisions(rid)}==all_ids
            cold_http = None
            if a.cold_http:
                phase='cold_http'
                del api.ROOMS[rid]
                login_row,_=call('/api/manage/login',{'username':'member0','password':'virtual-password-123'})
                began=perf_counter()
                first,_=call('/api/manage/overview',token=tokens[0])
                assert first['status']==202, first
                during,_=call('/api/manage/login',{'username':'member1','password':'virtual-password-123'})
                assert during['status']==200
                polls=0
                while perf_counter()-began < 90:
                    row,value=call('/api/manage/overview',token=tokens[0]);polls+=1
                    if row['status']==200:break
                    assert row['status']==202,(row,value)
                    sleep(.2)
                else:raise AssertionError('cold HTTP restore exceeded bounded probe deadline')
                cold_http={'initial_status':first['status'],'initial_seconds':first['seconds'],
                    'login_seconds':login_row['seconds'],'login_during_restore_seconds':during['seconds'],
                    'ready_seconds':perf_counter()-began,'polls':polls}
                assert record_digest(api.ROOMS[rid])==expected
            def stats(rows):
                vals=sorted(r['seconds'] for r in rows)
                return {'n':len(vals),'p50_seconds':vals[(len(vals)-1)//2],
                        'p95_seconds':vals[min(len(vals)-1,int(.95*len(vals)))],'max_seconds':max(vals)}
            report={'source_commit':subprocess.check_output(['git','rev-parse','HEAD'],cwd=source,text=True).strip(),
                'engine_fingerprint':ENGINE_FINGERPRINT,'financial_digest':financial.hexdigest(),
                'platform':platform.platform(),'python':platform.python_version(),'subjects':len(room.roster),
                'physical_steps':room.physical.step,'clients':a.clients,'rounds':a.rounds,'sqlite_lease_seconds':a.lock_seconds,'build_seconds':build_seconds,
                'normal':stats(waves),'contended':stats(contended),'login':stats(logins),'duplicates':stats(duplicate),
                'cold_http':cold_http,'cold_restore_seconds':cold_seconds,'cold_restore_contended_seconds':cold_contended_seconds,
                'pending_after_contention':pending_after_contention,'pending_after_restore':recovery_pending,
                'archive_bytes':(api.ROOM_DATA/(rid+'.json')).stat().st_size,
                'economic_digest':expected,'exact_replay':True,'idempotent':True,'evidence_ids_preserved':True,
                'stages':stages,'restore_profiles':restore_profiles,'requests':{'normal':waves,'contended':contended},
                'scope':'isolated synthetic HTTP clients; controlled SQLite write lease; not office LAN acceptance'}
            a.output.parent.mkdir(parents=True,exist_ok=True);a.output.write_text(json.dumps(report,indent=2),encoding='utf-8')
            print(json.dumps({k:v for k,v in report.items() if k not in ('stages','requests','restore_profiles')},indent=2))
        finally:http.shutdown();http.server_close();thread.join(timeout=2)

if __name__=='__main__':main()
