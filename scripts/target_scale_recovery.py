"""Bounded 1350-subject staged recovery baseline; isolated simulation only.

Fresh processes, not OS disk-cache cold. No production tuning or SLA is implied.
"""
from pathlib import Path
import argparse,datetime,hashlib,json,os,platform,resource,shutil,sys,time
ROOT=Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:sys.path.insert(0,str(ROOT))
RID='scalecold001'


def sha(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as f:
        for block in iter(lambda:f.read(1024*1024),b''):h.update(block)
    return h.hexdigest()


def memory():
    row={'peak_rss_bytes':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss*1024}
    for line in Path('/proc/self/status').read_text().splitlines():
        if line.startswith('VmRSS:'):row['rss_bytes']=int(line.split()[1])*1024
    return row


def write(path,value):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    tmp=path.with_suffix(path.suffix+'.pending');tmp.write_text(json.dumps(value,indent=2,default=str));tmp.replace(path)


def build(args):
    from arena import server
    from arena.room import TrainingRoom,token_hash
    from arena.management import Management
    from arena.config import load_rules_for_date
    from arena.engine_version import ENGINE_FINGERPRINT
    out=args.output.resolve();out.mkdir(parents=True,exist_ok=True);data=out/'live';rooms=data/'rooms';manager=Management(data/'management.json')
    started=time.monotonic();events=[]
    if args.resume:
        r=server.load_room(RID,directory=rooms,management=manager)
        events=json.loads((out/'progress.json').read_text())['events']
    else:
        if (rooms/(RID+'.json')).exists():raise ValueError('existing archive retained;use explicit --resume')
        accounts=manager.read()
        for name,role in (('teacher','super_admin'),('member','member')):manager.create_account(accounts,name,'Synthetic-Scale-Only-2026',name,role,'assigned')
        accounts['room_id']=RID;accounts['accounts']['member'].update(room_id=RID,seat_id='load_cement_002');manager.save(accounts)
        day=datetime.date(2026,10,1)
        print(json.dumps({'phase':'construct','at':time.time()}),flush=True)
        t=time.monotonic()
        r=TrainingRoom(load_rules_for_date(day),day,73,token_hash(manager.room_token(accounts,RID,'teacher')),token_hash('synthetic-scale-invite'),
            training_end_day=datetime.date(2026,10,31),clock_options={'mode':'manual'},
            roster_settings={'physical_quantity_multiplier':30},physical_options={'npc_enabled':True,'npc_policy':'enterprise-reconstruction-v1','npc_arrivals':True,'npc_production_plans':True,'synthetic_mixed_generation':True})
        r.managed=True;r.room_id=RID;r.record_decisions=True
        r.assign_seat('load_cement_002','member',token_hash(manager.room_token(accounts,RID,'member')))
        assert len(r.roster)==1350
        print(json.dumps({'phase':'constructed','seconds':time.monotonic()-t,**memory()}),flush=True)
        r.start();print(json.dumps({'phase':'started','points':r.physical.step,'elapsed':time.monotonic()-started,**memory()}),flush=True)
    r.room_id=RID
    source={'commit':os.popen('git rev-parse HEAD').read().strip(),'engine_fingerprint':ENGINE_FINGERPRINT,'seed':r.seed,'subjects':len(r.roster),'npc':r.npc_enabled,'policy':r.physical_options,'roster_settings':r.roster_settings,'start_day':str(r.start_day),'training_end_day':str(r.training_end_day),'platform':platform.platform(),'python':sys.version,'cpu_count':os.cpu_count(),'budget_seconds':args.seconds,'rss_limit_bytes':args.rss_gib*1024**3,'disk_reserve_bytes':4*1024**3,'scope':__doc__}
    write(out/'conditions.json',source)
    def save(label,reason):
        t=time.monotonic();server.save_room(RID,r,directory=rooms);elapsed=time.monotonic()-t
        archive=rooms/(RID+'.json');db=rooms/'decisions.sqlite3'
        row={'label':label,'reason':reason,'points':r.physical.step,'completed_days':r.physical.step//96,'finished':r.finished,'cursor':r.clock_cursor(),'orders':len(r.market.orders),'trades':len(r.market.trades),'commands':len(r.commands),'save_seconds':elapsed,'archive_bytes':archive.stat().st_size,'index_bytes':db.stat().st_size if db.exists() else 0,'elapsed_this_process':time.monotonic()-started,**memory()}
        events.append(row);write(out/'progress.json',{'events':events,'last':row,'status':reason});print(json.dumps(row),flush=True)
        if label in ('day01','day04','day08','day16','day31','stopped'):
            dest=out/'stages'/label
            if dest.exists():dest=out/'stages'/(label+'-'+str(r.physical.step))
            dest.mkdir(parents=True,exist_ok=False);shutil.copytree(data,dest/'data')
            write(dest/'manifest.json',{'source':source,'state':row,'files':{str(p.relative_to(dest/'data')):{'bytes':p.stat().st_size,'sha256':sha(p)} for p in (dest/'data').rglob('*') if p.is_file()}})
    save('start','running');last=r.physical.step//96;mark=time.monotonic();stop=None
    while not r.finished and r.physical.step//96<args.days:
        r.advance_tick();completed=r.physical.step//96
        if completed!=last or r.finished:
            rowmark=time.monotonic();save('day'+str(completed).zfill(2),'running' if not r.finished else 'finished');last=completed
            print(json.dumps({'phase':'day_cost','completed_days':completed,'seconds_since_previous_save':rowmark-mark}),flush=True);mark=time.monotonic()
        if time.monotonic()-started>=args.seconds:stop='measurement wall budget';break
        if memory().get('rss_bytes',0)>=args.rss_gib*1024**3:stop='RSS safety guard';break
        if shutil.disk_usage(out).free<4*1024**3:stop='disk reserve guard';break
    if stop:save('stopped',stop)
    elif not r.finished and last not in (1,4,8,16,31):save('stopped','requested stage reached')
    write(out/'build-result.json',{'status':stop or ('finished' if r.finished else 'requested_stage'),'points':r.physical.step,'completed_days':r.physical.step//96,'finished':r.finished,'elapsed':time.monotonic()-started,**memory()})


def main():
    p=argparse.ArgumentParser(description=__doc__);sub=p.add_subparsers(dest='mode',required=True)
    q=sub.add_parser('build');q.add_argument('--output',type=Path,required=True);q.add_argument('--days',type=int,default=31);q.add_argument('--seconds',type=float,default=1800);q.add_argument('--rss-gib',type=float,default=8);q.add_argument('--resume',action='store_true')
    a=p.parse_args();build(a)
if __name__=='__main__':main()
