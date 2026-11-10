"""Reproducible seven-subject, five-day paired physical/market evidence.

Synthetic reconstruction acceptance, not restoration of an unavailable commit,
calibration, a liquidity guarantee, a formal bill, or a performance benchmark.
Use --source for frozen 65, current unmarked control, and current opt-in source.
Every case runs in its own process. Use --resume, --no-observer, and --replay
for the independent continuation, observer-neutrality, and replay checks.
"""
import argparse
from collections import Counter
from collections.abc import Mapping
from contextlib import ExitStack, contextmanager
from dataclasses import asdict, is_dataclass, replace
from datetime import date, datetime, timedelta
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import time
from unittest.mock import patch
from uuid import UUID

ROOT = Path(__file__).resolve().parents[1]
RID = 'multiday0001'


def plain(value):
    if is_dataclass(value):
        return plain(asdict(value))
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, Mapping):
        if all(isinstance(k, str) for k in value):
            return {k: plain(v) for k, v in value.items()}
        return sorted([[plain(k), plain(v)] for k, v in value.items()], key=lambda x: json.dumps(x[0], sort_keys=True))
    if isinstance(value, (tuple, list, set, frozenset)):
        rows = [plain(v) for v in value]
        return sorted(rows, key=lambda x: json.dumps(x, sort_keys=True)) if isinstance(value, (set, frozenset)) else rows
    return value


def digest(rows):
    h = hashlib.sha256()
    for row in rows:
        h.update(json.dumps(plain(row), sort_keys=True, separators=(',', ':'), allow_nan=False).encode())
        h.update(b'\n')
    return h.hexdigest()


def write(path, value):
    path.write_text(json.dumps(plain(value), ensure_ascii=False, indent=2, allow_nan=False), encoding='utf-8')


def source_manifest(source):
    files = {str(p.relative_to(source)): hashlib.sha256(p.read_bytes()).hexdigest()
             for folder in ('arena', 'config', 'rules') for p in sorted((source / folder).rglob('*'))
             if p.is_file() and p.suffix in ('.py', '.json')}
    return {'files': files, 'sha256': digest([files])}


def configure(source):
    sys.path.insert(0, str(source))
    global TrainingRoom, token_hash, load_rules_for_date, make_roster, server, Management, DecisionStore, public_beliefs
    from arena.room import TrainingRoom, token_hash
    from arena.config import load_rules_for_date
    from arena.roster import make_roster
    from arena import server
    from arena.management import Management
    from arena.decision_data import DecisionStore
    from arena.npc_beliefs import public_beliefs


def make_room(args):
    original = {p.id: p for p in make_roster()}
    roster = [original['gen_' + kind + '_001'] for kind in ('solar', 'wind', 'hydro', 'thermal')]
    direct = replace(original['load_cement_002'], kind='industrial', side='buy', retailer_id=None, claimable=True)
    client = replace(original['load_food_processing_010'], kind='retail_customer', side='none', retailer_id='vpp_001', claimable=False)
    roster += [direct, client, replace(original['vpp_001'], client_ids=(client.id,))]
    opts = {'scenario': args.scenario, 'npc_enabled': True, 'npc_production_plans': False}
    if args.policy == 'enterprise':
        opts.update(npc_policy='enterprise-reconstruction-v1', npc_arrivals=True)
        if args.protocol == 'candidate':
            opts['npc_execution_protocol'] = 'visible-book-v1'
    elif args.protocol == 'candidate':
        opts['npc_attention_protocol'] = 'staggered-baseline-v1'
    r = TrainingRoom(load_rules_for_date(args.start), args.start, args.seed,
                     token_hash('synthetic-host'), token_hash('synthetic-invite'),
                     training_end_day=args.start + timedelta(days=args.days - 1),
                     roster_saved=[asdict(p) for p in roster],
                     roster_settings={'generation_scale': 1, 'industry_base_load_factor': .07},
                     clock_options={'mode': 'manual'}, physical_options=opts)
    r.room_id = RID
    r.record_decisions = True
    return r


