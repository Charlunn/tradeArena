"""Diagnostic-only rotation preserves deterministic fixed-budget boundaries."""
from datetime import date
import unittest
from unittest.mock import patch
from scripts.check_hour_rotation import (ORIGINAL_RNG, ORIGINAL_ORDERS, room_module,
    selected_hours, round_rng, hour_selection, attention_summary)


class HourRotationTests(unittest.TestCase):
    def test_original_repeats_eight_and_rotation_covers_twenty_four(self):
        for actor in ('gen_solar_001', 'load_cement_003', 'vpp_001'):
            day = date(2026, 11, 9)
            original = [selected_hours(actor, day, r, 'fixed') for r in (1, 2, 3)]
            rotating = [selected_hours(actor, day, r, 'rotating') for r in (1, 2, 3)]
            self.assertTrue(all(len(h) == 8 for h in original + rotating))
            self.assertEqual(len(set.union(*original)), 8)
            self.assertEqual(set.union(*rotating), set(range(24)))
            self.assertEqual(original[0], rotating[0])
            self.assertFalse(rotating[0] & rotating[1])

    def test_other_rng_namespaces_are_unchanged(self):
        for parts in ((73, 'actor', 'risk-profile'), (73, date(2026, 11, 9), 'activity'),
                      (73, 'actor', 12, 'maturity'), ('actor', date(2026, 11, 9), 'not-hours')):
            for r in (1, 2, 3):
                self.assertEqual(round_rng(r)(*parts).random(), ORIGINAL_RNG(*parts).random())

    def test_only_exact_hours_signature_is_rotated(self):
        args = ('actor', date(2026, 11, 9), 'hours')
        base = ORIGINAL_RNG(*args).randrange(3)
        for r in (1, 2, 3):
            self.assertEqual(round_rng(r)(*args).randrange(3), (base+r-1)%3)
        with self.assertRaises(AssertionError):
            round_rng(1)(*args).randrange(4)

    def test_context_restores_even_on_error(self):
        with self.assertRaises(RuntimeError):
            with hour_selection('rotating'):
                self.assertIsNot(room_module.TrainingRoom._legacy_ai_orders, ORIGINAL_ORDERS)
                raise RuntimeError('test interruption')
        self.assertIs(room_module.TrainingRoom._legacy_ai_orders, ORIGINAL_ORDERS)
        self.assertIs(room_module._rng, ORIGINAL_RNG)

    def test_default_is_unchanged_and_invalid_protocol_rejected(self):
        with hour_selection('fixed'):
            self.assertIs(room_module.TrainingRoom._legacy_ai_orders, ORIGINAL_ORDERS)
        with self.assertRaises(ValueError):
            with hour_selection('unknown'):
                pass
        with self.assertRaises(ValueError):
            selected_hours('actor', date(2026, 11, 9), 4, 'rotating')

    def test_attention_summary_checks_full_rounds_and_duplicates(self):
        records = []
        day = date(2026, 11, 9)
        for logical_round, point in ((1, 41), (2, 47), (3, 54)):
            for hour in selected_hours('actor', day, logical_round, 'rotating'):
                records.append({'trading_day': day.isoformat(), 'seat_id': 'actor',
                                'point': point, 'observation': {'period': hour}})
        self.assertEqual(attention_summary(records, 'rotating')['unique_hours_per_actor_day'], {24: 1})
        with self.assertRaises(AssertionError):
            attention_summary(records+[records[0]], 'rotating')
        with self.assertRaises(AssertionError):
            attention_summary(records[1:], 'rotating')


if __name__ == '__main__':
    unittest.main()
