"""Isolated VPP sell-cap experiment; never a default room-policy option.

Keep baseline direction, prices, risk, attendance, maturity and legal limits.
Only cap VPP sale exposure at its own ex-ante heterogeneous coverage target.
Compile a checked local method with three explicit edits rather than edit
the engine. Restore/replay require this same context; no room archive exported.
"""
import argparse
from contextlib import contextmanager
from dataclasses import replace
from decimal import Decimal, ROUND_FLOOR
from hashlib import sha256
import inspect
import json
import linecache
from math import fsum, isfinite
from pathlib import Path
import sys
import textwrap
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from arena.agents import AdaptiveAgent, OrderIntent
from scripts import check_market_outcomes as outcomes

hour = outcomes.hour
room_module = hour.room_module
PINNED_METHOD_SHA256 = 'f4bcd0a3bd9dadb22452cbaea732e27defe3e6bacf01d66c2c929d7b745e8c81'


def capped_gap(legacy_gap, position, forecast, coverage):
    """Gross permissible sell gap before own same-side working orders.

This is a candidate hedge preference, NOT a physical surplus or legal bound.
Negative signed net-load forecasts are allowed. No future observation enters.
"""
    if not all(isfinite(x) for x in (legacy_gap, position, forecast, coverage)):
        raise ValueError('nonfinite risk-cap input')
    if not 0 <= coverage <= 1:
        raise ValueError('coverage outside unit interval')
    return max(0., min(legacy_gap, position - forecast * coverage))


class CappedSeller(AdaptiveAgent):
    """Preserve baseline cancellation and quota semantics; round new size DOWN."""
    def decide(self, observation):
        if self.side != 'sell':
            raise ValueError('sell-only diagnostic adapter')
        intents = super().decide(observation)
        own = fsum(o.remaining_mwh for o in observation.book if o.own and o.side == 'sell')
        capacity = max(0., observation.private_expected_volume_mwh - own)
        maximum = float(Decimal(str(capacity)).quantize(Decimal('.001'), rounding=ROUND_FLOOR))
        result = []
        for intent in intents:
            if intent.action != 'submit':
                result.append(intent)
            else:
                quantity = min(intent.quantity_mwh, maximum)
                result.append(replace(intent, quantity_mwh=quantity) if quantity > 0 else OrderIntent(action='wait'))
        return result


def policy_factory(kind, side, *, margin, fraction):
    cls = CappedSeller if kind == 'vpp' and side == 'sell' else AdaptiveAgent
    return cls(side, margin=margin, fraction=fraction)


def candidate_method():
    original = hour.ORIGINAL_ORDERS
    source = inspect.getsource(original)
    if sha256(source.encode()).hexdigest() != PINNED_METHOD_SHA256:
        raise AssertionError('baseline method changed; review candidate before running')
    source = textwrap.dedent(source)
    marker = '            obs = Observation('
    assert source.count(marker) == 1
    source = source.replace(marker,
        '            if row.kind == "vpp" and side == "sell":\n'
        '                desired = _diagnostic_vpp_gap(desired, position, forecast, coverage)\n'+marker)
    marker = 'policy = AdaptiveAgent(side, margin=0., fraction=block)'
    assert source.count(marker) == 1
    source = source.replace(marker, 'policy = _diagnostic_vpp_policy(row.kind, side, margin=0., fraction=block)')
    marker = '            for intent in policy.decide(obs):'
    assert source.count(marker) == 1
    source = source.replace(marker,
        '            if row.kind == "vpp" and side == "sell":\n'
        '                evidence["vpp_risk_cap"] = {"target_mwh": forecast*coverage,\n'
        '                    "legacy_gap_mwh": position-self._baseline(seat_id, day, period)+forecast*.25,\n'
        '                    "capped_gap_mwh": desired,\n'
        '                    "own_working_sell_mwh": fsum(o.remaining_mwh for o in obs.book if o.own and o.side == "sell")}\n'+marker)
    filename = '<isolated-vpp-risk-cap-v1>'
    linecache.cache[filename] = (len(source), None, source.splitlines(True), filename)
    scope = {}
    # Function globals remain the live room module, including hour-selector RNG.
    exec(compile(source, filename, 'exec'), room_module.__dict__, scope)
    return scope['_legacy_ai_orders'], source


@contextmanager
def risk_cap(mode):
    if mode not in ('baseline', 'capped'):
        raise ValueError('unsupported VPP experiment mode')
    if mode == 'baseline':
        yield
        return
    method, _ = candidate_method()
    with patch.object(room_module, '_diagnostic_vpp_gap', capped_gap, create=True), \
         patch.object(room_module, '_diagnostic_vpp_policy', policy_factory, create=True), \
         patch.object(room_module.TrainingRoom, '_legacy_ai_orders', method), \
         patch.object(hour, 'ORIGINAL_ORDERS', method):
        yield


def run_case(mode, seed=42, scenario='normal', days=7, resume=True, replay=True):
    with risk_cap(mode):
        result = outcomes.run_case('rotating', seed, scenario, days, resume, replay)
    result['vpp_risk_cap'] = {'mode':mode, 'protocol':'isolated-vpp-risk-cap-v1',
        'default_policy_modified':False,
        'target':'forecast_mwh * unchanged actor-specific coverage',
        'constraint':'new sell quantity + own same-side working quantity <= max(0, min(legacy gap, position-target)), to floating-point tolerance',
        'boundary':'Existing quotes above a changed target follow original one-cancellation-per-assessment semantics; no target guarantee for pre-existing orders, changing forecasts or realized exposure. No direction change. No future actual prices.'}
    result['summary']['vpp_risk_cap'] = result['vpp_risk_cap']
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--mode', choices=('baseline','capped'), required=True)
    parser.add_argument('--seed', type=int, default=42)
    parser.add_argument('--scenario', choices=('normal','cloudy','outage'), default='normal')
    parser.add_argument('--days', type=int, default=7)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    summary = args.output.with_name(args.output.stem+'-summary.json')
    if args.output.exists() or summary.exists():
        raise FileExistsError('use fresh output paths')
    source = hour.full.joint.fixture.source_manifest(ROOT)
    paths = ('scripts/check_vpp_risk_cap.py','scripts/check_market_outcomes.py',
             'scripts/summarize_order_outcomes.py','scripts/check_hour_rotation.py',
             'scripts/check_full_market.py','scripts/check_joint_market.py','scripts/check_multiday_market.py')
    hashes = {p:sha256((ROOT/p).read_bytes()).hexdigest() for p in paths}
    _, generated = candidate_method()
    result = run_case(args.mode, args.seed, args.scenario, args.days)
    assert source == hour.full.joint.fixture.source_manifest(ROOT)
    assert hashes == {p:sha256((ROOT/p).read_bytes()).hexdigest() for p in paths}
    result.update(source=source, diagnostic_sha256=hashes, candidate_method=generated)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    hour.full.joint.fixture.write(args.output, result)
    hour.full.joint.fixture.write(summary, result['summary'])
    print(json.dumps({k:result['summary'][k] for k in ('seed','scenario','total_trades','total_traded_mwh','checks','financial_outcomes')}), flush=True)


if __name__ == '__main__':
    main()