@contextmanager
def deterministic_audit():
    counter = [0]
    def next_id():
        counter[0] += 1
        return UUID(int=420000000 + counter[0])
    with patch('arena.decision_data.uuid4', side_effect=next_id), patch('arena.decision_data.utc_now', return_value='2026-11-08T00:00:00.000+00:00'):
        yield counter


@contextmanager
def observer(enabled, decisions, calls):
    """Capture actual calls only. No replacement decisions or teacher trades."""
    if not enabled:
        yield
        return
    from arena import npc_controller, npc_arrival_adapter
    original = npc_controller._declaration
    def declaration(room, actor_id, day, hour, profile, remaining, **kw):
        # Existing caller always supplies assessment in real plan/revision paths.
        assessment = kw.get('assessment')
        result = original(room, actor_id, day, hour, profile, remaining, **kw)
        if not room.record_decisions:  # Replay must not manufacture new observed decisions.
            return result
        decisions.append(plain({'step': room.physical.step, 'trading_day': room.trading_day,
                                'actor': actor_id, 'delivery_day': day, 'hour': hour,
                                'profile': profile, 'actions_remaining': remaining,
                                'replacing': kw.get('replacing', False),
                                'assessment': assessment, 'proposal': result}))
        return result
    def guarded(name, original_call):
        def call(room, *a, **kw):
            calls[name] += 1
            with ExitStack() as guards:
                for attr in ('_rng', 'propose'):
                    guards.enter_context(patch.object(room.physical, attr, side_effect=AssertionError('policy requested future physical outcome')))
                for model in room.production.values():
                    actual = model.actual_breakdown
                    def visible(day, *a, _actual=actual, **kw):
                        assert day < room.trading_day, 'policy requested full current/future actual production'
                        return _actual(day, *a, **kw)
                    guards.enter_context(patch.object(model, 'actual_breakdown', side_effect=visible))
                return original_call(room, *a, **kw)
        return call
    visible_call = getattr(npc_controller, '_visible_execution', None)
    def visible_execution(room, actor_id, day, hour, own, observation, remaining):
        result = visible_call(room, actor_id, day, hour, own, observation, remaining)
        if room.record_decisions:
            from arena.agents import visible_book
            decisions.append(plain({'kind': 'visible_execution', 'step': room.physical.step,
                'trading_day': room.trading_day, 'actor': actor_id, 'delivery_day': day, 'hour': hour,
                'observation': observation, 'visible_book': visible_book(room.market, actor_id, day, hour),
                'own_order_ids': [o.id for o in own], 'actions_remaining': remaining, 'result': result}))
        return result
    with ExitStack() as stack:
        stack.enter_context(patch.object(npc_controller, '_declaration', side_effect=declaration))
        if visible_call is not None:
            stack.enter_context(patch.object(npc_controller, '_visible_execution', side_effect=visible_execution))
        for name in ('prepare_factory_plan', 'assess_delivery_plan', '_revise_plan'):
            stack.enter_context(patch.object(npc_arrival_adapter, name, side_effect=guarded(name, getattr(npc_arrival_adapter, name))))
        yield


