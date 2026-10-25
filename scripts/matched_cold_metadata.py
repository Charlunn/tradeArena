"""Fixed-input per-version compatible archives; strict engine guards remain intact.

Only synthetic fixture audit IDs/time and login nonce are fixed. No economic RNG,
forecast values, authorization rule, fingerprint or old archive is patched.
"""
import argparse,contextlib,dataclasses,datetime,hashlib,json,os,shutil,sqlite3,subprocess,sys,time
from collections.abc import Mapping
from itertools import count
from pathlib import Path
from unittest.mock import patch
from uuid import UUID
import target_scale_http as util
HERE=Path(__file__).resolve();RID=util.RID


def default(value):
    if dataclasses.is_dataclass(value):return {f.name:getattr(value,f.name) for f in dataclasses.fields(value)}
    if isinstance(value,(datetime.date,datetime.datetime)):return value.isoformat()
    if isinstance(value,Mapping):return dict(value)
    if isinstance(value,(set,frozenset)):return sorted(value)
    raise TypeError(type(value).__name__)


def encoded(value):return json.dumps(value,sort_keys=True,separators=(',',':'),default=default).encode()


def hash_rows(rows):
    h=hashlib.sha256()
    for row in rows:h.update(encoded(row));h.update(b'\n')
    return h.hexdigest()


def business(r):
    core={
        'commands':r.commands,'events':r.market.events,'orders':r.market.orders.values(),'trades':r.market.trades,
        'physics':r.physical.rows,'interval_ledger':r.interval_ledger,
        'settlements':([k,b] for k in sorted(r.settlements) for b in r.settlements[k]),
        'adjustments':([k,b] for k in sorted(r.settlement_adjustments) for b in r.settlement_adjustments[k]),
        'monthly':r.monthly_adjustment_ledger,
        'state':[r.clock_cursor(),r.finalized_months,r.physical.generator_state,r.physical.production_state,r.physical.batteries,r.contract_book.records],
    }
    extra={
        'published_inputs':[r.day_ahead_results,r.public_spot],
        'initial_configuration':[r.rules,r.spot_rules,r.month_preset,r.roster,r.roster_settings,r.physical_options,r.scenario_controls,r.generation_snapshot],
        'production_plans':([k,model.profile,sorted(model.plans.items()),sorted(model.recovery_targets.items()),model.curtailments] for k,model in sorted(r.production.items())),
        'generation_plans':sorted(r.generation_plans.items()),
        'battery_plans':[r.physical.battery_plans],
        'action_limits':sorted(r.market._actions.items()),
        'direction_limits':sorted(r.market._directions.items()),
        'npc_state':([k,v] for k,v in sorted(getattr(r,'npc_states',{}).items())),
        'arrival_queue':[r.npc_arrival_queue.export()] if hasattr(r,'npc_arrival_queue') else [],
        'arrival_budgets':[getattr(r,'npc_arrival_budgets',{})],
        'request_receipts':[r.request_receipts],
    }
    return {key:hash_rows(rows) for key,rows in {**core,**extra}.items()}


def source_imports(source):
    sys.path.insert(0,str(source))
    from arena import server
    assert Path(server.__file__).resolve()==source/'arena/server.py'
    return server


def fingerprint_files(source):
    return {str(p.relative_to(source)):util.sha(p) for p in [*sorted((source/'arena').glob('*.py')),source/'worldpilot/world.py',*sorted((source/'config').glob('*.json'))]}


