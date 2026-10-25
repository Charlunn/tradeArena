"""Additional correctness pair: restore day16, continue through original training end after real new NPC trades.

This pair is separate from day31 ABBA performance statistics. All continuation
uses stock advance_tick/save_room, on disposable copies, without changing horizon.
"""
import argparse,json,os,shutil,sqlite3,subprocess,time
from itertools import count
from pathlib import Path
from unittest.mock import patch
from uuid import UUID
import matched_cold_metadata as m
util=m.util;HERE=Path(__file__).resolve()


def audit_path(output):
    saved=output/'continued/data/rooms/decisions.sqlite3'
    return saved if saved.exists() else output/'data/rooms/decisions.sqlite3'


def snapshot(r,output):return {**m.business(r),'audit_index':util.audit_digest(audit_path(output))}


def worker(a):
    api=m.source_imports(a.source)
    from arena.room import TrainingRoom
    spec=json.loads(Path(os.environ['TRADEARENA_ACTIVE_SPEC']).read_text())
    original_count=util.audit_digest(a.output/'data/rooms/decisions.sqlite3')['counts']['decisions']
    seq=count(spec['audit_uuid_start']+original_count);context={};original_load=api.load_room;original_tick=TrainingRoom.advance_tick
    def loaded(*args,**kwargs):
        r=original_load(*args,**kwargs);context['room']=r;return r
    def resume(r):
        if r is not context.get('room') or context.get('busy') or context.get('resumed'):return original_tick(r)
        context['busy']=True;began=time.perf_counter();before={'commands':len(r.commands),'orders':len(r.market.orders),'trades':len(r.market.trades),'points':r.physical.step,'cursor':r.clock_cursor()};ticks=0
        destination=a.output/'continued/data';shutil.copytree(a.output/'data',destination)
        last_day=r.physical.step//96;new_audits=0;first_window=None
        audit_file=(a.output/'new-continuation-audits.jsonl').open('w')
        while not r.finished:
            original_tick(r);ticks+=1
            assert ticks<=len(spec['commands'])-before['commands'],'continuation exceeded fixed command recipe'
            assert r.commands[-1]==spec['commands'][len(r.commands)-1]
            if first_window is None and r.clock_cursor()['is_trading_day'] and r.current_point==41:
                first_window={'cursor':r.clock_cursor(),'orders':len(r.market.orders),'trades':len(r.market.trades)}
                assert first_window['orders']>before['orders'] and first_window['trades']>before['trades'],'no real new NPC orders/trades at first restored trading window'
            day=r.physical.step//96
            if day!=last_day or r.finished:
                for row in r.pending_decisions:audit_file.write(m.encoded(row).decode()+'\n')
                new_audits+=len(r.pending_decisions);audit_file.flush()
                api.save_room(util.RID,r,directory=destination/'rooms');last_day=day
                util.write(a.output/'continuation-progress.json',{'day':day,'commands':len(r.commands),'stock_ticks':ticks,'orders':len(r.market.orders),'trades':len(r.market.trades),'new_audits':new_audits})
        audit_file.close();assert first_window is not None
        after={'commands':len(r.commands),'orders':len(r.market.orders),'trades':len(r.market.trades),'points':r.physical.step,'cursor':r.clock_cursor()}
        util.write(a.output/'continuation.json',{'before':before,'after':after,'first_trading_window':first_window,'stock_tick_calls':ticks,'new_original_audit_records':new_audits,'daily_save_cadence_matches_generation':True,'seconds_including_copy_and_save':time.perf_counter()-began,'legacy_validation_field_after_one_tick':'after full remaining fixed tick recipe to original training end; see stock_tick_calls'})
        context['resumed']=True;context['busy']=False
    api.load_room=loaded;TrainingRoom.advance_tick=resume
    def fixed_session(n):assert n==32;return 'M'*43
    util.__file__=str(HERE);util.digest=lambda r:snapshot(r,a.output)
    with patch('arena.management.token_urlsafe',side_effect=fixed_session),patch('arena.decision_data.uuid4',side_effect=lambda:UUID(int=next(seq))),patch('arena.decision_data.utc_now',return_value=spec['audit_time']),patch.object(api,'utc_now',return_value=spec['audit_time']):util.worker(a)


