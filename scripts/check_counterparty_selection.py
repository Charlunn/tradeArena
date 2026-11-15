"""Isolated public-counterparty hour screening, not a default policy.

24 private policy assessments per actor/day, PLUS 72 public slot screens.
No reservation/forecast is computed for unselected hours. Top-ten opposite
quotes are a coverage signal, never proof of economically executable liquidity.
"""
import argparse
from collections import Counter, defaultdict
from contextlib import contextmanager
from datetime import date
from hashlib import sha256
import inspect
import json
import linecache
from pathlib import Path
import sys
import textwrap
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts import check_market_outcomes as outcomes
hour = outcomes.hour
room_module = hour.room_module
ORIGINAL = hour.ORIGINAL_ORDERS
PIN = 'f4bcd0a3bd9dadb22452cbaea732e27defe3e6bacf01d66c2c929d7b745e8c81'


def rank_groups(slots, fallback):
    if len(slots) != 24 or [x['period'] for x in slots] != list(range(24)) or fallback not in (0, 1, 2):
        raise ValueError('need exactly 24 ordered public slots and a valid fallback')
    scores = [sum(bool(s['has_nonself_opposite']) for s in slots if (s['period'] + group) % 3 == 0) for group in range(3)]
    # Cyclic tie priority starts with the original rotating group.
    group = max(((fallback + i) % 3 for i in range(3)), key=lambda g: scores[g])
    return group, scores


def screen(room, active, eligible_days, logical_round):
    if logical_round not in (1, 2, 3) or room.rules.periods_per_day != 24:
        raise ValueError('requires three rounds and 24 hours')
    result = {}
    # All actors in this attendance batch see the same pre-batch book state.
    for actor in sorted(active):
        previous = [key for key in room.ai_ordered if key[0] == actor and key[3] == logical_round]
        if previous:
            if len(previous) != 8:
                raise ValueError('partial attendance cannot be safely reselected')
            continue  # Already completed: no extra screening or policy evaluation.
        row = room.participants[actor]
        slots = []
        for period in range(24):
            offset = hour.ORIGINAL_RNG(room.seed, actor, period, 'maturity').randrange(len(eligible_days))
            day = eligible_days[(offset + logical_round - 1) % len(eligible_days)]
            side = ('sell' if 18 <= period <= 22 else 'buy') if row.kind == 'vpp' else row.side
            opposite = 'sell' if side == 'buy' else 'buy'
            orders = [o for o in room.market.orders_for(day, period)
                      if o.status == 'open' and o.market_type == 'continuous'
                      and o.delivery_day == day and o.period == period and o.side == opposite]
            orders.sort(key=lambda o: ((o.price if opposite == 'sell' else -o.price), o.id))
            top = [{'id': o.id, 'price': o.price, 'remaining_mwh': o.remaining_mwh,
                    'own': o.agent_id == actor} for o in orders[:10]]
            slots.append({'period': period, 'delivery_day': day.isoformat(), 'side': side,
                          'opposite_top10': top,
                          'has_nonself_opposite': any(not o['own'] and o['remaining_mwh'] > 0 for o in top)})
        fallback = (hour.ORIGINAL_RNG(actor, room.trading_day, 'hours').randrange(3) + logical_round - 1) % 3
        group, scores = rank_groups(slots, fallback)
        result[actor] = {'protocol': 'public-counterparty-screen-v1', 'logical_round': logical_round,
            'point': room.current_point, 'market_event_index': len(room.market.events),
            'public_slot_screens': 24, 'public_returned_order_rows': sum(len(s['opposite_top10']) for s in slots),
            'freeze_boundary': 'entire attendance batch before first private evaluation/action', 'private_assessment_slots': 8,
            'fallback_group': fallback, 'selected_group': group, 'group_scores': scores,
            'selected_hours': [h for h in range(24) if (h + group) % 3 == 0], 'slots': slots}
    return result


def candidate_method():
    source = inspect.getsource(ORIGINAL)
    if sha256(source.encode()).hexdigest() != PIN:
        raise AssertionError('baseline changed; review selector')
    source = textwrap.dedent(source)
    marker = '    for period in range(self.rules.periods_per_day):'
    assert source.count(marker) == 1
    source = source.replace(marker, '    selection = _counterparty_screen(self, active, eligible_days, round_number)\n' + marker)
    assert source.count(hour.SELECTOR) == 1
    source = source.replace(hour.SELECTOR, '(seat_id not in selection or period not in selection[seat_id]["selected_hours"] or')
    marker = '            for intent in policy.decide(obs):'
    assert source.count(marker) == 1
    source = source.replace(marker, '            evidence["counterparty_selection"] = selection[seat_id]\n' + marker)
    filename = '<isolated-counterparty-screen-v1>'
    linecache.cache[filename] = (len(source), None, source.splitlines(True), filename)
    scope = {}
    exec(compile(source, filename, 'exec'), room_module.__dict__, scope)
    return scope['_legacy_ai_orders'], source


@contextmanager
def selection_context(mode):
    if mode != 'counterparty':
        raise ValueError('candidate context requires counterparty mode')
    if room_module.TrainingRoom._legacy_ai_orders is not ORIGINAL:
        raise AssertionError('another policy patch is already active')
    method, _ = candidate_method()
    with patch.object(room_module, '_counterparty_screen', screen, create=True), patch.object(room_module.TrainingRoom, '_legacy_ai_orders', method):
        yield