def full_snapshot(r, data):
    parts = {}
    def add(name, rows):
        parts[name] = digest(rows)
    add('configuration', [r.rules, r.spot_rules, r.roster, r.roster_settings, r.physical_options,
                          r.scenario_controls, r.generation_snapshot, {k: m.profile for k, m in r.production.items()}])
    add('commands', r.commands)
    add('orders', r.market.orders.values()); add('trades', r.market.trades); add('events', r.market.events)
    add('market_authority', [r.market._actions, r.market._directions, r.market.trading_day])
    add('contracts', [r.contract_book.records, r.contract_book.manifest])
    add('physical_with_frozen_financial_references', r.physical.rows)
    # Physical dispatch MUST be distinguished from mutable-economy reference data.
    add('physical_dispatch', ({k: v for k, v in row.items() if k != 'settlement_references'} for row in r.physical.rows))
    add('ledger', r.interval_ledger)
    add('inventory', [r.physical.generator_state, r.physical.production_state, r.physical.batteries,
                      r.physical.battery_plans, r.physical.cloud, r.physical.wind_factor, r.physical._daily_tasks])
    add('plans', [{k: {'plans': m.plans, 'recovery_targets': m.recovery_targets, 'curtailments': m.curtailments}
                   for k, m in r.production.items()}, r.generation_plans])
    add('published_information', [r.day_ahead_results, r.public_spot, r.physical.events])
    add('npc', [{k: s.export() for k, s in getattr(r, 'npc_states', {}).items()},
                r.npc_arrival_queue.export() if hasattr(r, 'npc_arrival_queue') else None,
                r.npc_arrival_cursor, getattr(r, 'npc_arrival_budgets', None), r.last_ai_point,
                r.ai_rounds_today, r.ai_ordered])
    add('bills', ([actor, bill] for actor in sorted(r.settlements) for bill in r.settlements[actor]))
    add('display_bills', ([actor, row] for actor in sorted(r.settlements) for row in r.display_settlements(actor)))
    add('adjustments', ([actor, row] for actor in sorted(r.settlement_adjustments) for row in r.settlement_adjustments[actor]))
    add('monthly', r.monthly_adjustment_ledger)
    add('finality', [r.finalized_months, r.financial_finalized, r.clock_cursor()])
    add('positions', ([actor, day.isoformat(), h, r._position(actor, day, h)]
        for actor in sorted(r.participants)
        for day in (r.start_day + timedelta(days=d) for d in range((r.training_end_day - r.start_day).days + 1)) for h in range(24)))
    records = list(DecisionStore(data / 'decisions.sqlite3').iter_decisions(RID))
    add('original_audit', sorted(records, key=lambda row: row['id']))
    return {'components': parts, 'sha256': digest([parts]), 'points': r.physical.step,
            'orders': len(r.market.orders), 'trades': len(r.market.trades), 'audit_records': len(records)}


def assert_equal(actual, expected, label):
    differences = [key for key in expected['components'] if actual['components'].get(key) != expected['components'][key]]
    assert not differences, f'{label}: complete business components differ: {differences}'
    assert actual == expected, f'{label}: state counts differ'


def check_invariants(r):
    counts = Counter()
    for row in r.physical.rows:
        assert abs(sum(row['meters_mwh'].values())) < 1e-7, 'physical energy balance'
        assert 'vpp_001' not in row['meters_mwh'], 'VPP customer double counted'
        assert all(r.rules.spot_price_min * 1000 - 1e-7 <= p <= r.rules.spot_price_max * 1000 + 1e-7 for p in row['prices_yuan_per_mwh'].values())
        assert all(v >= -1e-8 for v in row['unserved_mw'].values())
        for key, (low, high) in row['generation_bounds'].items():
            assert low - 1e-7 <= row['asset_generation_mw'][key] <= high + 1e-7
        for owner, s in row['storage'].items():
            b = r.physical.batteries[owner]
            assert -1e-8 <= s['after_mwh'] <= b['capacity_mwh'] + 1e-8
            assert s['charge_mwh'] <= b['power_mw'] * .25 + 1e-8 and s['discharge_mwh'] <= b['power_mw'] * .25 + 1e-8
            assert s['charge_mwh'] * s['discharge_mwh'] == 0
            assert abs(s['before_mwh'] + s['charge_mwh'] * s['efficiency'] - s['discharge_mwh'] / s['efficiency'] - s['after_mwh']) < 1e-7
            counts['charge_intervals'] += int(s['charge_mwh'] > 0)
        for water in row['water'].values():
            assert water['after_m3'] >= -1e-7
            assert abs(water['before_m3'] + water['inflow_m3'] - water['spill_m3'] - water['release_m3'] - water['after_m3']) < 1e-6
    for row in r.interval_ledger:
        assert abs(row['cash_balance_yuan']) < 1e-6 and abs(row['sum_contract_mwh']) < 1e-7 and abs(row['sum_contract_cash_yuan']) < 1e-5
    for state in r.physical.production_state.values():
        assert state['remaining_units'] >= -1e-7
        assert abs(state['task_units'] - state['produced_units'] - state['remaining_units']) < 1e-6
    assert all(0 <= n <= r.rules.max_monthly_actions for n in r.market._actions.values())
    for o in r.market.orders.values():
        assert o.submitted_day.weekday() < 5
        assert (o.delivery_day - o.submitted_day).days >= r.rules.earliest_delivery_offset_days
        assert o.delivery_day.month == o.submitted_day.month and o.delivery_day.year == o.submitted_day.year
        assert r.rules.fusion_price_min <= o.price <= r.rules.fusion_price_max
    for t in r.market.trades:
        assert t.buyer_id != t.seller_id, 'self trade'
        assert r.rules.fusion_price_min <= t.price <= r.rules.fusion_price_max
    return dict(counts)


