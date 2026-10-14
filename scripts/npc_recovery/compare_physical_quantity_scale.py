from datetime import date
from pathlib import Path
import json,time
from arena.room import TrainingRoom,token_hash
from arena.config import load_rules_for_date
from arena.engine_version import ENGINE_FINGERPRINT
start=time.monotonic();day=date(2026,10,1)
def run(factor):
 r=TrainingRoom(load_rules_for_date(day),day,42,token_hash('scale-host'),token_hash('scale-invite'),roster_settings={'physical_quantity_multiplier':factor},physical_options={'npc_enabled':False},training_end_day=day)
 r.start()
 while not r.finished:r.advance_tick()
 return r
a=run(1);b=run(30)
max_demand_error=max_price_error=max_balance=0.
for ra,rb in zip(a.physical.rows,b.physical.rows):
 max_demand_error=max(max_demand_error,max(abs(rb['requested_mw'][n]-30*ra['requested_mw'][n]) for n in ra['requested_mw']))
 max_price_error=max(max_price_error,abs(rb['user_price_yuan_per_mwh']-ra['user_price_yuan_per_mwh']))
 max_balance=max(max_balance,abs(sum(rb['meters_mwh'].values())))
assert len(a.roster)==len(b.roster)==1350
assert a.physical.step==b.physical.step==96
assert max_demand_error<.2,max_demand_error
assert max_balance<1e-6,max_balance
# Discrete rounding and dispatch degeneracy need reporting, not hidden tolerance expansion.
result={'fingerprint':ENGINE_FINGERPRINT,'subjects':1350,'points':96,'multiplier':30,'synthetic_not_provincial_calibration':True,'max_demand_error_mw':max_demand_error,'max_price_difference_yuan_per_mwh':max_price_error,'max_meter_balance_residual_mwh':max_balance,'elapsed_seconds':time.monotonic()-start,'largest_gross_factory_mw':max(m.profile['rated_mw']*m.load_factor for m in b.production.values()),'maximum_buy_hourly_forecast_mwh':max(b.planned_meter_hourly(p.id,day,h) for p in b.roster if p.claimable and p.side=='buy' for h in range(24)),'single_order_cap_mwh':b.rules.max_order_quantity_mwh}
Path('output/npc-recovery').mkdir(parents=True,exist_ok=True)
Path('output/npc-recovery/full-roster-scale-result.json').write_text(json.dumps(result,indent=2))
print(json.dumps(result),flush=True)
