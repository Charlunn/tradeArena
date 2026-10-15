from dataclasses import replace
from datetime import date
from pathlib import Path
import json,time
from arena.room import TrainingRoom,token_hash
from arena.config import load_rules_for_date
from arena.engine_version import ENGINE_FINGERPRINT
start=time.monotonic();day=date(2026,10,1)
r=TrainingRoom(replace(load_rules_for_date(day),initial_user_contract_ratio=0),day,42,token_hash('synthetic-large-host'),token_hash('synthetic-large-invite'),roster_settings={'physical_quantity_multiplier':30},physical_options={'npc_policy':'enterprise-reconstruction-v1','npc_arrivals':True},horizon_days=2)
r.start();r.advance_tick()
orders=list(r.market.orders.values());buy=[o for o in orders if o.side=='buy'];best=sorted(buy,key=lambda o:-o.quantity_mwh)[:10]
rows=[]
for o in best:
 rows.append({'actor':o.agent_id,'kind':r.participants[o.agent_id].kind,'hour':o.period,'delivery_day':str(o.delivery_day),'original_order_mwh':o.quantity_mwh,'own_net_forecast_mwh':r.planned_meter_hourly(o.agent_id,o.delivery_day,o.period),'order_price_yuan_per_mwh':o.price*1000,'actions_used':r.market.actions_used(o.agent_id)})
assert any(o.quantity_mwh>=100 for o in buy)
assert max(r.market._actions.values(),default=0)<=r.rules.max_monthly_actions
res={'engine_fingerprint':ENGINE_FINGERPRINT,'synthetic_zero_initial_user_contract_fixture':True,'scale':30,'subjects':len(r.roster),'physical_points':r.physical.step,'orders':len(orders),'trades':len(r.market.trades),'largest_buy_orders':rows,'max_actions':max(r.market._actions.values(),default=0),'elapsed_seconds':time.monotonic()-start,'not_complete_market_acceptance':True}
Path('output/npc-recovery').mkdir(parents=True,exist_ok=True)
Path('output/npc-recovery/large-enterprise-result.json').write_text(json.dumps(res,indent=2));print(json.dumps(res),flush=True)