def sample(r, target, label):
    days = sorted({d for d in (target, r.earliest_delivery) if d is not None and d <= r.training_end_day})
    rows = []
    for day in days:
        for h in (12,):
            belief = public_beliefs(r, day)[h].export()
            for actor in sorted(r._active_ai()):
                p = r.participants[actor]
                points = r.planned_meter_points(actor, day, h)
                position = r._position(actor, day, h)
                base_q, base_cash = r.contract_book.terms(actor, day, h)
                trade_cash = sum((1 if t.buyer_id == actor else -1) * t.quantity_mwh * t.price * 1000
                                 for t in r.market.trades if t.delivery_day == day and t.period == h and actor in (t.buyer_id, t.seller_id))
                own = [o for o in r.market.orders_for(day, h) if o.agent_id == actor and o.status == 'open']
                side = p.side if p.side in ('buy', 'sell') else 'buy' if sum(points) >= position else 'sell'
                gap = max(0., sum(points) - position) if side == 'buy' else max(0., position - sum(points))
                rows.append({'actor': actor, 'delivery_day': day.isoformat(), 'hour': h,
                             'target_absolute_steps': list(range((day-r.start_day).days*96+h*4, (day-r.start_day).days*96+h*4+4)),
                             'eligible_now': r.earliest_delivery is not None and r.earliest_delivery <= day <= r.month_end and r.market.is_trading_day,
                             'belief': belief, 'own_planned_points_mwh': points,
                             'confirmed_position_mwh': position, 'opening_position_mwh': base_q,
                             'confirmed_contract_cash_yuan': base_cash + trade_cash,
                             'working_orders': own, 'uncovered_gap_mwh': gap,
                             'actions_used': r.market.actions_used(actor),
                             'actions_remaining': r.rules.max_monthly_actions-r.market.actions_used(actor)})
    return plain({'label': label, 'step': r.physical.step, 'cursor': r.clock_cursor(),
                  'earliest_delivery': r.earliest_delivery, 'rows': rows})


def baseline_decision_side(observation):
    """Pinned baseline's hourly side, not a VPP's static 'both' eligibility."""
    seat = observation['seat']
    if seat['kind'] == 'vpp':
        return 'sell' if 18 <= observation['period'] <= 22 else 'buy'
    return seat['side']


