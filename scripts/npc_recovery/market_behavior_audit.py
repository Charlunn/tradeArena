"""Read-only diagnostic observer for authoritative synthetic replay.

No production strategy is changed. Records accepted batch timing externally,
then summarizes actual opening-contract cohorts and original order volumes.
No-order actors are explicitly NOT classified as rational spot exposure.
"""
from collections import Counter, defaultdict


def install_submit_observer():
    from arena import npc_arrival_adapter as adapter
    original = adapter._submit
    buckets = defaultdict(lambda: {'accepted_batches': 0, 'original_orders': 0,
                                   'original_mwh': 0.0, 'orders_at_least_10_mwh': 0})
    first = {}
    samples = []

    def observed(room, event):
        count = original(room, event)
        if count:
            payload = event.payload()
            seconds = event.at / 1_000_000
            bucket = ('first_second' if seconds <= 1 else '1_to_60_seconds'
                      if seconds <= 60 else '60_to_900_seconds' if seconds <= 900
                      else 'after_900_seconds')
            row = buckets[bucket]
            orders = payload['orders']
            assert count == len(orders)
            row['accepted_batches'] += 1
            row['original_orders'] += count
            row['original_mwh'] += sum(o['quantity_mwh'] for o in orders)
            row['orders_at_least_10_mwh'] += sum(o['quantity_mwh'] >= 10 for o in orders)
            key = (room.trading_day.isoformat(), event.actor_id)
            first.setdefault(key, seconds)
            if seconds <= 900:
                largest = max(o['quantity_mwh'] for o in orders)
                samples.append({'trading_day': key[0], 'actor': event.actor_id,
                                'seconds_after_open': seconds,
                                'delivery_day': payload['day'],
                                'largest_original_order_mwh': largest,
                                'batch_mwh': sum(o['quantity_mwh'] for o in orders)})
                samples.sort(key=lambda r: -r['largest_original_order_mwh'])
                del samples[10:]
        return count

    adapter._submit = observed

    def finish(room):
        adapter._submit = original
        coverage = {r['actor_id']: r['coverage_fraction'] for r in room.contract_book._records}
        grouped = defaultdict(lambda: {'subjects': 0, 'subjects_with_orders': 0,
                                      'original_order_count': 0, 'original_order_mwh': 0.,
                                      'executed_buy_mwh': 0., 'executed_sell_mwh': 0.})
        order_count = Counter(o.agent_id for o in room.market.orders.values())
        def group(actor):
            p = room.participants[actor]
            return f'{p.kind}|coverage={coverage.get(actor, 0):.4f}'
        for actor, p in room.participants.items():
            if p.claimable:
                row = grouped[group(actor)]
                row['subjects'] += 1
                row['subjects_with_orders'] += bool(order_count[actor])
        for o in room.market.orders.values():
            row = grouped[group(o.agent_id)]
            row['original_order_count'] += 1
            row['original_order_mwh'] += o.quantity_mwh
        for t in room.market.trades:
            grouped[group(t.buyer_id)]['executed_buy_mwh'] += t.quantity_mwh
            grouped[group(t.seller_id)]['executed_sell_mwh'] += t.quantity_mwh
        return {'scope': 'synthetic replay observer; no policy inputs or decisions changed',
                'opening_time_unit': 'simulated seconds after 10:00 on each trading day',
                'accepted_new_batch_timing': dict(buckets),
                'actor_days_with_accepted_new_batches': len(first),
                'actor_days_first_batch_within_120_seconds': sum(s <= 120 for s in first.values()),
                'opening_large_order_examples': samples,
                'contract_coverage_cohorts': dict(sorted(grouped.items())),
                'traded_delivery_dates': dict(sorted(Counter(str(t.delivery_day) for t in room.market.trades).items())),
                'limits': ['Timing covers accepted new arrival batches, not amendment events.',
                           'Cohort volumes include repeated/replaced orders; they are not unique demand.',
                           'Different firm sizes and types confound coverage-volume correlation.',
                           'Unsubmitted or unfilled exposure does not prove a rational spot-only decision.',
                           'Zero-order assessment reasons were not recorded by this runtime.']}
    return finish
