"""Regression boundaries for synthetic baseline joint-distribution diagnostics."""
from collections import Counter
from datetime import date
import unittest

from scripts.check_joint_market import build_case, opening_joint, policy_side, run_case


class JointMarketTests(unittest.TestCase):
    def test_joint_opening_includes_both_sides_and_excludes_physical_clients(self):
        room = build_case(composition='mixed', days=3)
        rows = {r['actor']: r for r in opening_joint(room)}
        self.assertIn('vpp_001', rows)
        self.assertEqual(rows['vpp_001']['side'], 'both')
        self.assertIn('retailer_001', rows)
        self.assertEqual(len(rows['retailer_001']['client_ids']), 2)
        self.assertIn('gen_solar_001', rows)
        self.assertNotIn('load_food_processing_010', rows)
        self.assertNotIn('load_food_processing_002', rows)

    def test_mixed_roster_has_exactly_one_wholesale_owner_per_client(self):
        room = build_case(composition='mixed', days=3)
        owners = Counter(c for p in room.roster for c in p.client_ids)
        clients = {p.id: p for p in room.roster if p.kind == 'retail_customer'}
        self.assertEqual(set(owners), set(clients))
        self.assertTrue(all(n == 1 for n in owners.values()))
        for owner in room.roster:
            for client in owner.client_ids:
                self.assertEqual(clients[client].retailer_id, owner.id)
                self.assertFalse(clients[client].claimable)
        self.assertEqual(len({p.id for p in room.roster}), len(room.roster))

    def test_vpp_direction_is_hourly_not_static_both_or_wait_intent_default(self):
        for hour in range(24):
            observation = {'seat': {'kind': 'vpp', 'side': 'both'}, 'period': hour}
            self.assertEqual(policy_side(observation), 'sell' if 18 <= hour <= 22 else 'buy')
        self.assertEqual(policy_side({'seat': {'kind': 'industrial', 'side': 'buy'}, 'period': 19}), 'buy')

    def test_global_cap_applies_to_sellers_and_buyers_without_mutating_default(self):
        low = build_case(cap=.4, days=3); normal = build_case(cap=.8, days=3)
        small = {r['actor']: r for r in opening_joint(low)}
        large = {r['actor']: r for r in opening_joint(normal)}
        for actor in small:
            self.assertAlmostEqual(large[actor]['opening_unsigned_mwh'], 2*small[actor]['opening_unsigned_mwh'])
        self.assertTrue(any(r['kind'] == 'generator' and r['opening_unsigned_mwh'] > 0 for r in small.values()))
        self.assertEqual(build_case(days=3).rules.initial_user_contract_ratio, .8)

    def test_actual_decision_audit_is_observer_neutral_and_uses_trading_dates(self):
        args = {'seed': 42, 'days': 3}
        observed = run_case(**args); control = run_case(**args, record_decisions=False)
        for key, value in observed['snapshot']['components'].items():
            if key != 'original_audit':
                self.assertEqual(value, control['snapshot']['components'][key], key)
        self.assertGreater(observed['total_trades'], 0)
        self.assertEqual(observed['daily'][0]['trades'], observed['total_trades'])
        self.assertEqual(observed['daily'][2]['trades'], 0)
        self.assertEqual(observed['daily'][2]['physical_intervals'], 96)
        self.assertTrue(any(r['kind'] == 'vpp' for r in observed['decisions']))

    def test_month_boundary_closes_ineligible_windows(self):
        result = run_case(seed=73, composition='mixed', start=date(2026, 10, 29), days=8, resume=True, replay=True)
        self.assertEqual([r['eligible_trading_day'] for r in result['daily']], [True, False, False, False, True, True, False, False])
        self.assertEqual(sum(r['physical_intervals'] for r in result['daily']), 768)
        self.assertEqual({r[2] for r in result['actions_by_actor_month']}, {10, 11})
        self.assertGreater(result['daily'][4]['decision_count'], 0)
        self.assertTrue(result['checks']['midpoint_restore'])
        self.assertTrue(result['checks']['final_replay'])

    def test_seven_day_mixed_restore_continuation_equals_uninterrupted(self):
        original = run_case(composition='mixed')
        restored = run_case(composition='mixed', resume=True, replay=True)
        self.assertEqual(original['snapshot'], restored['snapshot'])
        self.assertEqual(original['original_quote_decisions'], restored['original_quote_decisions'])
        self.assertEqual(original['eligible_trade_days'], 5)
        self.assertEqual(len(original['daily']), 7)
        self.assertTrue(all(len(r['actors']) == 9 for r in original['daily']))


if __name__ == '__main__':
    unittest.main()