def summarize(r, records):
    assessments = [x for x in records if x['kind'] == 'enterprise_assessment']
    reasons = Counter()
    for row in assessments:
        assert sum(row['outcome']['reason_counts'].values()) == 24
        reasons.update(row['outcome']['reason_counts'])
    for row in records:
        if row['kind'] == 'enterprise_batch' and row['outcome'].get('accepted'):
            assert all(i in r.market.orders for i in row['outcome']['order_ids'])
    daily = []
    for d in range((r.training_end_day-r.start_day).days+1):
        day = r.start_day+timedelta(days=d); key = day.isoformat()
        rows = list(r.physical.day_rows(day)); orders = [o for o in r.market.orders.values() if o.submitted_day == day]
        audit = [a for a in records if a['trading_day'] == key]
        accepted = [a for a in audit if a['outcome'].get('accepted') and
                    (a['kind'] == 'enterprise_batch' or a['kind'] == 'quote_decision' and a['intent'].get('action') == 'submit')]
        daily.append({'day': key, 'weekday': day.weekday(), 'earliest_delivery': (day+timedelta(days=2)).isoformat() if day+timedelta(days=2) <= min(r.training_end_day, date(day.year+(day.month==12), day.month%12+1, 1)-timedelta(days=1)) else None,
            'orders': len(orders), 'active_actors': len({o.agent_id for o in orders}),
            'accepted_records_by_point': dict(sorted(Counter(x['point'] for x in accepted).items())),
            'decision_kinds': dict(Counter(x['kind'] for x in audit)),
            'requested_mwh': sum(sum(x['requested_mw'].values())*.25 for x in rows),
            'unserved_mwh': sum(sum(x['unserved_mw'].values())*.25 for x in rows),
            'solar_generation_mwh': sum(x['asset_generation_mw']['gen_solar_001']*.25 for x in rows),
            'thermal_generation_mwh': sum(x['asset_generation_mw']['gen_thermal_001']*.25 for x in rows),
            'mean_user_price_yuan_per_mwh': sum(x['user_price_yuan_per_mwh'] for x in rows)/len(rows),
            'raw_nodal_marginal_range': [min(p for x in rows for p in x['raw_nodal_marginal_yuan_per_mwh'].values()), max(p for x in rows for p in x['raw_nodal_marginal_yuan_per_mwh'].values())]})
    waits = Counter()
    for a in records:
        if a['kind'] == 'quote_decision' and a['intent']['action'] == 'wait':
            obs = a['observation']; sig = obs['ai_private_signal']; side = baseline_decision_side(obs)
            if obs['actions_remaining'] <= 0: why = 'quota_exhausted'
            elif (side == 'sell' and sig['reservation_price'] > r.rules.fusion_price_max) or (side == 'buy' and sig['reservation_price'] < r.rules.fusion_price_min): why = 'outside_economic_price_bound'
            elif sig['expected_uncovered_mwh'] <= .001: why = 'no_target_gap'
            else: why = 'working_orders_or_quantity_precision'
            waits[why] += 1
    return {'daily': daily, 'enterprise_assessed_hour_reasons': dict(reasons), 'baseline_wait_reasons': dict(waits),
            'trades': len(r.market.trades), 'traded_mwh': sum(t.quantity_mwh for t in r.market.trades),
            'orders': len(r.market.orders), 'max_monthly_actions': max(r.market._actions.values(), default=0),
            'action_months': sorted({f'{k[1]}-{k[2]:02d}' for k in r.market._actions}),
            'finalized_months': sorted(r.finalized_months), 'financial_finalized': r.financial_finalized}


