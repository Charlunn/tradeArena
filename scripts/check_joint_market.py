"""Audit actual multi-day baseline decisions and synthetic joint market structure.

Opening-cap interventions affect buyers AND sellers. Composition changes alter
the physical system. Neither is a calibrated default or isolated buyer effect.
No teacher orders, price changes, quota changes or future policy inputs are used.
"""
from collections import Counter
from dataclasses import asdict, replace
from datetime import date, timedelta
import argparse
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts import check_multiday_market as fixture
fixture.configure(ROOT)
from arena.config import load_rules_for_date
from arena.room import TrainingRoom, token_hash
from arena.roster import make_roster
from arena import server
from arena.management import Management
from arena.decision_data import DecisionStore

MIXED_BUYERS = ('load_polysilicon_001', 'load_data_center_001')
MIXED_CLIENTS = ('load_food_processing_002', 'load_cement_003')


def build_case(seed=73, cap=.8, composition='original', start=date(2026, 11, 9), days=7, scenario='normal'):
    if composition not in {'original', 'same_sector', 'mixed'}:
        raise ValueError('unknown composition')
    if days < 3:
        raise ValueError('need at least one eligible D+2 delivery')
    args = argparse.Namespace(start=start, days=days, seed=seed, scenario=scenario,
                              policy='baseline', protocol='candidate')
    template = fixture.make_room(args)
    roster = list(template.roster)
    catalog = {p.id: p for p in make_roster()}
    additions = ('load_cement_003',) if composition == 'same_sector' else MIXED_BUYERS if composition == 'mixed' else ()
    roster += [replace(catalog[key], kind='industrial', side='buy', retailer_id=None, claimable=True)
               for key in additions]
    if composition == 'mixed':
        roster += [replace(catalog[key], kind='retail_customer', side='none', retailer_id='retailer_001', claimable=False)
                   for key in MIXED_CLIENTS]
        roster.append(replace(catalog['retailer_001'], client_ids=MIXED_CLIENTS))
    room = TrainingRoom(replace(load_rules_for_date(start), initial_user_contract_ratio=cap),
        start, seed, token_hash('joint-synthetic-host'), token_hash('joint-synthetic-invite'),
        training_end_day=start+timedelta(days=days-1), roster_saved=[asdict(p) for p in roster],
        roster_settings=template.roster_settings, physical_options=template.physical_options,
        clock_options={'mode': 'manual'})
    room.room_id = fixture.RID
    room.record_decisions = True
    return room


def policy_side(observation):
    """Direction of this pinned baseline policy, including its both-side VPP."""
    return fixture.baseline_decision_side(observation)


def opening_joint(room):
    records = {(r['actor_id'], r['delivery_day']): r for r in room.contract_book.records}
    target = room.start_day+timedelta(days=2)
    result = []
    for p in room.roster:
        if p.kind == 'retail_customer':
            continue
        record = records[(p.id, target.isoformat())]
        forecast = sum(room._forecast(p.id, target, h) for h in range(24))
        quantity = sum(record['quantity_mwh'])
        result.append({'actor': p.id, 'kind': p.kind, 'side': p.side, 'archetype': p.archetype,
            'delivery_day': target.isoformat(), 'sample_phase': 'before_start',
            'size': p.size, 'size_weight': p.size_weight, 'client_ids': list(p.client_ids),
            'nominal_opening_fraction': record['coverage_fraction'],
            'opening_unsigned_mwh': quantity, 'current_forecast_mwh': forecast,
            'effective_opening_to_forecast': quantity/forecast if forecast else None})
    return result


def decision_rows(records):
    result = []
    for r in records:
        if r['kind'] != 'quote_decision':
            continue
        o = r['observation']; s = o['ai_private_signal']; side = policy_side(o)
        result.append({'trading_day': r['trading_day'], 'point': r['point'],
            'actor': r['seat_id'], 'kind': o['seat']['kind'], 'side': side,
            'delivery_day': o['delivery_day'], 'hour': o['period'],
            'forecast_mwh': o['forecast_mwh'], 'position_mwh': o['position_mwh'],
            'risk_aversion': s['risk_aversion'], 'target_coverage': s['target_coverage'],
            'volume_rule': 'position_minus_baseline_plus_quarter_forecast' if o['seat']['kind'] == 'vpp' and side == 'sell' else 'risk_coverage_target',
            'target_gap_mwh': s['expected_uncovered_mwh'], 'reservation_price': s['reservation_price'],
            'expected_price': s['expected_price'], 'public_hour_reference': s['public_hour_reference'],
            'actions_remaining': o['actions_remaining'], 'book_depth_mwh': o['book_depth_mwh'],
            'action': r['intent']['action'], 'requested_mwh': r['intent'].get('quantity_mwh', 0.),
            'accepted': r['outcome'].get('accepted', False),
            'reason_code': r['outcome'].get('reason_code'), 'order_id': r['outcome'].get('order_id')})
    return result


