"""Offline experiment only: unchanged loaders, retained synthetic fixtures."""
import sys,time,resource
PROCESS_ENTRY=time.perf_counter()
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3];sys.path.insert(0,str(ROOT))
import argparse,json,hashlib,shutil,subprocess,os
from contextlib import ExitStack
from collections import Counter

SUPPORTED=frozenset(('tick','advance','battery_plan','generation_plan','production_plan','submit','request_receipt','arrivals'))
def validate_tail(commands,k):
    unknown=sorted({c.get('type','<missing>') for c in commands[k:] if c.get('type') not in SUPPORTED})
    if unknown:raise ValueError('unsupported experimental tail: '+','.join(unknown))

def worker(a):
    from arena import server,request_receipts,npc_controller
    from arena.physical_world import PhysicalWorld
    from arena.room import TrainingRoom
    from arena.management import Management
    from arena.decision_data import DecisionStore
    from scripts.shadow_experiment import checkpoint as cp
    if getattr(a, 'reader_file', None):
        import importlib.util
        spec=importlib.util.spec_from_file_location('retained_shadow_reader',a.reader_file)
        cp=importlib.util.module_from_spec(spec);spec.loader.exec_module(cp)
    from scripts.shadow_experiment.run import fingerprint,RID,fullstate
    from scripts.check_long_enterprise import digest
    counts=Counter();stages={};patches=ExitStack()
    if a.count:
        from unittest.mock import patch
        for owner,name,label in [(PhysicalWorld,'propose','physical_propose'),(PhysicalWorld,'commit','physical_commit'),(TrainingRoom,'_settle','daily_settle'),(TrainingRoom,'_tick','economic_tick'),(npc_controller,'run_enterprise_actor','npc_actor'),(npc_controller,'assess_delivery_plan','npc_assess')]:
            original=getattr(owner,name)
            def wrapped(*args,_fn=original,_label=label,**kw):
                counts[_label]+=1;return _fn(*args,**kw)
            patches.enter_context(patch.object(owner,name,wrapped))
    history=None
    if getattr(a, 'profile', False):
        from scripts.shadow_experiment.prefix_cost.history_profile import HistoryProfile
        history=patches.enter_context(HistoryProfile(cp))
    archive=a.output/(RID+'.json');start=time.perf_counter();cpu=time.process_time()
    with patches:
        if a.arm=='full':r=server.load_room(RID,directory=a.output,management=Management(a.output/'management.json'))
        else:r=cp.read(archive,a.fixture/'shadow.json',a.output)
    end=time.perf_counter();usage=resource.getrusage(resource.RUSAGE_SELF)
    memory={line.split(':')[0]:int(line.split()[1]) for line in Path('/proc/self/status').read_text().splitlines() if line.startswith(('VmHWM:','VmRSS:','Threads:'))}
    metrics={'arm':a.arm,'counted':a.count,'load_wall_seconds':end-start,'load_cpu_seconds':time.process_time()-cpu,'child_entry_to_ready_seconds':end-PROCESS_ENTRY,'process_cpu_to_ready_seconds':usage.ru_utime+usage.ru_stime,'process_peak_rss_kib_to_ready':usage.ru_maxrss,'post_exec_peak_rss_kib':memory['VmHWM'],'rss_kib_at_ready':memory['VmRSS'],'economic_calls':dict(counts),'scope':'load includes reads, validation, construction, all replay/tail and index; post-exec VmHWM includes imports; legacy ru_maxrss may retain fork-parent floor; oracle and post-operations occur after READY'}
    if history is not None:metrics['history_profile']=history.result()
    if getattr(a, 'reader_file', None):metrics['reader_sha256']=hashlib.sha256(a.reader_file.read_bytes()).hexdigest()
    (a.output/'metrics.json').write_text(json.dumps(metrics,indent=2));print('READY',flush=True)
    # Diagnostic inspection is after READY, outside the timed recovery. It does
    # not limit any library or change the process environment in this worker.
    metrics['process_threads_at_ready']=memory.get('Threads')
    metrics['thread_environment']={key:os.environ.get(key) for key in
        ('OPENBLAS_NUM_THREADS','OMP_NUM_THREADS','MKL_NUM_THREADS','VECLIB_MAXIMUM_THREADS','NUMEXPR_NUM_THREADS')}
    metrics['resource_usage_to_ready']={key:getattr(usage,key) for key in
        ('ru_minflt','ru_majflt','ru_nvcsw','ru_nivcsw')}
    try:
        from threadpoolctl import threadpool_info
        metrics['thread_pools_after_ready']=[{key:pool.get(key) for key in
            ('user_api','internal_api','num_threads','prefix','version','threading_layer','architecture')}
            for pool in threadpool_info()]
    except ImportError:
        metrics['thread_pools_after_ready']={'unavailable':'threadpoolctl not installed'}
    (a.output/'metrics.json').write_text(json.dumps(metrics,indent=2))
    # Exact original record comparison and full-state hash, outside timed region.
    expected=json.loads((a.fixture/'expected.json').read_text());payload=json.loads(archive.read_text());original_audit=payload['pending_decisions']
    audits=list(DecisionStore(a.output/'decisions.sqlite3').iter_decisions(RID));assert audits==original_audit
    assert fingerprint(r)==expected['final_hash'];before=fingerprint(r)
    receipt_command=next(c for c in payload['commands'] if c['type']=='request_receipt');actor=receipt_command['actor'];identity=(receipt_command['request_id'],receipt_command['digest'])
    assert request_receipts.lookup(r,actor,identity)==expected['receipt']
    assert request_receipts.status(r,'vpp_001',identity[0]) is None
    try:request_receipts.lookup(r,actor,(identity[0],'0'*64));raise AssertionError('conflicting intent accepted')
    except ValueError:pass
    errors={}
    for name,fn in [('tick',r.advance_tick),('battery_plan',lambda:r.set_battery_plan('vpp_001',-.02))]:
        try:fn();raise AssertionError('finished room accepted '+name)
        except ValueError as e:errors[name]=str(e)
    assert fingerprint(r)==before
    manager=Management(a.output/'management.json');data=manager.read()
    for user in ('teacher','trader','storage'):assert r.authenticate(manager.room_token(data,RID,user)) is not None
    assert server._index_room_decisions(RID,r,a.output)
    assert list(DecisionStore(a.output/'decisions.sqlite3').iter_decisions(RID))==original_audit
    result={'status':'passed','state_hash':before,'audits_equal_full_originals':len(audits),'audit_hash':digest(audits),'receipts_and_actor_isolation':True,'post_restore_terminal_rejections_unchanged':errors,'reindex_exactly_once':True,'accounts_authenticated':True,'metadata':{k:getattr(r,k,'<absent>') for k in ('practice','parent_room_id','practice_room_id','record_decisions')},'limitations':'fixture ends finished; no active continuation or new audit capture claimed'}
    (a.output/'verification.json').write_text(json.dumps(result,indent=2));print('VERIFIED',flush=True)

