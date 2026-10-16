"""Exact decision equivalence for the observed repeated-quarter scoring hot path."""
import sys,random,time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from datetime import date
from dataclasses import asdict,replace
from arena.npc_utility import HedgeObservation,PriceLoadScenario,choose_hedge,score_hedge
from arena.spot_rules import load_spot_rules_for_date
from tests.reference.utility_before_optimization import choose_hedge as old_choose,score_hedge as old_score
rules=load_spot_rules_for_date(date(2026,10,1));rng=random.Random(7319);observations=[]
for n in range(600):
 side=rng.choice(['buy','sell']);subject=rng.choice(['user','generator','exempt_generator']);direction=1 if subject=='user' else -1
 contract=direction*rng.uniform(0,80);price=rng.uniform(.08,.284);value=contract*price*1000
 repeated=n%2==0
 contracts=tuple(contract if repeated else contract*rng.uniform(.2,1.5) for _ in range(4));values=tuple(q*price*1000 for q in contracts)
 scenarios=[]
 for probability in [.2,.5,.3]:
  meter=direction*rng.uniform(0,100);spot=rng.uniform(.08,.65)
  scenarios.append(PriceLoadScenario(probability,tuple(meter if repeated else meter*rng.uniform(.2,1.5) for _ in range(4)),tuple(spot if repeated else rng.uniform(.08,.65) for _ in range(4))))
 obs=HedgeObservation(side,subject,contracts,values,tuple(scenarios),price,rng.uniform(0,200),working_same_side_mwh=rng.uniform(0,30),risk_aversion=rng.uniform(0,3),fallback_reference_price=None if n%3==0 else .2,min_contract_price=.08,max_contract_price=.65)
 observations.append(obs)
 for q in [0,max(0,obs.quantity_limit_mwh-obs.working_same_side_mwh)/2]:assert asdict(score_hedge(obs,q,rules))==asdict(old_score(obs,q,rules))
 assert asdict(choose_hedge(obs,rules,actions_remaining=n%9))==asdict(old_choose(obs,rules,actions_remaining=n%9))
for fn in [choose_hedge,old_choose]:
 for obs in [replace(observations[0],quote_price=float('nan')),replace(observations[0],risk_aversion=-1)]:
  try:fn(obs,rules,actions_remaining=2)
  except ValueError:pass
  else:raise AssertionError('invalid observation accepted')
timings={}
for label,fn in [('original',old_choose),('optimized',choose_hedge)]:
 start=time.perf_counter()
 for obs in observations:fn(obs,rules,actions_remaining=8)
 timings[label]=time.perf_counter()-start
print({'passed':True,'observations':len(observations),'exact_scores_and_choices':True,'seconds':timings})