def attention_summary(records, mode):
    if mode != 'counterparty':
        raise ValueError('wrong mode for candidate summary')
    buckets = defaultdict(list)
    days = defaultdict(set)
    selections = {}
    for r in records:
        key = (r['trading_day'], r['seat_id'], hour.round_at_point(r['point']))
        e = r['observation']['counterparty_selection']
        if key in selections and selections[key] != e:
            raise AssertionError('selection changed within attendance batch')
        selections[key] = e
        buckets[key].append(r['observation']['period'])
        days[key[:2]].add(r['observation']['period'])
        if e['market_event_index'] > r['market_event_index'] or e['point'] != r['point'] or e['logical_round'] != key[2]:
            raise AssertionError('selection uses wrong point or future book')
    for key, periods in buckets.items():
        e = selections[key]
        for slot in e['slots']:
            top = slot['opposite_top10']
            if len(top) > 10 or slot['has_nonself_opposite'] != any(not o['own'] and o['remaining_mwh'] > 0 for o in top):
                raise AssertionError('public presence flag does not reconcile')
        if e['public_slot_screens'] != 24 or e['public_returned_order_rows'] != sum(len(s['opposite_top10']) for s in e['slots']):
            raise AssertionError('public screening budget does not reconcile')
        group, scores = rank_groups(e['slots'], e['fallback_group'])
        fallback = (hour.ORIGINAL_RNG(key[1], date.fromisoformat(key[0]), 'hours').randrange(3) + key[2]-1) % 3
        if fallback != e['fallback_group'] or group != e['selected_group'] or scores != e['group_scores']:
            raise AssertionError('selection rank does not reconcile')
        if len(periods) != 8 or set(periods) != set(e['selected_hours']) or set(periods) != {h for h in range(24) if (h+group)%3 == 0}:
            raise AssertionError('private assessment budget/selection mismatch')
    if len(buckets) != 3*len(days):
        raise AssertionError('incomplete logical rounds')
    return {'assessment_count': len(records), 'actor_days': len(days),
        'round_assessment_counts': dict(Counter(map(len, buckets.values()))),
        'unique_hours_per_actor_day': dict(Counter(map(len, days.values()))),
        'additional_public_slot_screens': 24*len(buckets),
        'additional_public_returned_order_rows': sum(e['public_returned_order_rows'] for e in selections.values()),
        'selected_nonfallback_groups': sum(e['selected_group'] != e['fallback_group'] for e in selections.values()),
        'selection_evidence_sha256': hour.full.joint.fixture.digest([(k, selections[k]) for k in sorted(selections)]),
        'scope': '24 private assessments plus 72 extra public slot screens per actor/day; unequal public information budget. Counterparty presence is not executable liquidity. Hours may repeat across rounds.'}


def run_case(mode='counterparty', seed=42, scenario='normal', days=7, resume=True, replay=True):
    if mode == 'rotating':
        result = outcomes.run_case(mode, seed, scenario, days, resume, replay)
        result['hour_attention'].update(additional_public_slot_screens=0, additional_public_returned_order_rows=0)
    elif mode == 'counterparty':
        with patch.object(hour, 'hour_selection', selection_context), patch.object(hour, 'attention_summary', attention_summary):
            result = outcomes.run_case(mode, seed, scenario, days, resume, replay)
    else:
        raise ValueError('unsupported selector mode')
    result['experiment'].update(protocol='public-counterparty-screen-v1', mode=mode,
        default_policy_modified=False, vpp_risk_cap_enabled=False,
        boundary='Original uncapped baseline quantity policy; only selected hours differ. No future data or teacher. Additional public information budget is disclosed separately.')
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--mode', choices=('rotating', 'counterparty'), default='counterparty')
    p.add_argument('--seed', type=int, default=42)
    p.add_argument('--scenario', choices=('normal','cloudy','outage'), default='normal')
    p.add_argument('--days', type=int, default=7)
    p.add_argument('--output', type=Path, required=True)
    a = p.parse_args()
    summary = a.output.with_name(a.output.stem+'-summary.json')
    if a.output.exists() or summary.exists():
        raise FileExistsError('preserve existing outputs')
    before = hour.full.joint.fixture.source_manifest(ROOT)
    paths = ('scripts/check_counterparty_selection.py', 'scripts/check_market_outcomes.py',
             'scripts/summarize_order_outcomes.py', 'scripts/check_hour_rotation.py',
             'scripts/check_full_market.py', 'scripts/check_joint_market.py',
             'scripts/check_multiday_market.py')
    hashes = {p: sha256((ROOT / p).read_bytes()).hexdigest() for p in paths}
    _, generated = candidate_method()
    result = run_case(a.mode, a.seed, a.scenario, a.days)
    assert before == hour.full.joint.fixture.source_manifest(ROOT)
    assert hashes == {p: sha256((ROOT / p).read_bytes()).hexdigest() for p in paths}, 'diagnostic source changed during run'
    result.update(source=before, diagnostic_sha256=hashes, candidate_method=generated)
    a.output.parent.mkdir(parents=True, exist_ok=True)
    hour.full.joint.fixture.write(a.output, result)
    hour.full.joint.fixture.write(summary, result['summary'])
    print(json.dumps({k: result['summary'][k] for k in ('seed','scenario','total_trades','total_traded_mwh','checks','hour_attention')}), flush=True)


if __name__ == '__main__':
    main()
