"""Strict economics/decision/full-replay equivalence for allocation-only changes."""
import argparse,json,statistics
from pathlib import Path


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('blocks',nargs=4,type=Path);p.add_argument('--output',type=Path,required=True);a=p.parse_args()
    reports=[json.loads((root/'report.json').read_text()) for root in a.blocks]
    expected=[json.loads((root/'expected.json').read_text()) for root in a.blocks]
    for key in ('subjects','physical_steps','commands','commands_sha256'):
        assert len({d[key] for d in reports})==1,key
    assert len({d['digest'] for d in expected})==1,'complete decisions/trades/meters/bills/cursor differ'
    assert len({tuple(d['evidence_ids']) for d in expected})==1,'pending evidence IDs differ across sources'
    assert all(d['pending_records']==expected[0]['pending_records'] for d in expected),'original evidence content differs'
    assert reports[0]['engine_fingerprint']==reports[3]['engine_fingerprint']
    assert reports[1]['engine_fingerprint']==reports[2]['engine_fingerprint']
    rows=[]
    for label,d in zip(('baseline','candidate','candidate','baseline'),reports):
        for r in d['runs']:
            assert r['exact_replay'] and r['evidence_ids_equal'] and r['archive_unchanged']
            assert r['digest']==expected[0]['digest']
            rows.append({'source':label,'commit':d['source_commit'],'seconds':r['seconds'],'cpu_seconds':r['cpu_seconds'],'stages':r['stages']})
    medians={name:statistics.median(r['seconds'] for r in rows if r['source']==name) for name in ('baseline','candidate')}
    result={'scope':__doc__,'order':'ABBA','workload':{k:reports[0][k] for k in ('subjects','physical_steps','commands','commands_sha256')},'full_digest':expected[0]['digest'],'all_exact_equivalence':True,'rows':rows,'medians':medians,'ratio':medians['candidate']/medians['baseline'],'interpretation':'One-machine fresh-process direct restore. No OS disk-cache purge, HTTP-process55s causality, office LAN or month-sized acceptance. Timings are observations, not hardcoded test thresholds.'}
    a.output.parent.mkdir(parents=True,exist_ok=True);a.output.write_text(json.dumps(result,indent=2));print(json.dumps(result))


if __name__=='__main__':main()
