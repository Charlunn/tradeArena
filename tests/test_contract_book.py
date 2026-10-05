from datetime import date
from types import SimpleNamespace
from copy import deepcopy
import unittest

from arena.contract_book import SyntheticContractBook


def roster():
    return [
        SimpleNamespace(id="g1", kind="generator", archetype="wind"),
        SimpleNamespace(id="g2", kind="generator", archetype="wind"),
        SimpleNamespace(id="u1", kind="industrial", archetype="steel"),
        SimpleNamespace(id="u2", kind="retailer", archetype="retail"),
        SimpleNamespace(id="client", kind="retail_customer", archetype="steel"),
    ]


def book(callback=lambda actor, day, hour: 10.0, seed=1):
    return SyntheticContractBook(roster(), seed, date(2025, 1, 1), date(2025, 1, 31),
                                 callback, .5, .2, .1, .3)


def trade(i, buyer, seller, q, p, day="2025-01-01", hour=0):
    return {"id": i, "buyer_id": buyer, "seller_id": seller,
            "delivery_day": day, "period": hour, "quantity_mwh": q, "price": p}


class SyntheticContractBookTests(unittest.TestCase):
  def test_synthetic_terms_are_paired_and_month_is_horizon_fixed(self):
    actual = {"value": 10.0}
    calls = []
    def forecast(actor, day, hour):
        calls.append((actor, day, hour))
        return actual["value"]
    a = book(callback=forecast, seed=2)
    b = book(callback=lambda actor, day, hour: 10.0, seed=2)
    assert len(a.records) == 4 * 31
    assert all(r["state"] == "confirmed_synthetic" and r["synthetic_input"] for r in a.records)
    assert all(0 <= r["coverage_fraction"] <= .5 for r in a.records)
    # Deterministic coverage varies across participants and spans partial/full coverage.
    coverage = {r["actor_id"]: r["coverage_fraction"] for r in a.records[:4]}
    assert len(set(coverage.values())) > 1
    assert min(coverage.values()) == 0
    assert a.records == b.records
    assert all(a.terms(actor, "2025-01-01", 0) == b.terms(actor, "2025-01-01", 0)
               for actor in ("g1", "g2", "u1", "u2", a.counterparty))
    for h in range(24):
        assert abs(sum(v[h] for v in a.day_quantities("2025-01-01").values())) < 1e-9
        assert abs(sum(a.terms(actor, "2025-01-01", h)[1]
                       for actor in ("g1", "g2", "u1", "u2", a.counterparty))) < 1e-7
    self.assertGreater(a.terms("u2", "2025-01-01", 0)[1], 0)
    self.assertLess(a.terms("g1", "2025-01-01", 0)[1], 0)
    self.assertTrue(a.manifest["finite_opening_portfolio"])
    self.assertGreater(a.manifest["fixed_gross_mwh_bound"], 0)
    self.assertIsInstance(a.manifest, dict)
    # Forecast is captured once for every month slot; later actuals/plans cannot affect it.
    before = a.records
    assert len(calls) == 4 * 31 * 24
    actual["value"] = 9999.0
    assert before == a.records


  def test_reference_weighting_scope_eligibility_omit_and_prefix_reset(self):
    b = book(callback=lambda actor, day, hour: 0.0)
    trades = [trade(1, "u1", "g1", 2, .1),
              trade(2, "u2", "g2", 6, .26),
              trade(3, "client", "g1", 100, .2),
              trade(4, "g1", "u1", 100, .2)]
    ref = b.reference("u1", "2025-01-01", 0, trades)
    assert ref["price_yuan_per_kwh"] == .22
    assert ref["numerator_yuan"] == 1760
    assert ref["quantity_mwh"] == 8
    assert ref["sample_count"] == 2
    assert ref["scope"] == "calendar_month_hour"
    assert ref["algorithm_version"] == "gross-one-way-v1"
    assert ref["version"] == "gross-one-way-v1:4:provisional"
    assert b.reference("u1", "2025-01-01", 0, trades, final=True)["version"] == "gross-one-way-v1:4:final"
    assert b.reference("u2", "2025-01-15", 0, trades)["price_yuan_per_kwh"] == .22
    gen = b.reference("g1", "2025-01-01", 0, trades)
    assert gen["quantity_mwh"] == 8
    assert gen["price_yuan_per_kwh"] == .22
    no_other_day = b.reference("g1", "2025-01-02", 0, trades)
    assert no_other_day["price_yuan_per_kwh"] is None
    omit = b.reference("u1", "2025-01-01", 0, trades, omit_trade=trades[0])
    assert omit["price_yuan_per_kwh"] == .26
    assert b.reference("u1", "2025-01-01", 0, trades[:1])["price_yuan_per_kwh"] == .1
    assert b.reference("u1", "2025-01-01", 0, trades)["price_yuan_per_kwh"] == .22
    # Repeated reads are idempotent and an empty book yields None.
    assert b.reference("u1", "2025-01-01", 0, trades) == ref
    assert b.reference("u1", "2025-02-01", 0, [])["price_yuan_per_kwh"] is None


  def test_opening_records_seed_reference_and_add_trade_gross(self):
    b = book(seed=2)
    day = date(2025, 1, 1)
    opening = [r for r in b.records if r["buyer_id"] != b.counterparty]
    q0 = sum(r["quantity_mwh"][0] for r in opening)
    n0 = sum(r["quantity_mwh"][0] * r["price_yuan_per_kwh"][0] * 1000
             for r in opening)
    # Add a hand-computable 2 MWh at 0.10 yuan/kWh to the confirmed opening pool.
    trades = [trade(9, "u1", "g1", 2, .1)]
    ref = b.reference("u1", day, 0, trades)
    self.assertAlmostEqual(ref["quantity_mwh"], q0 + 2)
    self.assertAlmostEqual(ref["numerator_yuan"], n0 + 200)
    self.assertAlmostEqual(ref["price_yuan_per_kwh"], (n0 + 200) / ((q0 + 2) * 1000))
    self.assertGreater(ref["sample_count"], 1)

  def test_duplicate_trade_id_counts_once(self):
    b = book(callback=lambda actor, day, hour: 0.0)
    t = trade(1, "u1", "g1", 2, .1)
    ref = b.reference("u1", "2025-01-01", 0, [t, dict(t)])
    self.assertEqual(ref["quantity_mwh"], 2)
    self.assertEqual(ref["sample_count"], 1)

  def test_deepcopy_shares_frozen_opening_and_isolates_reference_cache(self):
    original = book(callback=lambda actor, day, hour: 0.0)
    clone = deepcopy(original)
    first = trade(21, "u1", "g1", 2, .1)
    second = trade(22, "u2", "g2", 6, .26)
    empty_original = original.reference("u1", "2025-01-01", 0, [])
    clone.reference("u1", "2025-01-01", 0, [first])
    combined = clone.reference("u1", "2025-01-01", 0, [first, second])
    self.assertEqual(combined["price_yuan_per_kwh"], .22)
    clone.reference("u1", "2025-01-01", 0, [first])  # historical prefix reset
    omitted = clone.reference("u1", "2025-01-01", 0, [first], omit_trade=first)
    self.assertIsNone(omitted["price_yuan_per_kwh"])
    self.assertEqual(original.reference("u1", "2025-01-01", 0, []), empty_original)
    self.assertEqual(original.reference("u1", "2025-01-01", 0, [first])["quantity_mwh"], 2)

    record = original.records[0]
    with self.assertRaises(TypeError):
        record["state"] = "changed"
    with self.assertRaises(TypeError):
        record["quantity_mwh"][0] = 123
    term_count = len(original._terms)
    self.assertEqual(original.terms("unknown", "2025-01-01", 0), (0.0, 0.0))
    self.assertEqual(len(original._terms), term_count)
    exported_manifest = original.manifest
    exported_manifest["origin"] = "changed"
    self.assertEqual(original.manifest["origin"], "historical_synthetic_registered_portfolio")

  def test_invalid_prices_are_excluded_and_counted(self):
    b = book(callback=lambda actor, day, hour: 0.0)
    samples = [trade(1, "u1", "g1", 1, .2),
               trade(2, "u1", "g1", 1, .31),
               trade(3, "u1", "g1", float("nan"), .2)]
    ref = b.reference("u1", "2025-01-01", 0, samples)
    self.assertEqual(ref["price_yuan_per_kwh"], .2)
    self.assertEqual(ref["sample_count"], 1)
    self.assertEqual(ref["invalid_sample_count"], 2)

    # Fallback validity is bounded below by zero, independently of the opening
    # synthetic quote floor: a positive 0.05 remains a valid reference sample.
    lower_floor_book = SyntheticContractBook(
        roster(), 7, date(2025, 1, 1), date(2025, 1, 31),
        lambda actor, day, hour: 0.0, .5, .2, .08, .3)
    low_positive = lower_floor_book.reference(
        "u1", "2025-01-01", 0, [trade(8, "u1", "g1", 2, .05)])
    self.assertEqual(low_positive["price_yuan_per_kwh"], .05)
    self.assertEqual(low_positive["quantity_mwh"], 2)
