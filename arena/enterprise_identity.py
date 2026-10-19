"""Authoritative ownership and request-local active-unit selection.

The account owns a company; the HTTP request chooses one of its trading units.
Selection is never persisted on the account, so independent tabs cannot change
one another's actor. Password rotation updates the whole company's room grant.
"""
from .room import token_hash
from hmac import compare_digest


def owned_units(room, rid, account, token):
    digest = token_hash(token)
    matched = tuple(s.id for s in room.seats.values()
                    if s.token_digest and compare_digest(s.token_digest, digest))
    assignment = account.get('room_assignments', {}).get(rid)
    if assignment is None and account.get('room_id') == rid:
        assignment = account
    assignment = assignment or {}
    assigned = assignment.get('seat_id')
    portfolio_id = assignment.get('portfolio_id')
    if portfolio_id:
        portfolio = room.generation_portfolios.get(portfolio_id)
        if (portfolio is None or assigned not in portfolio.unit_ids
                or any(not room.seats[u].is_human for u in portfolio.unit_ids)):
            raise PermissionError('企业交易单元分配记录不一致')
        expected = portfolio.unit_ids
        if matched and set(matched) != set(expected):
            raise PermissionError('企业交易单元授权不完整')
        return expected
    if len(matched) > 1:
        portfolio = next((p for p in room.generation_portfolios.values() if set(p.unit_ids) == set(matched)), None)
        if portfolio is None:
            raise PermissionError('多个交易单元缺少企业归属记录')
        return portfolio.unit_ids
    if matched:
        return matched
    if assigned in room.seats and room.seats[assigned].is_human:
        return (assigned,)
    return ()


def select_unit(units, requested=None):
    if requested is not None and (not isinstance(requested, str) or requested not in units):
        raise PermissionError('本账号无权操作此交易单元')
    return requested if requested is not None else (units[0] if units else None)


def rotate_units(room, units, token):
    digest = token_hash(token)
    for unit in units:
        room.seats[unit].token_digest = digest
    owned = set(units)
    for command in room.commands:
        if command.get('type') == 'join' and command.get('seat_id') in owned:
            command['token_digest'] = digest


def record_assignment(account, rid):
    account.setdefault('room_assignments', {})[rid] = {
        'seat_id': account['seat_id'], 'portfolio_id': account.get('portfolio_id')}