def run(a):
    a.output.mkdir(parents=True,exist_ok=False)
    fixtures=Path('/workspace/tradeArena/tmp/shadow-day-start-20261025/active-monday')
    from scripts.shadow_experiment import checkpoint as cp
    from scripts.shadow_experiment.run import RID
    originals={};checks={}
    for contract in ('cost_plus','fixed_price'):
        f=fixtures/contract;raw=json.loads((f/(RID+'.json')).read_text());wrapper=cp.read_document(f/'shadow.json',cp.WRAPPER_BUDGET);body=cp.decode(cp.loads_document(wrapper['body'].encode(),cp.BODY_BUDGET));validate_tail(raw['commands'],body['prefix_count'])
        checks[contract]={'prefix_commands':body['prefix_count'],'total_commands':len(raw['commands']),'prefix_physical_step':body['data']['physical']['step'],'tail_types':sorted({c['type'] for c in raw['commands'][body['prefix_count']:]})}
        for name in (RID+'.json','shadow.json','management.json','expected.json'):originals[str(f/name)]=hashlib.sha256((f/name).read_bytes()).hexdigest()
    conditions={'source_head':subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip(),'hashseed':'0','fixtures':checks,'originals':originals,'cpu_quota':Path('/sys/fs/cgroup/cpu.max').read_text().strip(),'memory_max':Path('/sys/fs/cgroup/memory.max').read_text().strip(),'order':'per contract counted ABBA plus uncounted AB; serial fresh processes, no cache flush; copies prepared before timer','trust':'self-created retained fixture with independent prior oracle; hashes are consistency checks only'}
    (a.output/'conditions.json').write_text(json.dumps(conditions,indent=2));results=[]
    for contract in ('cost_plus','fixed_price'):
        for name,arm,count in [('A1','full',True),('B1','shadow',True),('B2','shadow',True),('A2','full',True),('U-A','full',False),('U-B','shadow',False)]:
            out=a.output/(contract+'-'+name);out.mkdir();f=fixtures/contract
            for filename in (RID+'.json','management.json'):shutil.copy2(f/filename,out/filename)
            cmd=[sys.executable,str(Path(__file__).resolve()),'--worker','--arm',arm,'--fixture',str(f),'--output',str(out)]
            if count:cmd.append('--count')
            t=time.perf_counter()
            with (out/'stderr.log').open('w') as log:
                p=subprocess.Popen(cmd,cwd=ROOT,env={**os.environ,'PYTHONHASHSEED':'0'},stdout=subprocess.PIPE,stderr=log,text=True)
                ready=p.stdout.readline().strip();ready_wall=time.perf_counter()-t
                rest=p.stdout.read();code=p.wait()
            (out/'stdout.log').write_text(ready+'\n'+rest)
            if ready!='READY' or code or 'VERIFIED' not in rest:raise RuntimeError(f'child failed {contract}-{name}: {code}, {ready}')
            metric=json.loads((out/'metrics.json').read_text());metric.update(contract=contract,sample=name,parent_spawn_to_ready_seconds=ready_wall);results.append(metric)
            (a.output/'progress.json').write_text(json.dumps({'completed':len(results),'total':12,'last':metric},indent=2));print(contract,name,'ready',round(ready_wall,3),'verified',flush=True)
    for path,sha in originals.items():assert hashlib.sha256(Path(path).read_bytes()).hexdigest()==sha
    (a.output/'results.json').write_text(json.dumps({'status':'passed','samples':results,'all_original_files_unchanged':True},indent=2))
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--worker',action='store_true');p.add_argument('--arm',choices=['full','shadow']);p.add_argument('--fixture',type=Path);p.add_argument('--output',type=Path,required=True);p.add_argument('--count',action='store_true');p.add_argument('--profile',action='store_true');p.add_argument('--reader-file',type=Path);a=p.parse_args();worker(a) if a.worker else run(a)
