"""Sealed uniform-marginal auction primitives; all quantities/prices are integers.

Quantity unit: 1e-9 MWh. Price tick: .001 yuan/MWh. Result price is a
rational number of ticks (midpoints can be half a declaration tick).
Discrete vertical-curve overlap uses its midpoint: an explicit simulation
convention, not a claim that the published rules specify every jump boundary.
"""
from collections import defaultdict
from fractions import Fraction

QUANTITY_SCALE = 10**9
ALGORITHM = 'qh-uniform-step-pro-rata-v1'


def prorate(rows, total):
    """Largest-remainder allocation; stable actor keys, never arrival order."""
    if type(total) is not int or total < 0:
        raise ValueError('invalid allocation total')
    weights = {key: amount for key, amount in rows}
    if len(weights) != len(rows) or any(type(v) is not int or v <= 0 for v in weights.values()):
        raise ValueError('invalid or duplicate allocation weights')
    denominator = sum(weights.values())
    if total > denominator:
        raise ValueError('allocation exceeds declarations')
    if not rows:
        if total: raise ValueError('cannot allocate to empty side')
        return {}
    result = {k: total*v//denominator for k, v in weights.items()}
    residual = total - sum(result.values())
    priority = sorted(weights, key=lambda k: (-(total*weights[k] % denominator), k))
    for key in priority[:residual]: result[key] += 1
    return result


def _allocate(side, target):
    groups = defaultdict(list)
    for row in side: groups[row['price_ticks']].append((row['actor'], row['quantity_units']))
    prices = sorted(groups, reverse=bool(side and side[0]['side'] == 'buy'))
    result = {r['actor']: 0 for r in side}
    for price in prices:
        if target <= 0: break
        group = groups[price]; quantity = min(target, sum(q for _, q in group))
        result.update(prorate(group, quantity)); target -= quantity
    if target: raise ValueError('unallocated clearing volume')
    return result


def clear_product(declarations):
    """One side/one price per actor per product. Inputs are never modified."""
    actors = set()
    for r in declarations:
        if (set(r) != {'actor','side','price_ticks','quantity_units'} or
            not isinstance(r['actor'], str) or not r['actor'] or r['actor'] in actors or
            r['side'] not in {'buy','sell'} or type(r['price_ticks']) is not int or
            r['price_ticks'] < 0 or type(r['quantity_units']) is not int or r['quantity_units'] <= 0):
            raise ValueError('invalid product declaration')
        actors.add(r['actor'])
    buys = sorted((r for r in declarations if r['side']=='buy'),key=lambda r:(-r['price_ticks'],r['actor']))
    sells = sorted((r for r in declarations if r['side']=='sell'),key=lambda r:(r['price_ticks'],r['actor']))
    empty = {'algorithm':ALGORITHM,'quantity_units':0,'price_ticks_fraction':None,'allocations':{r['actor']:0 for r in declarations},'pairs':[]}
    if not buys or not sells: return empty
    i=j=0; bleft=buys[0]['quantity_units']; sleft=sells[0]['quantity_units']; volume=0
    marginal_buy=marginal_sell=None
    while i<len(buys) and j<len(sells) and buys[i]['price_ticks']>=sells[j]['price_ticks']:
        quantity=min(bleft,sleft); volume+=quantity
        marginal_buy,marginal_sell=buys[i]['price_ticks'],sells[j]['price_ticks']
        bleft-=quantity;sleft-=quantity
        if not bleft:
            i+=1
            if i<len(buys):bleft=buys[i]['quantity_units']
        if not sleft:
            j+=1
            if j<len(sells):sleft=sells[j]['quantity_units']
    if not volume:return empty
    lo,hi=marginal_sell,marginal_buy
    if i<len(buys) and j<len(sells):
        # Curves cross before either side is exhausted. Horizontal intersections
        # collapse this interval to one quote; vertical overlaps use midpoint.
        lo=max(lo,buys[i]['price_ticks']);hi=min(hi,sells[j]['price_ticks'])
    if lo>hi:raise ValueError('invalid marginal-price interval')
    price=Fraction(lo+hi,2)
    allocations={**_allocate(buys,volume),**_allocate(sells,volume)}
    # Pairing allocates anonymous counterparties after the fair allocations.
    # No actor can occur on both sides, so this cannot create self-trades.
    b=[(r['actor'],allocations[r['actor']]) for r in buys if allocations[r['actor']]]
    s=[(r['actor'],allocations[r['actor']]) for r in sells if allocations[r['actor']]]
    pairs=[];i=j=0; bleft=b[0][1];sleft=s[0][1]
    while i<len(b) and j<len(s):
        quantity=min(bleft,sleft);pairs.append({'buyer':b[i][0],'seller':s[j][0],'quantity_units':quantity})
        bleft-=quantity;sleft-=quantity
        if not bleft:
            i+=1
            if i<len(b):bleft=b[i][1]
        if not sleft:
            j+=1
            if j<len(s):sleft=s[j][1]
    assert sum(p['quantity_units'] for p in pairs)==volume
    return {'algorithm':ALGORITHM,'quantity_units':volume,'price_ticks_fraction':[price.numerator,price.denominator],
            'allocations':allocations,'pairs':pairs}


def split_units(quantity, dates):
    """Equal daily share with a stable chronological sub-nanowatt-hour residual."""
    if type(quantity) is not int or quantity < 0 or not dates or len(set(dates)) != len(dates):
        raise ValueError('invalid contract delivery dates or quantity')
    dates=sorted(dates);q,r=divmod(quantity,len(dates))
    return {day:q+(index<r) for index,day in enumerate(dates)}
