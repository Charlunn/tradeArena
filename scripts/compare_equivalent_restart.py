"""Same-runner ABBA new-process HTTP recovery with exact full economic digests."""
import argparse,json,statistics
from pathlib import Path
p=argparse.ArgumentParser(description=__doc__);p.add_argument('reports',nargs=4,type=Path);p.add_argument('--output',type=Path,required=True);a=p.parse_args()
reports=[json.loads(f.read_text()) for f in a.reports]
assert len({r['independent_replay_digest'] for r in reports})==1
assert len({(r['subjects'],r['physical_steps']) for r in reports})==1
rows=[]
for label,r in zip(('baseline','candidate','candidate','baseline'),reports):
 assert r['positions_equal'] and r['cursor_equal'] and r['archive_unchanged'] and r['exact_replay'] and r['profiled']
 assert r['first_overview_status']==202
 rows.append({'source':label,'commit':r['commit'],'ready_seconds':r['ready_seconds'],'startup_health_seconds':r['startup_health_seconds'],'login_during_restore_seconds':r['teacher_login_during_restore_seconds'],'profile':r['restore_profile']})
medians={name:statistics.median(r['ready_seconds'] for r in rows if r['source']==name) for name in ('baseline','candidate')}
result={'scope':__doc__,'all_exact_equivalence':True,'order':'ABBA','rows':rows,'medians':medians,'ratio':medians['candidate']/medians['baseline'],'full_digest':reports[0]['independent_replay_digest'],'limits':'No OS-cache purge or office LAN. Inclusive stage times overlap. Profiling overhead applies to both sources. No assumed unique cause of the historical55.247s sample.'}
a.output.parent.mkdir(parents=True,exist_ok=True);a.output.write_text(json.dumps(result,indent=2));print(json.dumps(result))
