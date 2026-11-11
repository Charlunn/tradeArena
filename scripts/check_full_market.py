"""Full-roster synthetic market diagnosis without changing policy or quotas.

An observed actor is not every registered participant. Common submitted slots
are not proof of simultaneous crossing liquidity. The pre-action book is a
bounded public snapshot. Every case preserves raw decisions for audit.
"""
import argparse
from collections import Counter, defaultdict
from dataclasses import asdict, replace
from datetime import date, timedelta
from hashlib import sha256
from pathlib import Path
import sys
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts import check_joint_market as joint
from arena.config import load_rules_for_date
from arena.room import TrainingRoom, token_hash
from arena.roster import make_roster


def build_full_case(seed=73, cap=.8, composition='full_default_1350',
                    start=date(2026, 11, 9), days=7, scenario='normal'):
    if composition != 'full_default_1350' or days < 3:
        raise ValueError('full_default_1350 and at least three days required')
    roster = make_roster()
    if len(roster) != 1350:
        raise ValueError('diagnostic requires the pinned default 1350 roster')
    room = TrainingRoom(replace(load_rules_for_date(start), initial_user_contract_ratio=cap),
        start, seed, token_hash('full-roster-synthetic-host'), token_hash('full-roster-synthetic-invite'),
        training_end_day=start+timedelta(days=days-1), roster_saved=[asdict(r) for r in roster],
        clock_options={'mode': 'manual'}, physical_options={'scenario': scenario,
            'npc_enabled': True, 'npc_production_plans': False,
            'npc_attention_protocol': 'staggered-baseline-v1'})
    room.room_id = joint.fixture.RID
    room.record_decisions = True
    return room


def acceptance_slots(records):
    """Report only accepted submits, and actual pre-submit public snapshots."""
    by_side = defaultdict(set)
    book_flags = Counter()
    for record in records:
        intent, outcome, observation = record['intent'], record['outcome'], record['observation']
        if intent['action'] != 'submit' or not outcome.get('accepted'):
            continue
        side = intent['side']
        by_side[side].add((observation['delivery_day'], observation['period']))
        opposite = [row for row in observation['public_book_top'] if row['side'] != side]
        if not opposite:
            book_flags['no_visible_opposite'] += 1
        else:
            best = min(row['price'] for row in opposite) if side == 'buy' else max(row['price'] for row in opposite)
            crosses = intent['price'] >= best if side == 'buy' else intent['price'] <= best
            book_flags['visible_crossing' if crosses else 'visible_non_crossing'] += 1
    hours = {side: sorted({hour for _, hour in by_side[side]}) for side in ('buy', 'sell')}
    return {'accepted_submit_count': sum(book_flags.values()),
        'delivery_hour_slots': {side: len(by_side[side]) for side in ('buy', 'sell')},
        'common_delivery_hour_slots': len(by_side['buy'] & by_side['sell']),
        'hours_by_side': hours, 'common_hours': sorted(set(hours['buy']) & set(hours['sell'])),
        'pre_submit_public_book': dict(book_flags)}


def summarize(result):
    by_day = defaultdict(list)
    for record in result['original_quote_decisions']:
        by_day[record['trading_day']].append(record)
    all_actors = {row['actor'] for row in result['opening_joint']}
    observed_union, submitted_union, filled_union = set(), set(), set()
    daily = []
    for day in result['daily']:
        records = by_day[day['day']]
        observed = {r['seat_id'] for r in records}
        submitted = {r['seat_id'] for r in records if r['intent']['action'] == 'submit' and r['outcome'].get('accepted')}
        filled = set(day['buyers']) | set(day['sellers'])
        observed_union |= observed
        submitted_union |= submitted
        filled_union |= filled
        slots = acceptance_slots(records)
        assert slots['accepted_submit_count'] == sum(day['orders_by_side'].values())
        daily.append({key: day[key] for key in ('day', 'eligible_trading_day', 'trades', 'traded_mwh',
            'orders_by_side', 'decision_count', 'requested_mwh', 'unserved_mwh', 'wait_flags_overlapping')} |
            {'observed_actors': len(observed), 'submitted_actors': len(submitted), 'filled_actors': len(filled),
             'filled_buyers': len(day['buyers']), 'filled_sellers': len(day['sellers']),
             'slots': slots})
    return {'seed': result['seed'], 'scenario': result['scenario'], 'roster_count': result['roster_count'],
        'wholesale_eligible_actors': len(all_actors), 'observed_actor_union': len(observed_union),
        'unobserved_wholesale_actor_count': len(all_actors - observed_union),
        'submitted_actor_union': len(submitted_union), 'filled_actor_union': len(filled_union),
        'active_trade_days': result['active_trade_days'], 'eligible_trade_days': result['eligible_trade_days'],
        'total_trades': result['total_trades'], 'total_traded_mwh': result['total_traded_mwh'],
        'requested_mwh': sum(row['requested_mwh'] for row in daily),
        'unserved_mwh': sum(row['unserved_mwh'] for row in daily),
        'max_monthly_actions': result['max_monthly_actions'], 'checks': result['checks'],
        'invariants': result['invariants'], 'physical_intervals': result['snapshot']['points'], 'daily': daily,
        'scope': 'Synthetic full roster with bounded daily attendance. Slot overlap is a union of accepted submissions, not simultaneous executable depth. Public snapshots contain at most ten orders per side. No liquidity or calibration guarantee.'}


def run_case(seed=73, scenario='normal', start=date(2026, 11, 9), days=7, resume=True, replay=True):
    settings = {}
    def builder(*args, **kwargs):
        room = build_full_case(*args, **kwargs)
        settings.update(roster_settings=room.roster_settings, physical_options=room.physical_options)
        return room
    with patch.object(joint, 'build_case', side_effect=builder):
        result = joint.run_case(seed=seed, cap=.8, composition='full_default_1350', start=start,
                                days=days, scenario=scenario, resume=resume, replay=replay)
    result['resolved_settings'] = settings
    result['summary'] = summarize(result)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--seed', type=int, default=73)
    parser.add_argument('--scenario', choices=('normal', 'cloudy', 'outage'), default='normal')
    parser.add_argument('--start', type=date.fromisoformat, default=date(2026, 11, 9))
    parser.add_argument('--days', type=int, default=7)
    args = parser.parse_args()
    summary_path = args.output.with_name(args.output.stem+'-summary.json')
    if args.output.exists() or summary_path.exists():
        raise ValueError('Use new outputs; preserve previous evidence')
    source = joint.fixture.source_manifest(ROOT)
    diagnostic = {name: sha256((ROOT/name).read_bytes()).hexdigest() for name in
        ('scripts/check_full_market.py', 'scripts/check_joint_market.py', 'scripts/check_multiday_market.py')}
    result = run_case(args.seed, args.scenario, args.start, args.days)
    assert source == joint.fixture.source_manifest(ROOT), 'economic source changed during run'
    assert diagnostic == {name: sha256((ROOT/name).read_bytes()).hexdigest() for name in diagnostic}
    result.update(source=source, diagnostic_sha256=diagnostic)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    joint.fixture.write(args.output, result)
    joint.fixture.write(summary_path, result['summary'])
    import json
    print(json.dumps(result['summary']), flush=True)


if __name__ == '__main__':
    main()
