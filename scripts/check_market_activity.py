#!/usr/bin/env python3
"""Isolated full-roster first-window observations, not a speed/UI benchmark."""
import argparse
from dataclasses import asdict
from datetime import date
import hashlib
import json
from pathlib import Path
import sys


def digest(value):
    def encode(item):
        if isinstance(item, date):
            return item.isoformat()
        raise TypeError(f'Unsupported diagnostic value: {type(item).__name__}')
    return hashlib.sha256(json.dumps(value, sort_keys=True, default=encode,
                                    separators=(',', ':'), allow_nan=False).encode()).hexdigest()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--root', type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--label', required=True)
    parser.add_argument('--staggered', action='store_true')
    args = parser.parse_args()
    root = args.root.resolve()
    args.output.mkdir(parents=True, exist_ok=False)
    sys.path.insert(0, str(root))
    from arena.agents import AdaptiveAgent
    from arena.config import load_rules_for_date
    from arena.room import TrainingRoom, token_hash
    source_hashes = lambda: {str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
                            for p in sorted((root / 'arena').glob('*.py'))}
    frozen = source_hashes()
    summaries = []
    for seed, scenario in [(42, 'normal'), (73, 'normal'), (42, 'cloudy'), (42, 'outage')]:
        day = date(2026, 11, 9)
        options = {'scenario': scenario, 'npc_enabled': True, 'synthetic_mixed_generation': True}
        if args.staggered:
            options['npc_attention_protocol'] = 'staggered-baseline-v1'
        room = TrainingRoom(load_rules_for_date(day), day, seed, token_hash('synthetic-host'),
                            token_hash('synthetic-invite'), horizon_days=1,
                            clock_options={'mode': 'manual', 'preparation_seconds': 60},
                            physical_options=options)
        observations = hashlib.sha256()
        calls = 0
        original = AdaptiveAgent.decide
        def observe(policy, observation):
            nonlocal calls
            calls += 1
            observations.update((digest(asdict(observation)) + '\n').encode())
            return original(policy, observation)
        def book():
            result = []
            for hour in range(24):
                orders = [o for o in room.market.orders_for(target, hour)
                          if o.status == 'open' and o.market_type == 'continuous']
                levels = {}
                for side, select in [('buy', max), ('sell', min)]:
                    side_orders = [o for o in orders if o.side == side]
                    price = select(o.price for o in side_orders) if side_orders else None
                    levels[side] = [price, round(sum(o.remaining_mwh for o in side_orders
                                                   if o.price == price), 9)]
                result.append(levels)
            return result
        AdaptiveAgent.decide = observe
        try:
            room.start()
            target = room.earliest_delivery
            previous = book()
            snapshots = []
            while room.current_point < 60:
                room.advance_tick()
                current = book()
                snapshots.append({'point': room.current_point, 'book': current,
                    'changed_hours': [h for h in range(24) if current[h] != previous[h]],
                    'changed_price_hours': [h for h in range(24)
                        if any(current[h][side][0] != previous[h][side][0] for side in ('buy', 'sell'))],
                    'orders': len(room.market.orders), 'trades': len(room.market.trades)})
                previous = current
        finally:
            AdaptiveAgent.decide = original
        active = room._active_ai()
        assert calls == len(active) * 3 * 8
        assert all(room.market.actions_used(actor) <= 24 for actor in active)
        assert all(t.buyer_id != t.seller_id for t in room.market.trades)
        assert all(room.rules.fusion_price_min <= o.price <= room.rules.fusion_price_max
                   for o in room.market.orders.values())
        assert all(abs(sum(row['meters_mwh'].values())) < 1e-6 for row in room.physical.rows)
        components = {'orders': digest([asdict(o) for o in room.market.orders.values()]),
            'trades': digest([asdict(t) for t in room.market.trades]),
            'events': digest(room.market.events), 'physical_full': digest(list(room.physical.rows)),
            'physical_without_settlement_references': digest([
                {k: v for k, v in row.items() if k != 'settlement_references'} for row in room.physical.rows]),
            'interval_ledger': digest(list(room.interval_ledger)),
            'observation_sequence': observations.hexdigest()}
        summary = {'seed': seed, 'scenario': scenario, 'label': args.label,
            'staggered': args.staggered, 'registered': len(room.roster), 'active': len(active),
            'policy_calls': calls, 'orders': len(room.market.orders), 'trades': len(room.market.trades),
            'trade_mwh': round(sum(t.quantity_mwh for t in room.market.trades), 6),
            'book_change_points': sum(bool(s['changed_hours']) for s in snapshots),
            'price_change_points': sum(bool(s['changed_price_hours']) for s in snapshots),
            'hour_zero_change_points': sum(0 in s['changed_hours'] for s in snapshots),
            'component_hashes': components, 'invariants': 'passed'}
        (args.output / f'{seed}-{scenario}.json').write_text(json.dumps({**summary,
            'target_delivery': str(target), 'options': options, 'snapshots': snapshots}, indent=2) + '\n')
        summaries.append(summary)
        print(json.dumps({k: v for k, v in summary.items() if k != 'component_hashes'}), flush=True)
    assert source_hashes() == frozen, 'Source changed during observation run'
    (args.output / 'summary.json').write_text(json.dumps({'source_sha256': frozen,
        'source_unchanged': True, 'cases': summaries}, indent=2) + '\n')


if __name__ == '__main__':
    main()
