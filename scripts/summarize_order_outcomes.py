"""Reconcile baseline decision evidence with complete final orders and trades.

Book-state buckets are descriptions of a bounded pre-action snapshot, not
causal diagnoses of why a later order did or did not fill. Inputs are never
mutated. This helper is deliberately strict about missing economic evidence.
"""
from collections import Counter, defaultdict
from math import fsum, isfinite

EPS = 1e-6


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _number(value, label, minimum=None):
    _require(type(value) in (int, float) and isfinite(value), 'invalid '+label)
    _require(minimum is None or value >= minimum, 'negative '+label)
    return value


def _index(rows, label):
    result = {}
    for row in rows:
        key = row['id']
        _require(key is not None and not isinstance(key, bool), 'invalid '+label+' id')
        _require(key not in result, 'duplicate '+label+' id')
        result[key] = row
    return result


def policy_side(record):
    """Wait/cancel intents have a dummy buy side in the pinned baseline."""
    observation = record['observation']
    seat = observation['seat']
    if seat['kind'] == 'vpp':
        return 'sell' if 18 <= observation['period'] <= 22 else 'buy'
    _require(seat['side'] in ('buy', 'sell'), 'unsupported baseline policy side')
    return seat['side']


def _book_state(record):
    side = record['intent']['side']
    opposite = [row for row in record['observation']['public_book_top'] if row['side'] != side]
    if not opposite:
        return 'no_visible_opposite', None
    prices = [_number(row['price'], 'visible price', 0) for row in opposite]
    best = min(prices) if side == 'buy' else max(prices)
    price = record['intent']['price']
    crossing = price >= best if side == 'buy' else price <= best
    return ('visible_crossing' if crossing else 'visible_non_crossing'), best


def _wait_flags(record, side, price_bounds):
    o = record['observation']; signal = o['ai_private_signal']
    gap = _number(signal['expected_uncovered_mwh'], 'target gap', 0)
    flags = []
    if gap <= .001:
        flags.append('target_gap_at_most_0.001_mwh')
    if o['actions_remaining'] <= 0:
        flags.append('action_budget_exhausted')
    if price_bounds is not None:
        reservation = _number(signal['reservation_price'], 'reservation price')
        if ((side == 'buy' and reservation < price_bounds[0]) or
                (side == 'sell' and reservation > price_bounds[1])):
            flags.append('reservation_outside_price_band')
    own = [r for r in o['public_book_top'] if r.get('seat_id', r.get('agent_id')) == record['seat_id'] and r['side'] == side]
    visible_own = fsum(_number(r['remaining_mwh'], 'visible own remaining', 0) for r in own)
    if gap > .001 and visible_own >= gap - .001:
        flags.append('visible_own_working_volume_covers_target_gap')
    return flags or ['no_proven_flag_in_retained_observation']


