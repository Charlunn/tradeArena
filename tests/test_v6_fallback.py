from datetime import date
import unittest

from arena.config import load_rules_for_date
from arena.core import Market
from arena.settlement import V6VolumeDifferenceSettlement
from arena.spot_rules import load_spot_rules_for_date


DAY = date(2026, 9, 3)


class V6FallbackTests(unittest.TestCase):
    def setUp(self):
        self.market = Market(load_rules_for_date(DAY), date(2026, 9, 1))
        self.count = self.market.rules.periods_per_day * self.market.rules.points_per_period
        self.rules = load_spot_rules_for_date(DAY)

    def settle(self, subject, meter, contract, spot, **kwargs):
        quantities = [contract] * 24 if contract is not None else None
        return V6VolumeDifferenceSettlement(self.rules, subject).settle(
            self.market, "subject", DAY, [spot] * self.count, [meter] * self.count,
            base_contract_mwh=quantities, with_point_rows=True, **kwargs)

    def test_four_recovery_directions_use_reference_spread(self):
        # Each period's 1 MWh is four 0.25 MWh points. The V6 user
        # over band is 5%; the generator under band is 10% with lambda .9.
        cases = [
            ("user", .10, 1.0, .30, 1320.0),
            ("user", .40, 1.0, .10, 1320.0),
            ("generator", -.10, -1.0, .10, 1320.0),
            ("generator", -.40, -1.0, .30, 1080.0),
        ]
        for subject, meter, contract, spot, expected in cases:
            with self.subTest(subject=subject, meter=meter):
                result = self.settle(subject, meter, contract, spot,
                    base_contract_price=-.2,
                    fallback_references=[{"price_yuan_per_kwh": .20}] * self.count)
                self.assertAlmostEqual(result.recovery_charge_yuan, expected)
                self.assertEqual(result.point_rows[0]["price_source"], "reference")

    def test_missing_reference_is_pending_but_zero_exposure_is_known(self):
        pending = self.settle("user", .10, None, .30)
        self.assertIsNone(pending.point_rows[0]["contract_price_yuan_per_kwh"])
        self.assertEqual(pending.point_rows[0]["settlement_status"], "pending_reference")
        self.assertTrue(pending.point_rows[0]["recovery_pending"])
        self.assertEqual(pending.recovery_charge_yuan, 0)
        self.assertEqual(pending.settlement_status, "pending_reference")
        self.assertEqual(pending.pending_reference_points, 96)
        self.assertIn("known subtotal", pending.point_rows[0]["recovery_note"])

        exact = self.settle("user", .25, 1.0, .30)
        self.assertEqual(exact.point_rows[0]["settlement_status"], "not_required")
        self.assertEqual(exact.pending_reference_points, 0)
        hydro = self.settle("exempt_generator", -.10, -1.0, .10)
        self.assertEqual(hydro.point_rows[0]["settlement_status"], "not_required")

    def test_invalid_own_price_uses_reference_without_changing_signed_cash(self):
        # Contract cash is 0.50 yuan/kWh, above the configured 0.40 bound.
        # The fallback drives recovery at .20; contract adjustment stays 500 yuan.
        result = self.settle("user", .10, 1.0, .30,
            base_contract_price=.50,
            fallback_references=[{"price_yuan_per_kwh": .20}] * self.count,
            max_contract_price=.40)
        self.assertEqual(result.point_rows[0]["price_source"], "reference")
        self.assertEqual(result.point_rows[0]["contract_adjustment_yuan"], 125.0)
        self.assertAlmostEqual(result.contract_adjustment_yuan, 12000.0)

    def test_valid_own_price_wins_and_reference_metadata_is_reported(self):
        result = self.settle("user", .10, 1.0, .30,
            base_contract_price=.25,
            fallback_references=[{"price_yuan_per_kwh": .10, "scope": "uniform",
                                  "version": "r3", "as_of_trade_count": 7}] * self.count)
        row = result.point_rows[0]
        self.assertEqual(row["price_source"], "own_contract")
        self.assertAlmostEqual(row["contract_price_yuan_per_kwh"], .25)
        self.assertEqual(row["reference_scope"], "uniform")
        self.assertEqual(row["reference_version"], "r3")
        self.assertEqual(row["reference_as_of_trade_count"], 7)

    def test_bounds_allow_one_trillionth_and_reject_larger_overrun(self):
        refs = [{"price_yuan_per_kwh": 284.00000000006}] * self.count
        accepted = self.settle("user", .10, 1.0, .30,
                               base_contract_price=-.2,
                               fallback_references=refs, max_contract_price=284.0)
        self.assertEqual(accepted.point_rows[0]["price_source"], "reference")
        rejected = self.settle("user", .10, 1.0, .30,
            base_contract_price=-.2,
            fallback_references=[{"price_yuan_per_kwh": 284.000000001}] * self.count,
            max_contract_price=284.0)
        self.assertEqual(rejected.point_rows[0]["price_source"], "missing_reference")
        self.assertEqual(rejected.settlement_status, "pending_reference")


if __name__ == "__main__":
    unittest.main()
