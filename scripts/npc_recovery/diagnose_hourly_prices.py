from pathlib import Path
import json, hashlib, time
from arena.server import load_room
from arena.engine_version import ENGINE_FINGERPRINT
root=Path('output/npc-recovery/arrival-full-month-final')
archive=root/'arrivemonth1.json'
before=hashlib.sha256(archive.read_bytes()).hexdigest()
start=time.monotonic()
room=load_room('arrivemonth1',directory=root)
assert room.finished
rows=[]
for hour in range(24):
    rt=[p*1000 for values in room.public_spot.values() for p in values[hour*4:hour*4+4]]
    da=[p*1000 for values in room.day_ahead_results.values() for p in values['prices'][hour*4:hour*4+4]]
    trades=[t for t in room.market.trades if t.period==hour]
    q=sum(t.quantity_mwh for t in trades)
    def summary(values):
        return {'count':len(values),'mean':sum(values)/len(values) if values else None,'floor80_fraction':sum(abs(p-80)<.001 for p in values)/len(values) if values else None,'min':min(values) if values else None,'max':max(values) if values else None}
    rows.append({'hour':hour,'rt':summary(rt),'da':summary(da),'fusion':summary([t.price*1000 for t in trades]),'fusion_mwh':q,'fusion_vwap':sum(t.price*1000*t.quantity_mwh for t in trades)/q if q else None})
assert hashlib.sha256(archive.read_bytes()).hexdigest()==before
result={'engine_fingerprint':ENGINE_FINGERPRINT,'archive_sha256':before,'synthetic_october_not_matched_season_to_jan_aug_observations':True,'elapsed_seconds':time.monotonic()-start,'hours':rows}
(root/'hourly-prices.json').write_text(json.dumps(result,indent=2))
print(json.dumps(result),flush=True)
