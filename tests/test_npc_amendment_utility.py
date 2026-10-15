"""Regression for real order preservation under the same fill assumptions."""
from dataclasses import replace
from datetime import date, timedelta
from types import SimpleNamespace
import unittest

from arena.config import load_rules_for_date
from arena.core import Market
from arena.npc_controller import _declaration, _revise_plan
from arena.npc_schedule import EnterpriseProfile, EnterpriseState
from arena.npc_utility import score_hedge
from arena.spot_rules import load_spot_rules_for_date


class AmendmentUtilityTests(unittest.TestCase):
    def fixture(self, references, max_actions=700):
        today = date(2026, 10, 14)
        day = today + timedelta(days=2)
        actor = 'test_buyer'
        rules = replace(load_rules_for_date(today), max_monthly_actions=max_actions)
        market = Market(rules, today)
        room = SimpleNamespace(
            seed=73, rules=rules, spot_rules=load_spot_rules_for_date(today),
            market=market, trading_day=today, start_day=today, month_end=day,
            physical=SimpleNamespace(step=40, events=[], forecast=lambda n: {"issued_step":40,"points":[]}),
            day_ahead_results={},
            participants={actor: SimpleNamespace(side='buy', kind='industrial', archetype='cement')},
            contract_book=SimpleNamespace(terms=lambda *args: (0., 0.)),
            planned_meter_hourly=lambda a, d, h: 10. if h in references else 0.,
            _position=lambda *args: 0.,
            _public_hour_price_reference=lambda h: references.get(h,.08),
            _validate_position=lambda *args: None,
            trace=lambda *args: None,
        )
        profile = EnterpriseProfile('active', .9, 8, 4, 0)
        state = EnterpriseState(actor)
        state.attempted_maturities.add(day.isoformat())
        return room, actor, day, profile, state

    def test_does_not_replace_better_old_hedge_just_because_reference_moved(self):
        room, actor, day, profile, state = self.fixture({0: .30})
        assessment = {}
        proposal = _declaration(room, actor, day, 0, profile, 100,
                                replacing=True, assessment=assessment)
        old = room.market.submit(actor, 'buy', day, 0, .10, 10.)
        obs = assessment['observation']
        old_obs = replace(obs, contracts_mwh=(2.5,) * 4, contract_values_yuan=(250.,) * 4)
        old_value = score_hedge(old_obs, 0., room.spot_rules).objective_yuan
        new_value = score_hedge(obs, proposal['quantity_mwh'], room.spot_rules).objective_yuan
        self.assertAlmostEqual(new_value - old_value, 1840.)
        events = list(room.market.events)
        self.assertEqual(_revise_plan(room, actor, (day,), profile, state, 99), 0)
        self.assertEqual(old.status, 'open')
        self.assertEqual(room.market.events, events)
        self.assertEqual(room.market.actions_used(actor), 1)
        self.assertEqual(state.revisions, {})

    def test_better_price_can_replace_and_consumes_cancel_plus_submit(self):
        room, actor, day, profile, state = self.fixture({0: .18})
        old = room.market.submit(actor, 'buy', day, 0, .284, 10.)
        self.assertEqual(_revise_plan(room, actor, (day,), profile, state, 99), 1)
        self.assertEqual(old.status, 'cancelled')
        replacement = list(room.market.orders.values())[-1]
        self.assertLess(replacement.price, old.price)
        self.assertEqual(replacement.status, 'open')
        self.assertEqual(room.market.actions_used(actor), 3)

    def test_retained_good_old_plan_does_not_hide_later_improvement(self):
        room, actor, day, profile, state = self.fixture({0: .30, 1: .18})
        retained = room.market.submit(actor, 'buy', day, 0, .10, 10.)
        changed = room.market.submit(actor, 'buy', day, 1, .284, 10.)
        self.assertEqual(_revise_plan(room, actor, (day,), profile, state, 99), 1)
        self.assertEqual(retained.status, 'open')
        self.assertEqual(changed.status, 'cancelled')
        self.assertEqual(list(room.market.orders.values())[-1].period, 1)
        self.assertEqual(room.market.actions_used(actor), 4)

    def test_failed_replacement_preserves_old_order_events_and_budget(self):
        room, actor, day, profile, state = self.fixture({0: .18}, max_actions=2)
        old = room.market.submit(actor, 'buy', day, 0, .284, 10.)
        events = list(room.market.events)
        # Deliberately stale external budget; the real market rejects the submit.
        self.assertEqual(_revise_plan(room, actor, (day,), profile, state, 2), 0)
        self.assertEqual(old.status, 'open')
        self.assertEqual(room.market.events, events)
        self.assertEqual(room.market.actions_used(actor), 1)
        self.assertEqual(state.revisions, {})


if __name__ == '__main__':
    unittest.main()
