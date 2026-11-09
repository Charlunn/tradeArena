import unittest
from scripts.check_coverage_participation import build, run

class CoverageParticipationTests(unittest.TestCase):
    def test_zero_cap_has_no_initial_exposure(self):
        room=build(73,0.)
        self.assertTrue(all(not any(r['quantity_mwh']) for r in room.contract_book.records))

    def test_cap_does_not_change_default_rules(self):
        self.assertEqual(build(73,0.).rules.initial_user_contract_ratio,0.)
        self.assertEqual(build(73,.8).rules.initial_user_contract_ratio,.8)

    def test_extra_buyer_is_distinct_direct_participant(self):
        baseline=build(73,.8); added=build(73,.8,True)
        self.assertEqual(len(added.roster),len(baseline.roster)+1)
        actor=added.participants['load_cement_003']
        self.assertEqual(actor.side,'buy');self.assertIsNone(actor.retailer_id)
        self.assertEqual(len({p.id for p in added.roster}),len(added.roster))

    def test_control_retains_quiet_market_and_zero_cap_creates_real_buying(self):
        quiet=run(73,.8); zero=run(73,0.)
        self.assertEqual(quiet['orders_by_side'].get('buy',0),0)
        self.assertEqual(quiet['trades'],0)
        self.assertGreater(zero['orders_by_side'].get('buy',0),0)
        self.assertGreater(zero['trades'],0)
        self.assertEqual(quiet['physical_hash'],zero['physical_hash'])
