"""Fixed-seed exact score/choice and allocation benchmark, no room/actual oracle.

ABBA alternates reference/candidate order per repeat on one process and machine.
Measured shallow return-container bytes are cumulative, not peak RSS or total
allocation. tracemalloc peaks are a separate instrumented diagnostic.
"""
from dataclasses import asdict
from datetime import date
import argparse,json,platform,random,statistics,subprocess,sys,time,tracemalloc
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from arena import npc_utility as current
from tests.reference import utility_quarter_before_compact as reference
from arena.spot_rules import load_spot_rules_for_date


def observations(count):
    rng=random.Random(7325);result=[]
    for n in range(count):
        subject=rng.choice(('user','generator','exempt_generator'));sign=1 if subject=='user' else -1
        q=sign*rng.uniform(0,80);cp=rng.uniform(.08,.284)
        flat=n%3==0;contracts=tuple(q if flat else q*rng.uniform(.2,1.5) for _ in range(4))
        scenarios=[]
        for probability in (.2,.6,.2):
            meter=sign*rng.uniform(0,100);spot=rng.uniform(.08,.65)
            meters=tuple(meter if flat else (0. if i>=2 and n%4==0 else meter*rng.uniform(.2,1.5)) for i in range(4))
            scenarios.append(current.PriceLoadScenario(probability,meters,(spot,)*4))
        mode=(None,'cost_plus','fixed_price')[n%3] if subject=='user' else None
        result.append(current.HedgeObservation(rng.choice(('buy','sell')),subject,contracts,tuple(v*cp*1000 for v in contracts),tuple(scenarios),rng.uniform(.08,.284),rng.uniform(0,200),working_same_side_mwh=rng.uniform(0,30),risk_aversion=rng.uniform(0,3),fallback_reference_price=None if n%7==0 else .2,min_contract_price=.08,max_contract_price=.65,retail_mode=mode,retail_rate_yuan_per_mwh=260. if mode=='fixed_price' else 5. if mode else 0.))
    return result


def run(module,items):
    for n,obs in enumerate(items):
        module.choose_hedge(obs,RULES,actions_remaining=n%9)


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',type=Path,required=True);p.add_argument('--count',type=int,default=600);p.add_argument('--repeats',type=int,default=4);a=p.parse_args();items=observations(a.count)
    for n,obs in enumerate(items):
        for q in (0.,max(0.,obs.quantity_limit_mwh-obs.working_same_side_mwh)/2):
            assert asdict(current.score_hedge(obs,q,RULES))==asdict(reference.score_hedge(obs,q,RULES)),(n,q)
        assert asdict(current.choose_hedge(obs,RULES,actions_remaining=n%9))==asdict(reference.choose_hedge(obs,RULES,actions_remaining=n%9)),n
    timings=[]
    for repeat in range(a.repeats):
        for name,module in ([('reference',reference),('current',current),('current',current),('reference',reference)] if repeat%2==0 else [('current',current),('reference',reference),('reference',reference),('current',current)]):
            start=time.perf_counter();run(module,items);timings.append({'source':name,'seconds':time.perf_counter()-start})
    allocation={}
    for name,module in (('reference',reference),('current',current)):
        fn=module.volume_difference_point;stats={'calls':0,'full_rows':0,'return_container_bytes':0}
        def measured(*args,**kwargs):
            value=fn(*args,**kwargs);stats['calls']+=1;stats['full_rows']+=isinstance(value,dict);stats['return_container_bytes']+=sys.getsizeof(value);return value
        with patch.object(module,'volume_difference_point',measured):run(module,items)
        tracemalloc.start();run(module,items);_,peak=tracemalloc.get_traced_memory();tracemalloc.stop();stats['tracemalloc_peak_bytes']=peak;allocation[name]=stats
    medians={name:statistics.median(x['seconds'] for x in timings if x['source']==name) for name in ('reference','current')}
    report={'commit':subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip(),'uncommitted_engine_changes':subprocess.run(['git','diff','--quiet','HEAD','--','arena'],cwd=ROOT).returncode!=0,'platform':platform.platform(),'python':sys.version,'seed':7325,'count':a.count,'exact_score_comparisons':a.count*2,'exact_choice_comparisons':a.count,'timings':timings,'medians':medians,'ratio':medians['current']/medians['reference'],'allocation':allocation,'scope':__doc__}
    a.output.parent.mkdir(parents=True,exist_ok=True);a.output.write_text(json.dumps(report,indent=2));print(json.dumps(report))


RULES=load_spot_rules_for_date(date(2026,10,1))
if __name__=='__main__':main()