def daily_summary(room, decisions):
    result = []
    for offset in range((room.training_end_day-room.start_day).days+1):
        day = room.start_day+timedelta(days=offset); key = day.isoformat()
        orders = [o for o in room.market.orders.values() if o.submitted_day == day]
        # Continuous orders expire daily. Derive fill day from both source orders,
        # never from delivery day (which would mislabel activity across dates).
        trades = []
        for t in room.market.trades:
            a = room.market.orders[t.buy_order_id].submitted_day
            b = room.market.orders[t.sell_order_id].submitted_day
            assert a == b, 'fixture requires daily-expiring orders'
            if a == day:
                trades.append(t)
        observations = [r for r in decisions if r['trading_day'] == key]
        wait_flags = Counter()
        for r in observations:
            if r['action'] != 'wait':
                continue
            # Overlapping flags, not a claim that exactly one reason caused waiting.
            if r['target_gap_mwh'] <= .001: wait_flags['no_target_gap'] += 1
            if r['actions_remaining'] <= 0: wait_flags['quota_exhausted'] += 1
            if (r['side'] == 'buy' and r['reservation_price'] < room.rules.fusion_price_min or
                r['side'] == 'sell' and r['reservation_price'] > room.rules.fusion_price_max):
                wait_flags['outside_price_band'] += 1
        physical = list(room.physical.day_rows(day))
        by_actor = []
        for actor in sorted(p.id for p in room.roster if p.claimable):
            own = [r for r in observations if r['actor'] == actor]
            buys = [r for r in own if r['side'] == 'buy']
            by_actor.append({'actor': actor, 'observed': bool(own), 'risk_aversion': own[0]['risk_aversion'] if own else None,
                'buy_assessments': len(buys), 'positive_buy_gap_assessments': sum(r['target_gap_mwh'] > .001 for r in buys),
                'buy_target_coverage_range': [min(r['target_coverage'] for r in buys), max(r['target_coverage'] for r in buys)] if buys else None,
                'orders_by_side': dict(Counter(o.side for o in orders if o.agent_id == actor)),
                'filled_buy_mwh': sum(t.quantity_mwh for t in trades if t.buyer_id == actor),
                'filled_sell_mwh': sum(t.quantity_mwh for t in trades if t.seller_id == actor)})
        legal_delivery = day+timedelta(days=2)
        assert room.rules.earliest_delivery_offset_days == 2 and room.rules.trading_weekdays_only
        eligible = day.weekday() < 5 and legal_delivery <= room.training_end_day and legal_delivery.month == day.month
        result.append({'day': key, 'eligible_trading_day': eligible, 'orders_by_side': dict(Counter(o.side for o in orders)),
            'trades': len(trades), 'traded_mwh': sum(t.quantity_mwh for t in trades),
            'buyers': sorted({t.buyer_id for t in trades}), 'sellers': sorted({t.seller_id for t in trades}),
            'decision_count': len(observations), 'wait_flags_overlapping': dict(wait_flags), 'actors': by_actor,
            'physical_intervals': len(physical), 'requested_mwh': sum(sum(r['requested_mw'].values())*.25 for r in physical),
            'unserved_mwh': sum(sum(r['unserved_mw'].values())*.25 for r in physical),
            'mean_user_price_yuan_per_mwh': sum(r['user_price_yuan_per_mwh'] for r in physical)/len(physical) if physical else None})
    return result


