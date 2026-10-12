"""Targeted causal verification; does not replace native UI acceptance."""
import sys,json,time,tempfile
from pathlib import Path
from datetime import date,timedelta
from dataclasses import replace
from collections import Counter
import argparse
parser=argparse.ArgumentParser(description='Bounded synthetic market policy and replay regression')
parser.add_argument('--root',type=Path,default=Path(__file__).resolve().parents[1])
args=parser.parse_args()
sys.path.insert(0,str(args.root.resolve()))
from arena.room import TrainingRoom
from arena.config import load_rules_for_date
from arena.agents import AdaptiveAgent,Observation,VisibleOrder
from arena.server import save_room,load_room
D=date(2026,10,12);rules=load_rules_for_date(D)
def obs(signal,book=()):return Observation(D,D+timedelta(days=2),12,0,700,(),signal,10,.08,.284,book=book,max_order_quantity_mwh=50)
assert AdaptiveAgent('sell',margin=0).decide(obs(.19004))[0].price==.1901
assert AdaptiveAgent('buy',margin=0).decide(obs(.19006))[0].price==.19
assert AdaptiveAgent('sell',margin=0).decide(obs(.65))[0].action=='wait'
assert AdaptiveAgent('buy',margin=0).decide(obs(.65))[0].price==.284
assert AdaptiveAgent('sell',margin=0).decide(obs(.205,(VisibleOrder(1,'sell',.2,1,True),)))[0].action=='cancel'
assert AdaptiveAgent('buy',margin=0).decide(obs(.195,(VisibleOrder(1,'buy',.2,1,True),)))[0].action=='cancel'
r=TrainingRoom(rules,D,13,'h','i');r.start();r.ai_round()
orders=list(r.market.orders.values());days={o.delivery_day for o in orders}
assert days=={D+timedelta(days=i) for i in range(2,20)},days
assert all(.08<=o.price<=.284 for o in orders)
assert max(r.market.actions_used(k) for k in r.seats)<=8
assert sum(sum(x['unserved_mw'].values())*.25 for x in list(r.physical.rows)[:4])<1e-6
first={'orders':len(orders),'days':len(days),'volume_max':max(o.quantity_mwh for o in orders),'prices_min':min(o.price for o in orders),'prices_max':max(o.price for o in orders),'noon_reference':r._public_hour_price_reference(12),'noon_prices':[o.price for o in orders if o.period==12][:20]}
while r.current_point<60:r.advance_tick()
before=(len(r.market.events),r.ai_rounds_today)
for _ in range(4):r.advance_tick()
assert before==(len(r.market.events),r.ai_rounds_today)
while r.trading_day==D:r.advance_tick()
assert not r.ai_ordered
r.ai_round();assert r.ai_ordered
with tempfile.TemporaryDirectory() as tmp:
 save_room('rc6verify001',r,directory=Path(tmp));rr=load_room('rc6verify001',directory=Path(tmp))
 assert rr.rules==r.rules
 assert rr.market.events==r.market.events
 assert rr.physical.step==r.physical.step
 assert rr.generation_snapshot==r.generation_snapshot
 assert rr.production['load_cement_002'].profile==r.production['load_cement_002'].profile
 assert rr.physical.batteries==r.physical.batteries
print(json.dumps({'status':'PASS','checks':['opportunity_cost','stale_quote_cancel','all_month_maturities','action_budget','no_cold_start_shortage','cutoff','next_day_redecision','replay_no_double_scale'],'first_round':first},ensure_ascii=False),flush=True)
