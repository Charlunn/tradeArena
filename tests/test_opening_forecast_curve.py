"""Opening-book acceleration must retain the old monetary/volume rounding."""
import unittest
from datetime import date
from arena.production import ProductionModel,profiles
from tests.test_shared_physical import tiny_room

class OpeningCurveTests(unittest.TestCase):
    def test_curve_matches_all_legacy_hourly_rounding(self):
        for profile in profiles():
            for factor in (.07,1.,3.):
                model=ProductionModel(profile,'iot',42,load_factor=factor)
                for day in (date(2026,1,12),date(2026,8,12),date(2026,10,12)):
                    for mode in ('normal','avoid_peak','catch_up'):
                        model.plans[day]=mode;model.recovery_targets[day]=20
                        self.assertEqual(model.baseline_curve(day),tuple(model.baseline_hourly(day,h) for h in range(24)))

    def test_build_drops_temporary_cache_and_preserves_callback(self):
        room=tiny_room(horizon_days=1)
        before=room._initial_contract_forecast('load_cement_002',room.start_day,12)
        book=room.contract_book
        self.assertFalse(hasattr(room,'_opening_baseline_cache'))
        self.assertEqual(room._initial_contract_forecast('load_cement_002',room.start_day,12),before)
        self.assertIs(book,room.contract_book)

if __name__=='__main__':unittest.main()