def run_case(seed=73, cap=.8, composition='original', start=date(2026, 11, 9), days=7,
             scenario='normal', resume=False, replay=False, record_decisions=True):
    room = build_case(seed, cap, composition, start, days, scenario)
    room.record_decisions = record_decisions
    opening = opening_joint(room)
    checks = {'midpoint_restore': False, 'final_replay': False}
    with TemporaryDirectory(prefix='joint-market-') as temporary, fixture.deterministic_audit() as ids:
        data = Path(temporary)/'rooms'
        room.start()
        while not room.finished:
            if resume and room.physical.step == 52:
                server.save_room(fixture.RID, room, directory=data)
                before = fixture.full_snapshot(room, data)
                archive = (data/(fixture.RID+'.json')).read_bytes(); n = ids[0]
                room = server.load_room(fixture.RID, directory=data, management=Management(Path(temporary)/'management.json'))
                assert ids[0] == n
                assert (data/(fixture.RID+'.json')).read_bytes() == archive
                fixture.assert_equal(fixture.full_snapshot(room, data), before, 'midpoint restore')
                checks['midpoint_restore'] = True
            room.advance_tick()
        fixture.check_invariants(room)
        server.save_room(fixture.RID, room, directory=data)
        snapshot = fixture.full_snapshot(room, data)
        records = list(DecisionStore(data/'decisions.sqlite3').iter_decisions(fixture.RID))
        decisions = decision_rows(records)
        if replay:
            archive = (data/(fixture.RID+'.json')).read_bytes(); n = ids[0]
            restored = server.load_room(fixture.RID, directory=data, management=Management(Path(temporary)/'management.json'))
            fixture.assert_equal(fixture.full_snapshot(restored, data), snapshot, 'final replay')
            assert ids[0] == n
            assert (data/(fixture.RID+'.json')).read_bytes() == archive
            checks['final_replay'] = True
        daily = daily_summary(room, decisions)
        assert sum(r['trades'] for r in daily) == len(room.market.trades)
        assert abs(sum(r['traded_mwh'] for r in daily)-sum(t.quantity_mwh for t in room.market.trades)) < 1e-8
        assert sum(r['physical_intervals'] for r in daily) == days*96
        for r in daily:
            if not r['eligible_trading_day']:
                assert not r['orders_by_side'] and r['trades'] == 0 and r['decision_count'] == 0
        return fixture.plain({'seed': seed, 'global_coverage_cap': cap, 'composition': composition,
            'scenario': scenario, 'start': start, 'days': days, 'roster_count': len(room.roster),
            'opening_joint': opening, 'daily': daily, 'decisions': decisions,
            'original_quote_decisions': [r for r in records if r['kind'] == 'quote_decision'],
            'original_evidence_scope': 'Pre-action server observations and full original intents/outcomes; public_book_top is at most ten orders per side and book_depth includes own orders. accepted on wait is not an accepted order.',
            'total_trades': len(room.market.trades), 'total_traded_mwh': sum(t.quantity_mwh for t in room.market.trades),
            'active_trade_days': sum(r['trades'] > 0 for r in daily),
            'eligible_trade_days': sum(r['eligible_trading_day'] for r in daily),
            'max_monthly_actions': max(room.market._actions.values(), default=0),
            'actions_by_actor_month': [[actor, year, month, count] for (actor, year, month), count in sorted(room.market._actions.items())],
            'snapshot': snapshot, 'checks': checks, 'invariants': 'passed',
            'scope': 'Synthetic baseline-policy joint-distribution diagnostic; global cap changes both sides, roster changes physics; no calibration or liquidity guarantee.'})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--seed', type=int, default=73)
    parser.add_argument('--cap', type=float, default=.8)
    parser.add_argument('--composition', choices=('original', 'same_sector', 'mixed'), default='original')
    parser.add_argument('--start', type=date.fromisoformat, default=date(2026, 11, 9))
    parser.add_argument('--days', type=int, default=7)
    parser.add_argument('--scenario', choices=('normal', 'cloudy', 'outage'), default='normal')
    parser.add_argument('--resume', action='store_true'); parser.add_argument('--replay', action='store_true')
    args = parser.parse_args()
    if args.output.exists(): raise ValueError('Use a new output; preserve previous evidence')
    source = fixture.source_manifest(ROOT)
    result = run_case(args.seed, args.cap, args.composition, args.start, args.days, args.scenario, args.resume, args.replay)
    assert source == fixture.source_manifest(ROOT), 'economic source changed during run'
    result['source'] = source
    import hashlib
    result['diagnostic_sha256'] = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    fixture.write(args.output, result)
    print(json.dumps({k: result[k] for k in ('seed', 'global_coverage_cap', 'composition', 'scenario', 'active_trade_days', 'eligible_trade_days', 'total_trades', 'total_traded_mwh', 'checks')}), flush=True)


if __name__ == '__main__':
    main()
