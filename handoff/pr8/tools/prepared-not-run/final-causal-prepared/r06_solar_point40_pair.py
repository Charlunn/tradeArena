"""Bounded cross-scenario observed-input audit; no arena imports."""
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
    data, hashes = [], {}
    for directory in DIRS:
        pair = []
        for name in ('pretrade-2026-10-31-gen-actual-world.json', 'after41-gen-1440-actual-world.json'):
            file = CASES / directory / name
            raw = file.read_bytes()
            hashes[str(file)] = hashlib.sha256(raw).hexdigest()
            pair.append(json.loads(raw))
        data.append(pair)
    checks = []
    def check(name, valid, **detail):
        checks.append({'name': name, 'passed': bool(valid), **detail})
    a0, a1 = data[0]
    b0, b1 = data[1]
    check('before_effect_entire_member_ledger_equal', a0['own']['ledger'] == b0['own']['ledger'])
    for label, before, after in (('normal', a0, a1), ('cloudy', b0, b1)):
        check(label + '_ledger_prefix_preserved', before['own']['ledger'] == after['own']['ledger'][:40])
        check(label + '_issued_actual_41', after['forecast']['issued_step'] == 41)
        row = after['own']['ledger'][-1]
        check(label + '_actual_interval40', row['step'] == 40 and row['point'] == 40)
        expected = row['meter_mwh'] * row['price_yuan_per_mwh']
        check(label + '_physical_cash_observed_meter_price', abs(expected - row['physical_cash_yuan']) < 1e-8,
              expected=expected, actual=row['physical_cash_yuan'])
        spot = (row['meter_mwh'] - row['contract_mwh']) * row['price_yuan_per_mwh']
        check(label + '_spot_cash_observed_inputs', abs(spot - row['spot_cash_yuan']) < 1e-8,
              expected=spot, actual=row['spot_cash_yuan'])
    a, b = a1['own']['ledger'][-1], b1['own']['ledger'][-1]
    # Scenario's source-defined synthetic rule is 25% solar supply, not a calibrated
    # real-weather model. Verify independently from two actual meter records.
    check('synthetic_cloudy_supply_quarter', abs(b['meter_mwh'] - .25 * a['meter_mwh']) < 1e-10,
          normal_meter=a['meter_mwh'], cloudy_meter=b['meter_mwh'])
    check('synthetic_supply_reaches_physical_cash', a['physical_cash_yuan'] != b['physical_cash_yuan'])
    report = {'source_sha': '26037abbdabb7dd382d6bc7398325ec2042b9bbb',
              'scope': 'single realised interval40 and prefix only; meter/price observed inputs; not terminal/month settlement or whole PR8 acceptance',
              'input_sha256': hashes, 'checks': checks,
              'status': 'CONSISTENT' if all(item['passed'] for item in checks) else 'FAIL'}
    OUTPUT.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({'status': report['status'], 'checks': len(checks),
                      'errors': sum(not item['passed'] for item in checks), 'output': str(OUTPUT)}))
    return int(report['status'] != 'CONSISTENT')


if __name__ == '__main__':
    raise SystemExit(main())