def build(a):
    api=source_imports(a.source)
    from arena.room import TrainingRoom,token_hash
    from arena.management import Management
    from arena.config import load_rules_for_date
    from arena.engine_version import ENGINE_FINGERPRINT
    from arena import public_forecast
    spec=json.loads(a.spec.read_text());assert 'engine_fingerprint' not in spec
    out=a.output.resolve();out.mkdir(parents=True,exist_ok=False);data=out/'live';data.mkdir()
    manager=Management(data/'management.json');manager.save(spec['management_template'])
    fixture=spec['constructor'];start=time.perf_counter();day=datetime.date.fromisoformat(fixture['start_day'])
    room=TrainingRoom(load_rules_for_date(day),day,fixture['seed'],token_hash(manager.room_token(spec['management_template'],RID,'teacher')),token_hash('synthetic-scale-invite'),training_end_day=datetime.date.fromisoformat(fixture['training_end_day']),clock_options=fixture['clock_options'],roster_settings=fixture['roster_settings'],physical_options=fixture['physical_options'])
    room.managed=True;room.room_id=RID;room.record_decisions=True;assert len(room.roster)==1350
    util.write(out/'initial-business.json',business(room))
    forecast_hash=hashlib.sha256();forecast_count=0;forecast_seconds=0.;original=public_forecast._legacy_delivery_forecast
    forecast_log=(out/'published-forecast-digests.jsonl').open('w')
    def observed(r,target):
        nonlocal forecast_count,forecast_seconds
        value=original(r,target);began=time.perf_counter();raw=encoded({'issued_step':r.physical.step,'target':target,'forecast':value});forecast_hash.update(raw);forecast_hash.update(b'\n');forecast_count+=1
        forecast_log.write(json.dumps({'index':forecast_count,'step':r.physical.step,'target':target.isoformat(),'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw)})+'\n');forecast_seconds+=time.perf_counter()-began
        return value
    events=[];last=room.physical.step//96;seq=count(spec['audit_uuid_start']);audit_count=0
    def fixed_uuid():
        nonlocal audit_count
        audit_count+=1;return UUID(int=next(seq))
    source={'commit':subprocess.check_output(['git','rev-parse','HEAD'],cwd=a.source,text=True).strip(),'engine_fingerprint':ENGINE_FINGERPRINT,'source_files':fingerprint_files(a.source),'input_spec_sha256':util.sha(a.spec),'tool_sha256':util.sha(HERE),'subjects':1350,'fixture':fixture,'budgets':{'seconds':a.seconds,'rss_gib':a.rss_gib}}
    util.write(out/'conditions.json',source)
    def save(label):
        mark=time.perf_counter();api.save_room(RID,room,directory=data/'rooms')
        row={'label':label,'points':room.physical.step,'completed_days':room.physical.step//96,'commands':len(room.commands),'orders':len(room.market.orders),'trades':len(room.market.trades),'save_seconds':time.perf_counter()-mark,'elapsed':time.perf_counter()-start,'audit_records_generated':audit_count,**util.memory()}
        events.append(row);util.write(out/'progress.json',{'events':events,'last':row});print(json.dumps(row),flush=True)
        if label in {'day16','day31'}:
            dest=out/'stages'/label;dest.mkdir(parents=True,exist_ok=False);shutil.copytree(data,dest/'data')
            util.write(dest/'manifest.json',{'source':source,'state':{**row,'cursor':room.clock_cursor(),'finished':room.finished},'files':{str(p.relative_to(dest/'data')):{'bytes':p.stat().st_size,'sha256':util.sha(p)} for p in (dest/'data').rglob('*') if p.is_file()}})
            mark=time.perf_counter();digest=business(room);util.write(dest/'business.json',digest);print(json.dumps({'phase':'business_hash','label':label,'seconds':time.perf_counter()-mark}),flush=True)
    with patch('arena.decision_data.uuid4',side_effect=fixed_uuid),patch('arena.decision_data.utc_now',return_value=spec['audit_time']),patch.object(api,'utc_now',return_value=spec['audit_time']),patch.object(public_forecast,'_legacy_delivery_forecast',observed):
        for index,cmd in enumerate(spec['commands'],1):
            if cmd['type']=='join':room.assign_seat(cmd['seat_id'],cmd['name'],cmd['token_digest'],cmd['telemetry_mode'])
            elif cmd['type']=='start':room.start();save('start')
            elif cmd['type']=='tick':room.advance_tick()
            else:raise ValueError('unsupported fixed command '+cmd['type'])
            assert room.commands[-1]==cmd,(index,room.commands[-1],cmd)
            completed=room.physical.step//96
            if completed!=last:save('day'+str(completed).zfill(2));last=completed
            if time.perf_counter()-start>a.seconds or util.memory()['rss_bytes']>a.rss_gib*1024**3 or shutil.disk_usage(out).free<4*1024**3:raise RuntimeError('build resource watchdog; last saved archive retained')
    forecast_log.close();assert room.finished and room.commands==spec['commands']
    util.write(out/'build-result.json',{'status':'finished','elapsed':time.perf_counter()-start,'audit_records_generated':audit_count,'published_forecast_calls':forecast_count,'published_forecast_sha256':forecast_hash.hexdigest(),'forecast_observer_seconds':forecast_seconds,**util.memory()})


def compare(a):
    first=a.output/'A';second=a.output/'B';details={}
    assert json.loads((first/'initial-business.json').read_text())==json.loads((second/'initial-business.json').read_text())
    ca=json.loads((first/'conditions.json').read_text());cb=json.loads((second/'conditions.json').read_text())
    assert ca['input_spec_sha256']==cb['input_spec_sha256']
    changed=[k for k in ca['source_files'] if ca['source_files'][k]!=cb['source_files'][k]];assert changed==['arena/world_api.py'],changed
    ra=json.loads((first/'build-result.json').read_text());rb=json.loads((second/'build-result.json').read_text())
    for key in ['audit_records_generated','published_forecast_calls','published_forecast_sha256']:assert ra[key]==rb[key],key
    for label in ('day16','day31'):
        x=first/'stages'/label;y=second/'stages'/label
        assert json.loads((x/'business.json').read_text())==json.loads((y/'business.json').read_text()),label+' business'
        pa=json.loads((x/'data/rooms'/f'{RID}.json').read_text());pb=json.loads((y/'data/rooms'/f'{RID}.json').read_text())
        assert pa.pop('engine_fingerprint')==ca['engine_fingerprint'];assert pb.pop('engine_fingerprint')==cb['engine_fingerprint'];assert pa==pb,label+' archive fields'
        da=util.audit_digest(x/'data/rooms/decisions.sqlite3');db=util.audit_digest(y/'data/rooms/decisions.sqlite3');assert da==db,label+' audit originals'
        assert util.sha(x/'data/management.json')==util.sha(y/'data/management.json')
        assert util.sha(x/'data/rooms/decisions.sqlite3')==util.sha(y/'data/rooms/decisions.sqlite3'),label+' SQLite byte layout differs; investigate before timing'
        details[label]={'business_categories_equal':len(json.loads((x/'business.json').read_text())),'archive_only_difference':'engine_fingerprint','audit':da,'sqlite_bytes_equal':True,'pending_outbox_records':len(pa['pending_decisions']),'commands':len(pa['commands'])}
    util.write(a.output/'equivalence.json',{'status':'passed','allowed_archive_difference':['engine_fingerprint'],'only_changed_engine_source':changed,'stages':details,'published_forecast_calls':ra['published_forecast_calls'],'published_forecast_sha256':ra['published_forecast_sha256']})


def run_probe(a):
    os.environ['TRADEARENA_MATCHED_SOURCE']=str(a.source)
    util.__file__=str(HERE);util.digest=business
    util.probe(a)
    result=json.loads((a.output/'result.json').read_text());validation=json.loads((a.output/'validation.json').read_text());expected=json.loads((a.stage/'business.json').read_text())
    assert validation['before']==expected,'restored live business state differs from generation'
    if validation['finished']:assert validation['before']==validation['after_one_tick'] and validation['advance_error']=='room is not trading'
    util.write(a.output/'business-equivalence.json',{'status':'passed','categories':len(expected),'generation_equals_replay':True,'source':str(a.source),'source_commit':subprocess.check_output(['git','rev-parse','HEAD'],cwd=a.source,text=True).strip()})


def worker(a):
    api=source_imports(a.source)
    from arena.management import token_urlsafe
    def fixed_session(n):
        assert n==32,'unexpected synthetic session nonce request';return 'M'*43
    util.__file__=str(HERE);util.digest=business
    with patch('arena.management.token_urlsafe',side_effect=fixed_session):util.worker(a)


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('mode',choices=['build','compare','probe','worker']);p.add_argument('--source',type=Path,default=Path(os.environ.get('TRADEARENA_MATCHED_SOURCE',str(HERE.parents[1]))));p.add_argument('--output',type=Path,required=True);p.add_argument('--spec',type=Path);p.add_argument('--stage',type=Path);p.add_argument('--seconds',type=float,default=1800);p.add_argument('--rss-gib',type=float,default=8);p.add_argument('--port',type=int);p.add_argument('--detailed',action='store_true');a=p.parse_args();a.source=a.source.resolve()
    {'build':build,'compare':compare,'probe':run_probe,'worker':worker}[a.mode](a)
if __name__=='__main__':main()