def prefix_equal(first,reference,limit=None):
    with sqlite3.connect('file:'+str(first.resolve())+'?mode=ro',uri=True) as x,sqlite3.connect('file:'+str(reference.resolve())+'?mode=ro',uri=True) as y:
        count_rows=x.execute('SELECT count(*) FROM decisions').fetchone()[0] if limit is None else limit
        rows1=x.execute('SELECT rowid,* FROM decisions ORDER BY rowid LIMIT ?',(count_rows,));rows2=y.execute('SELECT rowid,* FROM decisions ORDER BY rowid LIMIT ?',(count_rows,));seen=0
        for a,b in zip(rows1,rows2):assert a==b,('complete audit prefix mismatch',seen+1);seen+=1
        assert seen==count_rows,'missing prefix rows'
        return count_rows


def probe(a):
    os.environ['TRADEARENA_MATCHED_SOURCE']=str(a.source);os.environ['TRADEARENA_ACTIVE_SPEC']=str(a.spec.resolve())
    util.__file__=str(HERE);util.digest=lambda r:snapshot(r,a.output);util.probe(a)
    value=json.loads((a.output/'validation.json').read_text());expected=json.loads((a.stage/'business.json').read_text());before=dict(value['before']);audit_before=before.pop('audit_index');assert before==expected
    assert value['advance_error'] is None and value['finished'];info=json.loads((a.output/'continuation.json').read_text());assert info['first_trading_window']['cursor']['is_trading_day'] and info['first_trading_window']['cursor']['current_point']==41
    initial=a.output/'data/rooms/decisions.sqlite3';continued=a.output/'continued/data/rooms/decisions.sqlite3';count_initial=audit_before['counts']['decisions'];assert prefix_equal(initial,continued)==count_initial
    reference=a.stage.parent/'day31/data/rooms/decisions.sqlite3';total=prefix_equal(continued,reference)
    payload=json.loads((a.output/'continued/data/rooms'/f'{util.RID}.json').read_text());spec=json.loads(a.spec.read_text());assert payload['commands']==spec['commands']
    manifest=json.loads((a.stage/'manifest.json').read_text());assert payload['engine_fingerprint']==manifest['source']['engine_fingerprint']
    assert total==count_initial+info['new_original_audit_records'];assert value['after_one_tick']['audit_index']==util.audit_digest(continued)
    reference_stage=a.stage.parent/'day31';reference_business=json.loads((reference_stage/'business.json').read_text());after=dict(value['after_one_tick']);after.pop('audit_index');assert after==reference_business,'full resumed business differs from uninterrupted generation'
    assert payload==json.loads((reference_stage/'data/rooms'/f'{util.RID}.json').read_text()),'resumed full archive differs from same-version uninterrupted archive'
    assert util.audit_digest(continued)==util.audit_digest(reference),'resumed complete audit differs from uninterrupted generation'
    util.write(a.output/'active-equivalence.json',{'status':'passed','generation_equals_pre_resume_business':True,'all_original_audit_fields_prefix_unchanged':True,'all_continued_audit_fields_equal_uninterrupted_generation':True,'full_resumed_business_and_archive_equal_uninterrupted_generation':True,'continued_records':total,'new_audit_records':info['new_original_audit_records'],'stock_tick_calls':info['stock_tick_calls'],'after':info['after'],'scope':'correctness pair, not included in day31 ABBA performance statistics'})


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('mode',choices=['worker','probe']);p.add_argument('--source',type=Path,default=Path(os.environ.get('TRADEARENA_MATCHED_SOURCE',str(HERE.parents[1]))));p.add_argument('--output',type=Path,required=True);p.add_argument('--spec',type=Path);p.add_argument('--stage',type=Path);p.add_argument('--seconds',type=float,default=1800);p.add_argument('--rss-gib',type=float,default=8);p.add_argument('--port',type=int);p.add_argument('--detailed',action='store_true');a=p.parse_args();a.source=a.source.resolve();worker(a) if a.mode=='worker' else probe(a)
if __name__=='__main__':main()
