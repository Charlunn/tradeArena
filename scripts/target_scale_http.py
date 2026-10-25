"""Local bounded fresh-process HTTP restore probe; synthetic archives only.
No OS-cache flushing. Validation runs after the first useful HTTP response.
"""
import argparse,dataclasses,datetime,hashlib,json,os,resource,shutil,socket,sqlite3,subprocess,sys,threading,time
from pathlib import Path
from collections.abc import Mapping
from urllib.request import Request,urlopen
from urllib.error import HTTPError,URLError
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from scripts.target_scale_recovery import RID,sha,write,memory

def digest(room):
    # Stream every selected record, including full bills and all actors; no repr fallback.
    def default(value):
        if dataclasses.is_dataclass(value):return {f.name:getattr(value,f.name) for f in dataclasses.fields(value)}
        if isinstance(value,(datetime.date,datetime.datetime)):return value.isoformat()
        if isinstance(value,Mapping):return dict(value)
        raise TypeError(type(value).__name__)
    encoder=json.JSONEncoder(sort_keys=True,separators=(',',':'),default=default)
    def hashed(records):
        h=hashlib.sha256()
        for record in records:
            for part in encoder.iterencode(record):h.update(part.encode())
            h.update(b'\n')
        return h.hexdigest()
    return {name:hashed(records) for name,records in {
        'commands':room.commands,'events':room.market.events,
        'orders':room.market.orders.values(),'trades':room.market.trades,
        'physics':room.physical.rows,'interval_ledger':room.interval_ledger,
        'settlements':([actor,bill] for actor in sorted(room.settlements) for bill in room.settlements[actor]),
        'adjustments':([actor,bill] for actor in sorted(room.settlement_adjustments) for bill in room.settlement_adjustments[actor]),
        'monthly':room.monthly_adjustment_ledger,
        'state':[room.clock_cursor(),room.finalized_months,room.physical.generator_state,room.physical.production_state,room.physical.batteries,room.contract_book.records]
    }.items()}

def audit_digest(path):
    h=hashlib.sha256();counts={}
    with sqlite3.connect('file:'+str(path.resolve())+'?mode=ro',uri=True) as db:
        for name, in db.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"):
            if name.startswith('sqlite_'):continue
            counts[name]=0;h.update(name.encode())
            for row in db.execute('SELECT rowid,* FROM "'+name.replace('"','""')+'" ORDER BY rowid'):
                h.update(json.dumps(row,separators=(',',':')).encode());h.update(b'\n');counts[name]+=1
    return {'sha256':h.hexdigest(),'counts':counts}


def worker(a):
    from arena import server
    from arena.room import TrainingRoom
    from arena.decision_data import DecisionStore
    stages={};held={};lock=threading.Lock()
    def measured(name,fn):
        def call(*args,**kwargs):
            w,c=time.perf_counter(),time.process_time()
            try:return fn(*args,**kwargs)
            finally:
                row=stages.setdefault(name,{'calls':0,'wall':0.,'cpu':0.})
                row['calls']+=1;row['wall']+=time.perf_counter()-w;row['cpu']+=time.process_time()-c
        return call
    if a.detailed:
        from arena import npc_arrival_adapter,npc_production,physical_world
        for owner,key in ((server,'_room_from_archive'),(server,'_prepare_export_records'),(TrainingRoom,'start'),(TrainingRoom,'advance_tick'),(TrainingRoom,'_open_day'),(TrainingRoom,'_settle'),(npc_arrival_adapter,'drain'),(npc_production,'prepare_factory_plan'),(physical_world.PhysicalWorld,'propose'),(DecisionStore,'append')):
            setattr(owner,key,measured(key,getattr(owner,key)))
        original_bytes=Path.read_bytes
        def read_bytes(path,*args,**kwargs):
            if path.name==RID+'.json':return measured('archive_read',original_bytes)(path,*args,**kwargs)
            return original_bytes(path,*args,**kwargs)
        Path.read_bytes=read_bytes
        original_loads=server.json.loads
        def decode(value,*args,**kwargs):
            if isinstance(value,(str,bytes)) and len(value)>100000:return measured('large_json_decode',original_loads)(value,*args,**kwargs)
            return original_loads(value,*args,**kwargs)
        server.json.loads=decode
    original=server.load_room
    def load(*args,**kwargs):
        w,c=time.perf_counter(),time.process_time()
        callback=kwargs.get('progress')
        def progress(done,total):
            if callback:callback(done,total)
            if done%100==0 or done==total:write(a.output/'restore-progress.json',{'commands_done':done,'commands_total':total,'seconds':time.perf_counter()-w,**memory()})
        kwargs['progress']=progress
        room=original(*args,**kwargs)
        held['room']=room
        write(a.output/'profile.json',{'load_wall':time.perf_counter()-w,'load_cpu':time.process_time()-c,'stages_inclusive':stages,'tool_sha256':sha(Path(__file__)),**memory()})
        return room
    server.load_room=load
    def control():
        for line in sys.stdin:
            command=line.strip()
            if command!='validate':continue
            try:
                with server.ROOM_LOCK:
                    r=held['room'];w=time.perf_counter();before=digest(r);cursor=r.clock_cursor()
                    error=None
                    try:r.advance_tick()
                    except ValueError as e:error=str(e)
                    after=digest(r)
                    write(a.output/'validation.json',{'before':before,'after_one_tick':after,'cursor_before':cursor,'cursor_after':r.clock_cursor(),'advance_error':error,'finished':r.finished,'seconds':time.perf_counter()-w,**memory()})
            except Exception as e:
                import traceback
                write(a.output/'validation-error.json',{'error':repr(e),'traceback':traceback.format_exc()})
    threading.Thread(target=control,daemon=True).start()
    sys.argv=['probe','--host','127.0.0.1','--port',str(a.port),'--data-dir',str(a.output/'data')]
    server.main()

