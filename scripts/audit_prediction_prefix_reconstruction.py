"""Exact-code reconstruction probe, explicitly distinct from stored observation evidence."""
import argparse,json,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from arena import server
from arena.engine_version import require_compatible
from arena.public_forecast import delivery_forecast
from datetime import date
from scripts.check_long_enterprise import plain
p=argparse.ArgumentParser();p.add_argument('--probes',type=Path,required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args();rows=[]
for directory in sorted(x for x in a.probes.iterdir() if x.is_dir()):
 f=json.loads((directory/'findings.json').read_text());archive=directory/'cooltrain001.json';original=archive.read_bytes();raw=json.loads(original);require_compatible(raw)
 assert raw['commands'][0]['type']=='start' and f['issued_step']==40
 r=server._room_from_archive(raw);r.start() # Real recorded initial command prefix; never set physical step by hand.
 assert r.physical.step==f['issued_step']
 weather=delivery_forecast(r,date.fromisoformat(f['target_day']));factory=r.physical.forecast_factory_points(f['customer'],date.fromisoformat(f['target_day']),f['target_hour'])
 assert plain(weather)==f['observed_original_forecast'];assert plain(factory)==f['observer_only_factory_points'];assert archive.read_bytes()==original
 rows.append({'case':f['case'],'status':'exact_reconstruction_equal','source':'same-engine private inputs + recorded start-command prefix','not_original_observation':True,'general_limit':'Only this known initial-command prefix tested; arbitrary mid-command/microsecond attendance and unlogged queries require separate timing reconstruction. Missing engine/inputs/target context means unknown, not hash inversion.'})
a.output.write_text(json.dumps(rows,indent=2));print(len(rows),'prefix probes passed')
