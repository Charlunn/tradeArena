"""Bounded same-source startup decomposition; retain all eight overhead controls.

Reuse a previously signed snapshot when supplied. No business optimization or
security/GC/native solver setting changes. Full and startup modes differ only
in inclusive diagnostic spans. They both retain native input/output tracing.
"""
import argparse,hashlib,json,statistics,subprocess,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from scripts.diagnose_same_archive import ROOT,sha
from scripts.analyze_same_archive import evidence


def run(source,snapshot,out):
    out.mkdir(parents=True,exist_ok=False)
    manifest=json.loads((snapshot/'manifest.json').read_text())
    expected=evidence(snapshot/'template/rooms/decisions.sqlite3')
    tools={str(p):sha(p) for p in (Path(__file__).resolve(),ROOT/'scripts/diagnose_same_archive.py',ROOT/'scripts/recovery_observer.py')}
    (out/'instrumentation.json').write_text(json.dumps(tools,indent=2))
    schedule=['full','startup','startup','full','startup','full','full','startup']
    cases=[];signatures=set()
    for index,mode in enumerate(schedule):
        assert all(sha(Path(p))==h for p,h in tools.items()),'instrumentation changed during batch'
        path=out/f'{index:02d}-{mode}'
        subprocess.run([sys.executable,str(ROOT/'scripts/diagnose_same_archive.py'),'probe','--source',str(source),'--snapshot',str(snapshot),'--output',str(path),'--mode',mode],check=True)
        r=json.loads((path/'result.json').read_text())
        assert r['archive_unchanged'] and r['positions_equal'] and r['cursor_equal'] and r['input_files_equal']
        assert r['archive_sha256']==manifest['files']['rooms/samearchive1.json']
        assert r['validated']['business_digest']==manifest['business_digest']
        assert evidence(path/'data/rooms/decisions.sqlite3')==expected
        assert r['solvers'] and all(x['success'] for x in r['solvers'])
        sequence=[(x['input_sha256'],x['nit'],x['crossover_nit'],x['status'],x['solution_sha256']) for x in r['solvers']]
        signatures.add(hashlib.sha256(json.dumps(sequence,separators=(',',':')).encode()).hexdigest())
        cases.append({'ordinal':index,'mode':mode,'result':r})
        (out/'progress.json').write_text(json.dumps(cases,indent=2))
    summary={m:{'load_values':[c['result']['load']['wall'] for c in cases if c['mode']==m],'median_load':statistics.median(c['result']['load']['wall'] for c in cases if c['mode']==m),'median_ready':statistics.median(c['result']['ready_seconds'] for c in cases if c['mode']==m)} for m in ('full','startup')}
    result={'cases':cases,'summary':summary,'incremental_observer_contrast':summary['startup']['median_load']/summary['full']['median_load']-1,'native_sequences_identical':len(signatures)==1,'native_signatures':sorted(signatures),'audit_sha256':expected[0],'audit_records':expected[1],'manifest':manifest,'scope':__doc__}
    (out/'results.json').write_text(json.dumps(result,indent=2))
    print(json.dumps({k:result[k] for k in ('summary','incremental_observer_contrast','native_sequences_identical','audit_records')}))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--source',type=Path,default=ROOT);p.add_argument('--snapshot',type=Path,required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args();run(a.source.resolve(),a.snapshot.resolve(),a.output.resolve())
