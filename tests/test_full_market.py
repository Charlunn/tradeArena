"""Avoid counting wait/rejections or registration as executed activity."""
from copy import deepcopy
from datetime import date
import unittest

from scripts.check_full_market import acceptance_slots, build_full_case, summarize


def record(side='buy', action='submit', accepted=True, delivery='2026-11-11', hour=8, price=.2, book=()):
    return {'seat_id': side+'-actor', 'trading_day': '2026-11-09',
        'intent': {'side': side, 'action': action, 'price': price},
        'outcome': {'accepted': accepted},
        'observation': {'delivery_day': delivery, 'period': hour, 'public_book_top': list(book)}}


class FullMarketDiagnosticsTests(unittest.TestCase):
    def test_wait_and_rejected_submit_are_not_accepted_liquidity(self):
        rows = [record(), record('sell', action='wait'), record('sell', accepted=False)]
        result = acceptance_slots(rows)
        self.assertEqual(result['accepted_submit_count'], 1)
        self.assertEqual(result['delivery_hour_slots'], {'buy': 1, 'sell': 0})
        self.assertEqual(result['common_delivery_hour_slots'], 0)

    def test_common_hour_does_not_imply_common_delivery_slot(self):
        result = acceptance_slots([record(), record('sell', delivery='2026-11-12')])
        self.assertEqual(result['common_hours'], [8])
        self.assertEqual(result['common_delivery_hour_slots'], 0)

    def test_slot_overlap_does_not_imply_visible_or_crossing_liquidity(self):
        result = acceptance_slots([record(), record('sell', price=.25,
            book=({'side': 'buy', 'price': .2},))])
        self.assertEqual(result['common_delivery_hour_slots'], 1)
        self.assertEqual(result['pre_submit_public_book'], {'no_visible_opposite': 1, 'visible_non_crossing': 1})

    def test_best_price_and_crossing_use_correct_side(self):
        result = acceptance_slots([
            record(book=({'side': 'sell', 'price': .2}, {'side': 'sell', 'price': .25})),
            record('sell', book=({'side': 'buy', 'price': .15}, {'side': 'buy', 'price': .2}))])
        self.assertEqual(result['pre_submit_public_book'], {'visible_crossing': 2})

    def test_full_builder_keeps_default_economy_and_bounded_attendance(self):
        room = build_full_case(days=3)
        self.assertEqual(len(room.roster), 1350)
        self.assertEqual(sum(p.claimable for p in room.roster), 1040)
        self.assertEqual(len(room._active_ai()), 104)
        self.assertEqual(room.rules.initial_user_contract_ratio, .8)
        self.assertEqual(room.rules.max_monthly_actions, 700)
        self.assertFalse(room.physical_options['npc_production_plans'])
        self.assertEqual(room.physical_options['npc_attention_protocol'], 'staggered-baseline-v1')
        self.assertEqual(room.seed, 73)
        self.assertEqual(room.training_end_day, date(2026, 11, 11))
        self.assertFalse(any(s.is_human for s in room.seats.values()))


if __name__ == '__main__':
    unittest.main()
