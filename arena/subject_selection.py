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
    matches = [seat for seat in room.seats.values()
               if seat.claimable and not seat.is_human
               and all(getattr(seat, key) == value for key, value in criteria.items())]
    if not matches:
        raise ValueError('该类型和规模的主体已分配完，请选择其他类型或规模')
    # Spread equivalent choices without exposing a profitability ranking.
    return min(matches, key=lambda seat: sha256(
        f'{room.seed}|{username}|{seat.id}'.encode()).digest()).id
