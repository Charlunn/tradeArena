import unittest
from unittest.mock import patch

from arena.training_clock import TrainingClock


class TrainingClockTests(unittest.TestCase):
    def test_strict_options_and_minimum_windows(self):
        for options in ({"mode": "fast"}, {"trading_seconds": True}, {"trading_seconds": 59},
                        {"delivery_seconds_per_step": 1.9}, {"delivery_seconds_per_step": float("nan")},
                        {"unexpected": 1}):
            with self.subTest(options=options), self.assertRaises(ValueError):
                TrainingClock.from_options(options)
        clock = TrainingClock.from_options({"mode": "timed", "trading_seconds": 60})
        clock.begin()
        self.assertEqual(clock.step_seconds, 3)

    def test_no_catchup_and_single_due(self):
        clock = TrainingClock("timed", 60)
        with patch("arena.training_clock.monotonic", return_value=100):
            clock.begin()
        self.assertFalse(clock.due(102))
        self.assertTrue(clock.due(10000))
        self.assertFalse(clock.due(10000))
        self.assertEqual(clock.remaining_seconds, 3)

    def test_pause_resume_remaining_and_restart(self):
        clock = TrainingClock("timed", 60)
        with patch("arena.training_clock.monotonic", return_value=100):
            clock.begin()
        clock.pause(101)
        self.assertEqual(clock.remaining_seconds, 2)
        clock.resume(200)
        self.assertFalse(clock.due(201))
        with patch("arena.training_clock.monotonic", return_value=201):
            raw = clock.export()
        restored = TrainingClock.restore(raw)
        self.assertFalse(restored.running)
        self.assertEqual(restored.remaining_seconds, 1)
        self.assertFalse(restored.due(9999999))

    def test_phase_boundary_pauses_without_changing_same_phase(self):
        clock = TrainingClock("timed")
        clock.begin()
        clock.sync("trading", 19)
        self.assertTrue(clock.running)
        self.assertEqual(clock.simulated_trading_time, "14:45")
        clock.sync("delivery", 20)
        self.assertFalse(clock.running)
        self.assertEqual(clock.simulated_trading_time, "15:00")
        self.assertEqual(clock.remaining_seconds, 5)
        clock.sync("review", 20)
        self.assertIsNone(clock.remaining_seconds)
        with self.assertRaises(ValueError):
            clock.resume()

    def test_corrupt_checkpoint_rejected(self):
        clock = TrainingClock(); clock.begin()
        raw = clock.export(); raw["remaining_seconds"] = 100000
        with self.assertRaises(ValueError):
            TrainingClock.restore(raw)
        for phase, step in (("waiting", 1), ("trading", 20), ("delivery", 0), ("review", 19)):
            raw = clock.export(); raw.update(phase=phase, trade_step=step)
            with self.subTest(phase=phase), self.assertRaises(ValueError):
                TrainingClock.restore(raw)


if __name__ == "__main__":
    unittest.main()
