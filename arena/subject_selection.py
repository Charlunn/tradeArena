"""Public category selection; allocation must run inside the room/account lock."""
from hashlib import sha256
from .production import profiles

KIND_LABELS = {'generator': '发电企业', 'industrial': '用电企业',
               'retailer': '售电公司', 'vpp': '虚拟电厂'}
GENERATION_LABELS = {'solar': '光伏', 'wind': '风电', 'hydro': '水电',
                     'thermal': '火电', 'mixed': '混合发电'}


def describe(seat):
    catalog = profiles()
    label = (GENERATION_LABELS.get(seat.archetype, seat.archetype)
             if seat.kind == 'generator' else
             catalog.get(seat.archetype, {}).get('name', KIND_LABELS.get(seat.kind, seat.archetype)))
    return {'kind': seat.kind, 'archetype': seat.archetype,
            'category_name': label, 'size': seat.size}


def allocate(room, criteria, username):
    if not isinstance(criteria, dict) or set(criteria) != {'kind', 'archetype', 'size'}:
        raise ValueError('请选择主体身份、类型或行业及规模')
    if any(not isinstance(value, str) or not value for value in criteria.values()):
        raise ValueError('请选择主体身份、类型或行业及规模')
    matches = [row for row in catalog(room, available_only=True)
               if all(row[key] == value for key, value in criteria.items())]
    if not matches:
        raise ValueError('该类型和规模的主体已分配完，请选择其他类型或规模')
    # Spread equivalent choices without exposing a profitability ranking.
    return min(matches, key=lambda row: sha256(
        f"{room.seed}|{username}|{row['id']}".encode()).digest())["id"]


def catalog(room, *, available_only=False):
    """Selectable companies; a portfolio's component units cannot be claimed twice."""
    from .generation_portfolio import describe_portfolio
    bundled = {u for p in room.generation_portfolios.values() for u in p.unit_ids}
    rows = []
    for seat in room.seats.values():
        if not seat.claimable or seat.id in bundled:
            continue
        rows.append({'id': seat.id, 'name': seat.name, **describe(seat),
                     'side': seat.side, 'available': not seat.is_human,
                     'unit_ids': [seat.id]})
    for portfolio in room.generation_portfolios.values():
        detail = describe_portfolio(portfolio, room.participants, room.physical.assets)
        # Same coarse training size labels as existing firms; composition and MW
        # remain visible after assignment, never inferred from the size label.
        size = max((room.seats[u].size for u in portfolio.unit_ids),
                   key=lambda value: {'small': 0, 'medium': 1, 'large': 2, '小型': 0, '中型': 1, '大型': 2}.get(value, -1))
        rows.append({**detail, 'kind': 'generator', 'side': 'sell', 'size': size,
                     'category_name': GENERATION_LABELS[detail['archetype']],
                     'available': all(not room.seats[u].is_human for u in portfolio.unit_ids)})
    return [row for row in rows if row['available'] or not available_only]
