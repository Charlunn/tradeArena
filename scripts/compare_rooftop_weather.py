"""Check intentional model changes against accepted source, not equal bills."""
import argparse
import json
from pathlib import Path


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('baseline',type=Path);p.add_argument('current',type=Path)
    p.add_argument('--output',type=Path,required=True);a=p.parse_args()
    before=json.loads(a.baseline.read_text());after=json.loads(a.current.read_text())
    assert len(before['cases'])==len(after['cases'])==2
    cases=[]
    for old,new in zip(before['cases'],after['cases']):
        for key in ('solar_resource','seed','actor','delivery_day','hour','own_gross_schedule_mwh',
                    'own_initial_contract_mwh','own_initial_contract_yuan','issued_weather_points'):
            assert old[key]==new[key], 'uncontrolled input: '+key
        for case in (old,new):
            assert all(case[key] for key in ('exact_replay','energy_and_cash_balance','contract_did_not_mutate_physics'))
        cases.append({'solar_resource':new['solar_resource'],
            'old_new_net_forecast_mwh':[old['net_forecast_mwh'],new['net_forecast_mwh']],
            'old_new_hedge_quantity_mwh':[old['proposal']['quantity_mwh'],new['proposal']['quantity_mwh']],
            'old_new_delivery_grid_mwh':[old['delivery_grid_meter_mwh'],new['delivery_grid_meter_mwh']],
            'old_new_bill_yuan':[old['daily_bill_yuan'],new['daily_bill_yuan']]})
    assert before['cases'][0]['net_forecast_mwh']==before['cases'][1]['net_forecast_mwh']
    assert after['cases'][0]['net_forecast_mwh']>after['cases'][1]['net_forecast_mwh']
    assert after['cases'][0]['proposal']['quantity_mwh']>after['cases'][1]['proposal']['quantity_mwh']
    report={'baseline_commit':before['source_commit'],'current_commit':after['source_commit'],
        'baseline_engine_fingerprint':before['engine_fingerprint'],
        'current_engine_fingerprint':after['engine_fingerprint'],
        'matched_inputs_and_conservation_pass':True,'cases':cases,
        'scope':'Intentional onsite-weather model change; bills/physical output need not equal old model. '
                'Each version independently preserves exact replay and conservation. Standing offer is '
                'test liquidity, not market price discovery; no universal price direction asserted.'}
    with a.output.open('x') as f:json.dump(report,f,indent=2)


if __name__=='__main__':main()