def summarize(records, orders, trades, *, price_bounds=None):
    """Return strict complete-order accounting and non-causal book-state groups.

    price_bounds is optional explicit (min,max); no config or market is read.
    The policy-side reconstruction and reservation comparison apply to the
    baseline maturity-risk-observation-v3 policy with zero AdaptiveAgent margin.
    """
    records, orders, trades = list(records), list(orders), list(trades)
    if price_bounds is not None:
        _require(len(price_bounds) == 2, 'expected two price bounds')
        low, high = (_number(x, 'price bound') for x in price_bounds)
        _require(low <= high, 'reversed price bounds')
    _index(records, 'decision')
    order_map = _index(orders, 'order')
    _index(trades, 'trade')
    accepted = {}
    groups = {}
    def group(kind, side):
        key = kind+':'+side
        return groups.setdefault(key, {'kind':kind, 'side':side, 'decisions':0,
            'action_outcomes':Counter(), 'wait_flags_overlapping':Counter(),
            'rejection_reasons':Counter(), 'order_count':0, 'submitted_mwh':0.,
            'filled_mwh':0., 'remaining_mwh':0., 'fill_outcomes':Counter(),
            'pre_submit_book':{}})
    for record in records:
        o, intent, outcome = record['observation'], record['intent'], record['outcome']
        _require(record['kind'] == 'quote_decision', 'non-quote decision')
        _require(o['seat']['id'] == record['seat_id'], 'decision seat mismatch')
        side = policy_side(record)
        action = intent['action']
        _require(action in ('wait','cancel','submit'), 'unsupported action')
        _require(type(outcome['accepted']) is bool, 'missing boolean acceptance')
        g = group(o['seat']['kind'], side); g['decisions'] += 1
        g['action_outcomes'][('accepted_' if outcome['accepted'] else 'rejected_')+action] += 1
        if not outcome['accepted']:
            g['rejection_reasons'][outcome.get('reason_code') or 'unspecified'] += 1
        if action == 'wait':
            g['wait_flags_overlapping'].update(_wait_flags(record, side, price_bounds))
        if action != 'submit' or not outcome['accepted']:
            continue
        oid = outcome.get('order_id')
        _require(oid in order_map, 'accepted submit missing final order')
        _require(oid not in accepted, 'duplicate accepted submit for order')
        order = order_map[oid]
        _require(side == intent['side'] == order['side'], 'submit policy side mismatch')
        for actual, expected, label in ((order['agent_id'],record['seat_id'],'actor'),
                (order['delivery_day'],o['delivery_day'],'delivery day'),
                (order['period'],o['period'],'period'),
                (order['submitted_day'],record['trading_day'],'submitted day')):
            _require(actual == expected, 'order '+label+' mismatch')
        for key in ('quantity_mwh','price'):
            _require(abs(_number(order[key],key,0)-_number(intent[key],key,0)) <= EPS,
                     'submitted '+key+' mismatch')
        accepted[oid] = record
    _require(set(accepted) == set(order_map), 'final orders lack accepted-submit evidence')
    fills = defaultdict(list); trade_ids = defaultdict(list)
    market_volumes = []
    for trade in trades:
        buy = order_map.get(trade['buy_order_id']); sell = order_map.get(trade['sell_order_id'])
        _require(buy is not None and sell is not None, 'trade missing order')
        _require(buy['side'] == 'buy' and sell['side'] == 'sell', 'trade sides mismatch')
        _require(buy['agent_id'] == trade['buyer_id'] and sell['agent_id'] == trade['seller_id'], 'trade actor mismatch')
        for key in ('delivery_day','period'):
            _require(buy[key] == sell[key] == trade[key], 'trade '+key+' mismatch')
        _require(buy['submitted_day'] == sell['submitted_day'], 'cross-trading-day fill')
        quantity = _number(trade['quantity_mwh'], 'trade quantity', 0)
        _require(quantity > 0, 'zero trade quantity')
        price = _number(trade['price'], 'trade price', 0)
        _require(sell['price']-EPS <= price <= buy['price']+EPS, 'trade outside order price limits')
        market_volumes.append(quantity)
        for order in (buy,sell):
            fills[order['id']].append(quantity); trade_ids[order['id']].append(trade['id'])
    rows = []; side_volumes = defaultdict(list)
    for oid, order in order_map.items():
        quantity = _number(order['quantity_mwh'],'order quantity',0)
        _require(quantity > 0,'zero order quantity')
        remaining = _number(order['remaining_mwh'],'order remaining',0)
        _require(remaining <= quantity + EPS,'remaining exceeds submitted')
        filled = fsum(fills[oid])
        _require(abs(quantity-remaining-filled) <= EPS,'order quantity/trade reconciliation failed')
        _require(order['status'] in ('open','expired','cancelled','filled'),'unknown order status')
        _require((order['status']=='filled') == (remaining <= EPS),'order status/remaining mismatch')
        record=accepted[oid]; kind=record['observation']['seat']['kind']; side=order['side']
        state,best=_book_state(record)
        fill_outcome='none' if filled <= EPS else 'full' if remaining <= EPS else 'partial'
        row={'order_id':oid,'decision_id':record['id'],'actor':order['agent_id'],
            'kind':kind,'side':side,'submitted_day':order['submitted_day'],
            'delivery_day':order['delivery_day'],'hour':order['period'],
            'price':order['price'],'pre_submit_book_state':state,'visible_best_opposite_price':best,
            'submitted_mwh':quantity,'filled_mwh':filled,'remaining_mwh':remaining,
            'final_status':order['status'],'fill_outcome':fill_outcome,'trade_ids':trade_ids[oid]}
        rows.append(row);side_volumes[side].append(filled)
        g=group(kind,side);g['order_count']+=1;g['submitted_mwh']+=quantity
        g['filled_mwh']+=filled;g['remaining_mwh']+=remaining;g['fill_outcomes'][fill_outcome]+=1
        bucket=g['pre_submit_book'].setdefault(state,{'order_count':0,'submitted_mwh':0.,
                'filled_mwh':0.,'remaining_mwh':0.,'fill_outcomes':Counter()})
        bucket['order_count']+=1;bucket['submitted_mwh']+=quantity
        bucket['filled_mwh']+=filled;bucket['remaining_mwh']+=remaining;bucket['fill_outcomes'][fill_outcome]+=1
    market_volume=fsum(market_volumes)
    by_side={side:fsum(side_volumes[side]) for side in ('buy','sell')}
    _require(all(abs(v-market_volume)<=EPS for v in by_side.values()),'side volume does not equal market volume')
    _require(abs(fsum(r['filled_mwh'] for r in rows)-2*market_volume)<=EPS,'double-entry volume mismatch')
    summary = {'scope':'Complete final order/trade reconciliation; bounded pre-submit book states are associations, not causal explanations. The snapshot has at most ten orders per side and cannot establish executable depth. Final fills may occur later.',
        'wait_scope':'Flags can overlap. Own visible working quantity is a lower bound. No-proven-flag is not a diagnosed cause. Baseline wait/cancel side is reconstructed, not read from dummy intent.side.',
        'price_bounds':list(price_bounds) if price_bounds is not None else None,
        'price_band_wait_classification_available':price_bounds is not None,
        'decision_count':len(records),'accepted_submit_count':len(accepted),
        'trade_count':len(trades),'market_traded_mwh':market_volume,
        'filled_mwh_by_side':by_side,'two_sided_filled_mwh':fsum(by_side.values()),
        'volume_scope':'Each side equals market volume; summing both sides counts each market trade twice.',
        'groups':dict(sorted(groups.items())), 'reconciliation':'passed'}
    return {'summary':summary, 'per_order':sorted(rows,key=lambda r:r['order_id'])}
