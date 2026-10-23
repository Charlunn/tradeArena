"""Synthetic retail energy-only contracts, separate from wholesale settlement.

One represented customer has one retailer; retail cash flows never create an
extra physical meter, wholesale order or balancing demand. No transmission,
government fund, tax or actual Qinghai retail tariff is implied by these terms.
"""
from decimal import Decimal, ROUND_HALF_UP
from math import isfinite


def terms(raw=None):
    value = dict(raw) if isinstance(raw, dict) else {'mode': 'cost_plus', 'rate_yuan_per_mwh': 5.0}
    if raw is not None and not isinstance(raw, dict):
        raise ValueError('零售合同配置须为对象')
    if set(value) != {'mode', 'rate_yuan_per_mwh'} or value['mode'] not in {'cost_plus', 'fixed_price'}:
        raise ValueError('请选择采购成本加服务费或固定电能价')
    rate = value['rate_yuan_per_mwh']
    if type(rate) not in (int, float) or not isfinite(rate) or not 0 <= rate <= 1000:
        raise ValueError('零售合同单价须为0–1000元/MWh')
    return {'version': 'synthetic-retail-energy-v1', **value,
            'synthetic': True, 'excludes': ['transmission', 'tax', 'government_funds'],
            'cost_allocation': 'actual_meter_share_per_quarter_hour'}


def money(value):
    return Decimal(str(value)).quantize(Decimal('.01'), rounding=ROUND_HALF_UP)


def statement(room, retailer_id, wholesale_rows):
    retailer = room.participants[retailer_id]
    if retailer.kind != 'retailer':
        return None
    # Allocation, statement bridges and pending counts must see the same issued
    # rows even when a caller supplies a one-shot ledger iterator.
    wholesale_rows = list(wholesale_rows)
    contract = terms(room.physical_options.get('retail_contract'))
    clients = {u: {'id': u, 'name': room.seats[u].name, 'meter_mwh': 0.0,
                   'allocated_wholesale_yuan': 0.0} for u in retailer.client_ids}
    for unit in clients:
        if room.participants[unit].retailer_id != retailer_id:
            raise ValueError('客户代理关系不一致')
    cost = 0.0
    # Use the same published meter rows and as-of wholesale calculation; never
    # forecast or future physical values. Preserve zero-load procurement losses.
    physical = room.physical.settlement_rows()
    for bill in wholesale_rows:
        row = next(physical)
        if row['step'] != bill['step']:
            raise ValueError('零售与批发账单时点不一致')
        total = sum(max(0., row['meters_mwh'].get(u, 0.)) for u in clients)
        cost += bill['cash_yuan']
        for unit, client in clients.items():
            meter = max(0., row['meters_mwh'].get(unit, 0.))
            client['meter_mwh'] += meter
            if total:
                client['allocated_wholesale_yuan'] += bill['cash_yuan'] * meter / total
    rate = contract['rate_yuan_per_mwh']
    for client in clients.values():
        revenue = client['meter_mwh'] * rate
        if contract['mode'] == 'cost_plus':
            revenue += client['allocated_wholesale_yuan']
        client['retail_bill_yuan'] = float(money(revenue))
        client['allocated_wholesale_yuan'] = float(money(client['allocated_wholesale_yuan']))
    revenue = sum((Decimal(str(c['retail_bill_yuan'])) for c in clients.values()), Decimal('0'))
    wholesale = money(room.statement_totals(retailer_id, wholesale_rows)["cumulative_known_yuan"])
    allocated = sum((Decimal(str(c['allocated_wholesale_yuan'])) for c in clients.values()), Decimal('0'))
    return {'contract': contract, 'clients': list(clients.values()),
            'actual_meter_mwh': sum(c['meter_mwh'] for c in clients.values()),
            'retail_revenue_yuan': float(revenue), 'wholesale_energy_cost_yuan': float(wholesale),
            'energy_margin_yuan': float(revenue - wholesale),
            'unallocated_cost_and_rounding_yuan': float(wholesale - allocated),
            'raw_interval_cost_yuan': cost,
            'statement_rounding_bridge_yuan': float(wholesale - money(cost)),
            'status': 'as_of_provisional',
            'scope': 'published_intervals_energy_only_not_company_net_profit',
            'recovery_pending_points': sum(bool(r.get('recovery_pending')) for r in wholesale_rows)}
