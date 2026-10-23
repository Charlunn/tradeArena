"""All-sample attribution for frozen-archive recovery; never discard slow cases."""
import argparse,hashlib,json,sqlite3,statistics
from contextlib import closing
from pathlib import Path


def evidence(path):
    with closing(sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True)) as db:
        query=db.execute('SELECT * FROM decisions ORDER BY id');columns=[x[0] for x in query.description];rows=[]
        for raw in query:
            row=dict(zip(columns,raw))
            for key in row:
                if key.endswith('_json'):row[key]=json.loads(row[key])
            rows.append(row)
    return hashlib.sha256(json.dumps(rows,sort_keys=True,separators=(',',':')).encode()).hexdigest(),len(rows)


def analyze(root):
    data=json.loads((root/'results.json').read_text());rows=data['results'];assert len(rows)>=16,'need two balanced cycles including overhead controls'
    signatures={};expected_evidence={}
    for source,manifest in data['manifests'].items():
        expected_evidence[source]=evidence(root/source/'template/rooms/decisions.sqlite3')
        subset=[x['result'] for x in rows if x['source']==source]
        assert len({x['archive_sha256'] for x in subset})==1,'per-source archive bytes changed'
        for r in subset:
            assert r['input_files_equal'] and r['archive_unchanged'] and r['positions_equal'] and r['cursor_equal']
            assert r['validated']['business_digest']==manifest['business_digest']
    assert len({m['business_digest'] for m in data['manifests'].values()})==1
    assert len(set(expected_evidence.values()))==1,'source audit records differ'
    summary={};details=[]
    for source in ('baseline','candidate'):
        summary[source]={}
        for mode in ('minimal','full'):
            cases=[x for x in rows if x['source']==source and x['mode']==mode];assert len(cases)>=4
            loads=[x['result']['load']['wall'] for x in cases]
            summary[source][mode]={'n':len(cases),'wall_values':loads,'median_wall':statistics.median(loads),'median_cpu':statistics.median(x['result']['load']['cpu'] for x in cases),'median_ready':statistics.median(x['result']['ready_seconds'] for x in cases)}
    for x in rows:
        r=x['result'];directory=Path(x['path']);assert evidence(directory/'data/rooms/decisions.sqlite3')==expected_evidence[x['source']],'original audit content changed'
        native=r['solvers'];signature=hashlib.sha256(json.dumps([(v['input_sha256'],v['nit'],v['crossover_nit'],v['status'],v['solution_sha256']) for v in native],separators=(',',':')).encode()).hexdigest()
        if x['mode']=='full':
            assert native and all(v['success'] for v in native)
            signatures.setdefault(signature,[]).append(x['ordinal'])
        details.append({'ordinal':x['ordinal'],'source':x['source'],'mode':x['mode'],'load':r['load'],'ready':r['ready_seconds'],'validation':r['validation'],'gc_seconds':sum(v['seconds'] for v in r['gc']),'gc_count':len(r['gc']),'gc_count_deltas':r.get('gc_count_deltas'),'gc_settings':r.get('gc_settings'),'solver_calls':len(native),'solver_wall':sum(v['wall'] for v in native),'solver_cpu':sum(v['cpu'] for v in native),'solver_hash_overhead_seconds':sum(v['hash_seconds'] for v in native),'solver_nit':sum(v['nit'] for v in native),'max_rss':max(v.get('rss',0) for v in r['samples']),'max_peak_rss':max(v.get('peak_rss',0) for v in r['samples']),'stages':r['stages']})
    ratio={mode:summary['candidate'][mode]['median_wall']/summary['baseline'][mode]['median_wall'] for mode in ('minimal','full')}
    overhead={source:summary[source]['full']['median_wall']/summary[source]['minimal']['median_wall']-1 for source in summary}
    slowest=max(details,key=lambda x:x['load']['wall']);fastest=min(details,key=lambda x:x['load']['wall'])
    return {'all_cases_retained':len(rows),'all_business_and_audit_exact':True,'audit_content':{k:{'sha256':v[0],'records':v[1]} for k,v in expected_evidence.items()},'archive_sha256_by_source':{k:v['files']['rooms/samearchive1.json'] for k,v in data['manifests'].items()},'instrumentation':json.loads((root/'instrumentation.json').read_text()) if (root/'instrumentation.json').exists() else None,'per_source_same_archive_bytes':True,'summary':summary,'candidate_to_baseline_ratio':ratio,'observed_full_observer_relative_overhead':overhead,'native_input_iteration_solution_signatures':signatures,'native_sequences_identical':len(signatures)==1,'slowest':slowest,'fastest':fastest,'cases':details,'limits':'Minimal mode includes a common load timer and post-load full validation. Ready time includes validation. Full observer overhead is measured, not subtracted. Same held parent-room footprint is intentional. Fresh process is not OS disk-cold; system counters are guest-visible and do not identify host scheduling/frequency uniquely.'}


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('root',type=Path);p.add_argument('--output',type=Path,required=True);a=p.parse_args();result=analyze(a.root.resolve());a.output.write_text(json.dumps(result,indent=2));print(json.dumps({k:result[k] for k in ('all_cases_retained','all_business_and_audit_exact','native_sequences_identical','summary','candidate_to_baseline_ratio','observed_full_observer_relative_overhead')}))


if __name__=='__main__':main()
