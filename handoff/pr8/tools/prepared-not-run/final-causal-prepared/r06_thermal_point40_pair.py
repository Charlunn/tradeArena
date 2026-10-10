"""Independent arithmetic from actual member records; no arena imports."""
import argparse
import hashlib
import json
from pathlib import Path

_p=argparse.ArgumentParser()
_p.add_argument('--case-a',required=True,type=Path);_p.add_argument('--case-b',required=True,type=Path);_p.add_argument('--output',required=True,type=Path)
_args=_p.parse_args()
CASES=Path('/')
DIRS=(_args.case_a.resolve(),_args.case_b.resolve())
OUTPUT=_args.output.resolve()



def main():
    if OUTPUT.exists():
        raise SystemExit('Refusing overwrite')
    data, hashes, checks = [], {}, []
    for directory in DIRS:
        pair = []
        for name in ('pretrade-2026-10-31-gen-actual-world.json', 'after41-gen-1440-actual-world.json'):
            file = CASES / directory / name
            raw = file.read_bytes()
            hashes[str(file)] = hashlib.sha256(raw).hexdigest()
            pair.append(json.loads(raw))
        data.append(pair)
    def check(name, valid, **detail):
        checks.append({'name': name, 'passed': bool(valid), **detail})
    a0, a1 = data[0]
    b0, b1 = data[1]
    check('before_effect_entire_member_ledger_equal', a0['own']['ledger'] == b0['own']['ledger'])
    for label, before, after in (('normal', a0, a1), ('outage', b0, b1)):
        check(label + '_ledger_prefix_preserved', before['own']['ledger'] == after['own']['ledger'][:40])
        row = after['own']['ledger'][-1]
        check(label + '_actual_interval40', row['step'] == 40 and row['point'] == 40)
        expected_spot = (row['meter_mwh'] - row['contract_mwh']) * row['price_yuan_per_mwh']
        check(label + '_spot_cash_quantity_difference', abs(expected_spot - row['spot_cash_yuan']) < 1e-8,
              expected=expected_spot, actual=row['spot_cash_yuan'])
        expected_contract = row['contract_mwh'] * row['contract_price_yuan_per_kwh'] * 1000
        check(label + '_contract_cash_unit_conversion', abs(expected_contract - row['contract_cash_yuan']) < 1e-8,
              expected=expected_contract, actual=row['contract_cash_yuan'])
        expected_physical = row['meter_mwh'] * row['price_yuan_per_mwh']
        check(label + '_physical_cash', abs(expected_physical - row['physical_cash_yuan']) < 1e-8)
        expected_original = expected_spot + expected_contract + row['recovery_charge_yuan']
        check(label + '_original_cash_components', abs(expected_original - row['original_cash_yuan']) < 1e-8)
        expected_cash = expected_original + row['settlement_adjustment_yuan']
        check(label + '_final_cash_components', abs(expected_cash - row['cash_yuan']) < 1e-8)
    a, b = a1['own']['ledger'][-1], b1['own']['ledger'][-1]
    check('outage_actual_meter_zero_normal_nonzero', b['meter_mwh'] == 0 and a['meter_mwh'] < 0,
          normal_meter=a['meter_mwh'], outage_meter=b['meter_mwh'])
    check('financial_contract_not_manufactured_energy', b['contract_mwh'] < 0 and b['meter_mwh'] == 0,
          contract_mwh=b['contract_mwh'], meter_mwh=b['meter_mwh'])
    check('outage_reaches_cash', a['cash_yuan'] != b['cash_yuan'],
          normal_cash=a['cash_yuan'], outage_cash=b['cash_yuan'])
    report = {'source_sha': '26037abbdabb7dd382d6bc7398325ec2042b9bbb',
              'scope': 'single realised interval40 and prefix; prices/meters observed; recovery and adjustment are observed zero inputs here, not independent nonzero or month settlement proof',
              'input_sha256': hashes, 'checks': checks,
              'status': 'CONSISTENT' if all(item['passed'] for item in checks) else 'FAIL'}
    OUTPUT.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({'status': report['status'], 'checks': len(checks),
                      'errors': sum(not item['passed'] for item in checks), 'output': str(OUTPUT)}))
    return int(report['status'] != 'CONSISTENT')


if __name__ == '__main__':
    raise SystemExit(main())
