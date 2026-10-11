"""Contract-market projection across clock/calendar/month boundaries."""
from datetime import date
from types import SimpleNamespace
import unittest

from arena.world_api import market_state


class MarketAvailabilityTests(unittest.TestCase):
    def room(self, **values):
        return SimpleNamespace(finished=values.get("finished", False),
            started=values.get("started", True),
            clock=SimpleNamespace(phase=values.get("phase", "trading"), running=False),
            rules=SimpleNamespace(trading_weekdays_only=True),
            trading_day=values.get("day", date(2026, 11, 2)),
            earliest_delivery=values.get("earliest", date(2026, 11, 4)))

    def test_pausing_time_keeps_legitimate_market_open(self):
        self.assertEqual(market_state(self.room()), "open")

    def test_market_calendar_does_not_claim_month_end_or_weekend_is_open(self):
        self.assertEqual(market_state(self.room(day=date(2026, 10, 30), earliest=None)), "no_delivery_window")
        self.assertEqual(market_state(self.room(day=date(2026, 11, 1))), "non_trading_day")

    def test_physical_and_terminal_states_take_precedence_over_calendar(self):
        for phase in ("delivery", "review"):
            with self.subTest(phase=phase):
                self.assertEqual(market_state(self.room(phase=phase, earliest=None)), phase)
        self.assertEqual(market_state(self.room(started=False)), "waiting")
        self.assertEqual(market_state(self.room(finished=True, phase="review")), "completed")


if __name__ == "__main__":
    unittest.main()