def probe(a):
    a.output.mkdir(parents=True,exist_ok=False)
    manifest=json.loads((a.stage/'manifest.json').read_text())
    shutil.copytree(a.stage/'data',a.output/'data')
    assert all(sha(a.output/'data'/key)==value['sha256'] for key,value in manifest['files'].items())
    audit_before=audit_digest(a.output/'data/rooms/decisions.sqlite3')
    with socket.socket() as s:s.bind(('127.0.0.1',0));port=s.getsockname()[1]
    origin=f'http://127.0.0.1:{port}';requests=[];t=time.perf_counter();deadline=t+a.seconds
    cmd=[sys.executable,__file__,'worker','--output',str(a.output.resolve()),'--port',str(port)]
    if a.detailed:cmd.append('--detailed')
    peak=0
    with (a.output/'service.log').open('w') as log:
        p=subprocess.Popen(cmd,stdin=subprocess.PIPE,stdout=log,stderr=log,text=True)
        def guard():
            nonlocal peak
            assert p.poll() is None,'child exited'
            rss=0
            for line in Path(f'/proc/{p.pid}/status').read_text().splitlines():
                if line.startswith('VmRSS:'):rss=int(line.split()[1])*1024
            peak=max(peak,rss)
            if rss>a.rss_gib*1024**3:raise RuntimeError('measurement RSS guard')
            if time.perf_counter()>deadline:raise TimeoutError('measurement wall budget, not an acceptance SLA')
        def call(path,body=None,token=None):
            began=time.perf_counter();req=Request(origin+path,data=None if body is None else json.dumps(body).encode(),headers={'Content-Type':'application/json',**({'Authorization':'Bearer '+token} if token else {})})
            try:
                with urlopen(req,timeout=30) as r:status,value=r.status,json.load(r)
            except HTTPError as r:status,value=r.code,json.load(r)
            requests.append({'path':path,'status':status,'seconds':time.perf_counter()-began});return status,value
        result={'stage':str(a.stage),'detailed':a.detailed,'budget_seconds':a.seconds,'scope':__doc__}
        try:
            while True:
                guard()
                try:
                    if call('/api/manage/bootstrap')[0]==200:break
                except URLError:pass
                time.sleep(.2)
            result['spawn_to_health']=time.perf_counter()-t
            status,login=call('/api/manage/login',{'username':'member','password':'Synthetic-Scale-Only-2026'});assert status==200;token=login['token']
            queued=time.perf_counter()
            while True:
                guard();status,payload=call('/api/manage/overview',token=token)
                if status==200:break
                assert status==202,(status,payload)
                time.sleep(.5)
            result['overview_ready']=time.perf_counter()-queued
            status,view=call('/api/rooms/'+RID,token=payload['room_session']['token']);assert status==200
            assert payload['room']['clock_cursor']==manifest['state']['cursor']
            result.update(spawn_to_first_usable_http=time.perf_counter()-t,cursor_equal=True,response_bytes=len(json.dumps(view).encode()))
            write(a.output/'http-ready.json',result)
            p.stdin.write('validate\n');p.stdin.flush()
            while not (a.output/'validation.json').exists() and not (a.output/'validation-error.json').exists():guard();time.sleep(.5)
            if (a.output/'validation-error.json').exists():raise AssertionError((a.output/'validation-error.json').read_text())
            result['validation_completed']=True
            result['audit_before']=audit_before
            result['audit_after']=audit_digest(a.output/'data/rooms/decisions.sqlite3')
            assert result['audit_before']==result['audit_after'],'original indexed records changed'
            result['archive_unchanged']=sha(a.output/'data/rooms'/(RID+'.json'))==manifest['files']['rooms/'+RID+'.json']['sha256']
            assert result['archive_unchanged']
            result['status']='completed'
        except Exception as e:result.update(status='failed',error=repr(e));raise
        finally:
            result.update(peak_sampled_rss=peak,elapsed=time.perf_counter()-t,requests=requests)
            write(a.output/'result.json',result)
            p.terminate()
            try:p.wait(timeout=15)
            except subprocess.TimeoutExpired:p.kill();p.wait()
    print(json.dumps({k:v for k,v in result.items() if k!='requests'}),flush=True)

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('mode',choices=['probe','worker']);p.add_argument('--stage',type=Path);p.add_argument('--output',type=Path,required=True);p.add_argument('--port',type=int);p.add_argument('--seconds',type=float,default=1800);p.add_argument('--rss-gib',type=float,default=8);p.add_argument('--detailed',action='store_true');a=p.parse_args();worker(a) if a.mode=='worker' else probe(a)
if __name__=='__main__':main()
