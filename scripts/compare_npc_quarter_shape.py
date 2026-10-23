"""Check identical input/physics, changed known shape and meaningful decisions."""
import argparse
import json
from math import fsum
from pathlib import Path


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('reference',type=Path);p.add_argument('current',type=Path);p.add_argument('--output',type=Path,required=True);a=p.parse_args()
    old,new=(json.loads(f.read_text(encoding='utf-8')) for f in (a.reference,a.current));cases=[]
    assert len(old['cases'])==len(new['cases'])==2
    for before,after in zip(old['cases'],new['cases']):
        for key in ('seed','actor','day','hour','issued_step','hour_plan_mwh','known_own_availability_mwh','opening_contract','standing_bid','actual_meter_mwh','steps'):
            assert before[key]==after[key],key
        b,n=before['observation'],after['observation']
        for key in b:
            if key!='scenarios':assert b[key]==n[key],key
        for x,y in zip(b['scenarios'],n['scenarios']):
            assert x['probability']==y['probability'] and x['prices_yuan_per_kwh']==y['prices_yuan_per_kwh']
            assert abs(fsum(x['meters_mwh'])-fsum(y['meters_mwh']))<1e-10
            assert len(set(x['meters_mwh']))==1
        central=n['scenarios'][1]['meters_mwh'];available=after['known_own_availability_mwh']
        for meter,known in zip(central,available):
            assert abs(meter-known)<.000051
            if known==0:assert meter==0
        assert after['proposal']['quantity_mwh']<before['proposal']['quantity_mwh']/2
        for case in (before,after):assert case['exact_replay'] and case['energy_cash_contract_balance']
        assert after['choice']['objective_yuan'] < after['flat_quantity_scored_on_current_observation']['objective_yuan']
        cases.append({'hour':after['hour'],'hour_plan_mwh':after['hour_plan_mwh'],'old_flat':b['scenarios'][1]['meters_mwh'],'new_shape':central,
            'old_quantity_mwh':before['proposal']['quantity_mwh'],'new_quantity_mwh':after['proposal']['quantity_mwh'],
            'old_hypothetical_objective_yuan':before['choice']['objective_yuan'],'new_hypothetical_objective_yuan':after['choice']['objective_yuan'],
            'old_quantity_on_new_observation_objective_yuan':after['flat_quantity_scored_on_current_observation']['objective_yuan'],
            'old_actual_bill_yuan':before['actual_day_bill_yuan'],'new_actual_bill_yuan':after['actual_day_bill_yuan'],
            'same_physical_meters':True,'each_source_exact_replay':True})
    result={'reference_source':old['source_commit'],'current_source':new['source_commit'],'reference_uncommitted':old['uncommitted_engine_changes'],'current_uncommitted':new['uncommitted_engine_changes'],'reference_fingerprint':old['engine_fingerprint'],'current_fingerprint':new['engine_fingerprint'],'cases':cases,
        'interpretation':'Same hourly total and actual physics. Changed feasible hourly hedge because settlement applies separately to 15-minute intervals. No future actuals in the observation. No guaranteed profit claim.'}
    a.output.parent.mkdir(parents=True,exist_ok=True);a.output.write_text(json.dumps(result,indent=2),encoding='utf-8');print(json.dumps(result))


if __name__=='__main__':main()
