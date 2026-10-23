"""Compare sequential isolated measurements; never infer office LAN latency."""
import argparse
import json
from pathlib import Path
p=argparse.ArgumentParser(description=__doc__)
p.add_argument('baseline',type=Path);p.add_argument('candidate',type=Path);p.add_argument('--output',type=Path,required=True)
a=p.parse_args();before=json.loads(a.baseline.read_text(encoding='utf-8'));after=json.loads(a.candidate.read_text(encoding='utf-8'))
for key in ['subjects','clients','rounds','sqlite_lease_seconds','financial_digest']:
    assert before[key]==after[key],key
for run in [before,after]:
    for key in ['exact_replay','idempotent','evidence_ids_preserved']:assert run[key],key
rows=[]
for name in ['normal','contended','login','duplicates']:
    for metric in ['p50_seconds','p95_seconds','max_seconds']:
        old,new=before[name][metric],after[name][metric]
        rows.append(dict(metric=name+'.'+metric,baseline=old,candidate=new,ratio=new/old))
for key in ['cold_restore_seconds','cold_restore_contended_seconds']:
    rows.append(dict(metric=key,baseline=before[key],candidate=after[key],ratio=after[key]/before[key]))
if before.get('cold_http') and after.get('cold_http'):
    assert before['cold_http']['initial_status']==after['cold_http']['initial_status']==202
    for metric in ['initial_seconds','login_seconds','login_during_restore_seconds','ready_seconds']:
        old,new=before['cold_http'][metric],after['cold_http'][metric]
        rows.append(dict(metric='cold_http.'+metric,baseline=old,candidate=new,ratio=new/old))
result={'baseline_commit':before['source_commit'],'candidate_commit':after['source_commit'],
        'financial_digest_equal':True,'both_exact_replay':True,'rows':rows,
        'scope':'one small empirical paired sample; simulated clients, not office LAN acceptance'}
assert not a.output.exists(),'refuse overwrite'
a.output.write_text(json.dumps(result,indent=2),encoding='utf-8');print(json.dumps(result,indent=2))
