"""Isolated same-assessment-budget experiment, never a production policy option.

Only the baseline hour-selector RNG result is rotated with logical round.
Existing attendance, prices, quantities, maturities, quotas and physical inputs
are unchanged. The context is required during diagnostic restore/replay; an
experimental archive is not a supported default-policy room save.
"""
from collections import Counter, defaultdict
from contextlib import contextmanager
from datetime import date
from hashlib import sha256
import argparse
import inspect
import json
from pathlib import Path
import sys
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from arena import room as room_module
from arena.baseline_attention import round_at_point
from scripts import check_full_market as full

ORIGINAL_RNG = room_module._rng
ORIGINAL_ORDERS = room_module.TrainingRoom._legacy_ai_orders
SELECTOR = '((period + _rng(seat_id, self.trading_day, "hours").randrange(3)) % 3 != 0 or'


def selected_hours(actor, trading_day, logical_round, mode):
    if mode not in ('fixed', 'rotating') or logical_round not in (1, 2, 3):
        raise ValueError('unsupported diagnostic mode or round')
    offset = ORIGINAL_RNG(actor, trading_day, 'hours').randrange(3)
    if mode == 'rotating':
        offset = (offset + logical_round - 1) % 3
    return {h for h in range(24) if (h + offset) % 3 == 0}


def round_rng(logical_round):
    def make_rng(*parts):
        original = ORIGINAL_RNG(*parts)
        if len(parts) == 3 and isinstance(parts[1], date) and parts[2] == 'hours':
            def randrange(stop):
                if stop != 3:
                    raise AssertionError('hour selection contract changed')
                return (original.randrange(3) + logical_round - 1) % 3
            return SimpleNamespace(randrange=randrange)
        return original
    return make_rng


@contextmanager
def hour_selection(mode):
    if mode not in ('fixed', 'rotating'):
        raise ValueError('unsupported diagnostic hour selection')
    # Fail closed if the baseline selection contract changes under this harness.
    source = inspect.getsource(ORIGINAL_ORDERS)
    assert source.count(SELECTOR) == 1, 'baseline selector changed; review experiment'
    assert room_module._rng is ORIGINAL_RNG
    assert room_module.TrainingRoom._legacy_ai_orders is ORIGINAL_ORDERS
    def rotated(self, round_number, actor_ids=None):
        if round_number not in (1, 2, 3):
            raise ValueError('rotation experiment requires three logical rounds')
        with patch.object(room_module, '_rng', round_rng(round_number)):
            return ORIGINAL_ORDERS(self, round_number, actor_ids)
    if mode == 'fixed':
        yield
    else:
        with patch.object(room_module.TrainingRoom, '_legacy_ai_orders', rotated):
            yield


def attention_summary(records, mode):
    buckets = defaultdict(set)
    actor_days = defaultdict(set)
    for row in records:
        logical_round = round_at_point(row['point'])
        key = (row['trading_day'], row['seat_id'], logical_round)
        hour = row['observation']['period']
        assert hour not in buckets[key], 'duplicate hour assessment in a logical round'
        buckets[key].add(hour)
        actor_days[key[:2]].add(hour)
    for (day, actor, logical_round), hours in buckets.items():
        assert hours == selected_hours(actor, date.fromisoformat(day), logical_round, mode)
    assert len(buckets) == 3 * len(actor_days)
    return {'assessment_count': len(records), 'actor_days': len(actor_days),
            'round_assessment_counts': dict(Counter(len(v) for v in buckets.values())),
            'unique_hours_per_actor_day': dict(Counter(len(v) for v in actor_days.values())),
            'assessment_keys_sha256': full.joint.fixture.digest(sorted(buckets)),
            'scope': 'Equal assessment opportunities, not a promise of equal successful orders/actions.'}


def settled_metrics(room):
    by_kind = defaultdict(lambda: defaultdict(float))
    count = 0
    for actor, sequence in room.settlements.items():
        participant = room.participants.get(actor)
        if participant is None or not participant.claimable:
            continue
        for bill in sequence.iter_summaries():
            count += 1
            for field in ('actual_load_mwh', 'net_contract_mwh', 'under_contract_exposure_mwh',
                          'over_contract_exposure_mwh', 'total_yuan', 'recovery_charge_yuan',
                          'spot_only_yuan', 'contract_adjustment_yuan'):
                by_kind[participant.kind][field] += getattr(bill, field)
    return {'claimable_actor_daily_bill_count': count, 'by_kind': dict(by_kind),
            'scope': 'Settlement-policy gross exposure and bill sums grouped by claimable actor kind; not net system exposure, profit, welfare, or calibrated tariff.'}


def run_case(mode, seed=73, scenario='normal', days=7, resume=True, replay=True):
    metrics = {}
    original_daily = full.joint.daily_summary
    def capture(room, decisions):
        metrics.update(settled_metrics(room))
        return original_daily(room, decisions)
    with hour_selection(mode), patch.object(full.joint, 'daily_summary', capture):
        result = full.run_case(seed=seed, scenario=scenario, days=days, resume=resume, replay=replay)
    result['experiment'] = {'mode': mode, 'protocol': 'same-budget-hour-rotation-diagnostic-v1',
        'baseline_method_sha256': sha256(inspect.getsource(ORIGINAL_ORDERS).encode()).hexdigest(),
        'default_policy_modified': False,
        'archive_scope': 'Restore/replay under the same diagnostic context only; no archive exported.'}
    result['hour_attention'] = attention_summary(result['original_quote_decisions'], mode)
    result['settled_metrics'] = metrics
    result['summary'].update(experiment=result['experiment'], hour_attention=result['hour_attention'],
                             settled_metrics=metrics)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--mode', choices=('fixed', 'rotating'), required=True)
    parser.add_argument('--seed', type=int, default=73)
    parser.add_argument('--scenario', choices=('normal', 'cloudy', 'outage'), default='normal')
    parser.add_argument('--days', type=int, default=7)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    summary_path = args.output.with_name(args.output.stem+'-summary.json')
    if args.output.exists() or summary_path.exists():
        raise ValueError('Use new output paths; preserve existing evidence')
    source = full.joint.fixture.source_manifest(ROOT)
    result = run_case(args.mode, args.seed, args.scenario, args.days)
    assert source == full.joint.fixture.source_manifest(ROOT)
    result['source'] = source
    result['diagnostic_sha256'] = sha256(Path(__file__).read_bytes()).hexdigest()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    full.joint.fixture.write(args.output, result)
    full.joint.fixture.write(summary_path, result['summary'])
    print(json.dumps(result['summary']), flush=True)


if __name__ == '__main__':
    main()
