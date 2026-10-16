"""Enterprise ownership over separately traded and settled generation units.

This registry is an explicit training configuration, not a market-registration
rule. It does not create physical capacity or merge contract/reference accounts.
No account receives access merely because this registry contains a unit.
"""
from dataclasses import dataclass
from math import fsum, isfinite
from .contract_book import FrozenDict

TECHNOLOGIES = frozenset({'solar', 'wind', 'hydro', 'thermal'})


@dataclass(frozen=True)
class GenerationPortfolio:
    id: str
    name: str
    unit_ids: tuple[str, ...]


def validate_portfolios(records, participants, assets):
    """Validate a disjoint explicit ownership map against authoritative assets.

    Omitted generation units remain standalone. Each listed unit retains its
    existing participant, nodal meter, contracts and settlement identity.
    """
    if not isinstance(records, (list, tuple)):
        raise ValueError("generation portfolios must be a list")
    result = {}
    owned = set()
    for record in records:
        if not isinstance(record, dict) or set(record) != {'id', 'name', 'unit_ids'}:
            raise ValueError('invalid generation portfolio record')
        key, name, units = record['id'], record['name'], record['unit_ids']
        if (not isinstance(key, str) or not key.startswith('portfolio:')
                or len(key) <= 10 or len(key) > 96 or key in result or key in participants):
            raise ValueError('invalid or duplicate generation portfolio ID')
        if not isinstance(name, str) or not 1 <= len(name.strip()) <= 60:
            raise ValueError('invalid generation portfolio name')
        if (not isinstance(units, (list, tuple)) or not units
                or any(not isinstance(unit, str) for unit in units)
                or len(set(units)) != len(units)):
            raise ValueError('invalid generation portfolio units')
        for unit in units:
            participant, asset = participants.get(unit), assets.get(unit)
            if (participant is None or participant.kind != 'generator'
                    or participant.archetype not in TECHNOLOGIES or not participant.claimable
                    or asset is None or asset.get('owner') != unit
                    or asset.get('kind') != participant.archetype
                    or asset.get('node') != participant.zone):
                raise ValueError('portfolio unit must have its own generator and physical asset')
            capacity = asset.get('capacity_mw')
            if type(capacity) not in (int, float) or not isfinite(capacity) or capacity <= 0:
                raise ValueError('portfolio unit requires finite positive installed capacity')
            if unit in owned:
                raise ValueError('generation unit belongs to multiple portfolios')
            owned.add(unit)
        result[key] = GenerationPortfolio(key, name.strip(), tuple(units))
    return FrozenDict(result)


def describe_portfolio(portfolio, participants, assets):
    """Installed-MW composition only: never substitute this for energy shares."""
    capacities = {kind: fsum(assets[unit]['capacity_mw'] for unit in portfolio.unit_ids
                             if participants[unit].archetype == kind)
                  for kind in sorted(TECHNOLOGIES)}
    capacities = {kind: value for kind, value in capacities.items() if value > 0}
    total = fsum(capacities.values())
    return {'id': portfolio.id, 'name': portfolio.name,
            'unit_ids': list(portfolio.unit_ids), 'unit_count': len(portfolio.unit_ids),
            'archetype': 'mixed' if len(capacities) > 1 else next(iter(capacities)),
            'capacity_mw': total, 'capacity_by_type_mw': capacities,
            'capacity_share_by_type': {kind: value / total for kind, value in capacities.items()},
            'nodes': sorted({assets[unit]['node'] for unit in portfolio.unit_ids}),
            'settlement_scope': 'separate_units'}


def portfolio_snapshot(portfolios):
    return [{'id': row.id, 'name': row.name, 'unit_ids': list(row.unit_ids)}
            for row in portfolios.values()]