def run(args):
    args.output.mkdir(parents=True, exist_ok=False)
    before = source_manifest(args.source); write(args.output/'source.json', before)
    write(args.output/'harness.json', {'path': str(Path(__file__).resolve()),
        'sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(), 'argv': sys.argv})
    if args.replay:
        data = args.output/'data'; shutil.copytree(args.replay/'data', data)
        archive = data/(RID+'.json'); original = archive.read_bytes()
        room = server.load_room(RID, directory=data, management=Management(args.output/'management.json'))
        actual = full_snapshot(room, data)
        assert_equal(actual, json.loads((args.replay/'snapshot.json').read_text()), 'independent replay')
        assert archive.read_bytes() == original
        write(args.output/'snapshot.json', actual); write(args.output/'report.json', {'independent_replay': True})
        assert before == source_manifest(args.source)
        return
    data = args.output/'data'; decisions = []; calls = Counter(); samples = []
    target = args.start+timedelta(days=3); began = time.monotonic()
    with deterministic_audit() as ids, observer(not args.no_observer, decisions, calls):
        room = make_room(args)
        write(args.output/'configuration.json', {'rules': room.rules, 'spot_rules': room.spot_rules,
              'roster': room.roster, 'roster_settings': room.roster_settings, 'physical_options': room.physical_options,
              'scenario_controls': room.scenario_controls, 'seed': args.seed, 'start': args.start,
              'end': room.training_end_day, 'target': target, 'generation': room.generation_snapshot})
        write(args.output/'initial-contracts.json', list(room.contract_book.records))
        room.start()
        # One fixed, journaled inventory instruction. It is never flipped for churn.
        room.set_battery_plan('vpp_001', .75)
        while True:
            step = room.physical.step
            label = ('preexposure' if step == 40 else 'first_complete_impacted_hour' if step == 52 else
                     'target_delivery_complete' if step == 4*96+40 else
                     'daily_open' if room.current_point == 40 else 'finished' if room.finished else None)
            if label and not args.no_observer:
                samples.append(sample(room, target, label))
            if step == 52:
                server.save_room(RID, room, directory=data)
                midpoint = full_snapshot(room, data); write(args.output/'midpoint.json', midpoint)
                if args.resume:
                    count = ids[0]; original = (data/(RID+'.json')).read_bytes()
                    room = server.load_room(RID, directory=data, management=Management(args.output/'management.json'))
                    assert count == ids[0], 'restore generated new audit records'
                    assert (data/(RID+'.json')).read_bytes() == original
                    assert_equal(full_snapshot(room, data), midpoint, 'midday restore')
            if room.finished:
                break
            room.advance_tick()
        invariants = check_invariants(room)
        server.save_room(RID, room, directory=data)
        snapshot = full_snapshot(room, data)
        records = list(DecisionStore(data/'decisions.sqlite3').iter_decisions(RID))
        report = {**summarize(room, records), 'invariants': invariants,
                  'policy_boundary_guard_calls': dict(calls), 'seed': args.seed, 'days': args.days,
                  'policy': args.policy, 'protocol': args.protocol, 'scenario': args.scenario,
                  'observer': not args.no_observer, 'resumed': args.resume,
                  'source_sha256': before['sha256'], 'elapsed_seconds': time.monotonic()-began,
                  'scope': __doc__}
        write(args.output/'snapshot.json', snapshot); write(args.output/'report.json', report)
        write(args.output/'samples.json', samples)
        for name, rows in [('physical', room.physical.rows), ('ledger', room.interval_ledger),
                           ('orders', room.market.orders.values()), ('trades', room.market.trades),
                           ('audit', records), ('actual-assessments', decisions)]:
            with (args.output/(name+'.jsonl')).open('w', encoding='utf-8') as stream:
                for row in rows:
                    stream.write(json.dumps(plain(row), ensure_ascii=False, allow_nan=False)+'\n')
    assert before == source_manifest(args.source), 'source changed during evidence run'
    print(json.dumps({k: report[k] for k in ('policy', 'protocol', 'scenario', 'seed', 'orders', 'trades', 'elapsed_seconds')}), flush=True)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--source', type=Path, default=ROOT); p.add_argument('--output', type=Path, required=True)
    p.add_argument('--policy', choices=('baseline', 'enterprise'), default='enterprise')
    p.add_argument('--protocol', choices=('legacy', 'candidate'), default='legacy')
    p.add_argument('--scenario', choices=('normal', 'cloudy', 'outage'), default='normal')
    p.add_argument('--seed', type=int, default=42); p.add_argument('--start', type=date.fromisoformat, default=date(2026,11,9))
    p.add_argument('--days', type=int, default=5); p.add_argument('--resume', action='store_true')
    p.add_argument('--no-observer', action='store_true'); p.add_argument('--replay', type=Path)
    args = p.parse_args(); args.source = args.source.resolve(); args.output = args.output.resolve()
    configure(args.source); run(args)


if __name__ == '__main__':
    main()
