import unittest
from scripts.check_coverage_participation import build, run

class CoverageParticipationTests(unittest.TestCase):
    def test_opening_buyers_include_bidirectional_vpp_with_scope(self):
        result=run(73,.8)
        buyers={row['actor']:row for row in result['opening_buyers']}
        self.assertEqual(set(buyers),{'load_cement_002','vpp_001'})
        self.assertEqual(buyers['load_cement_002']['kind'],'industrial')
        self.assertEqual(buyers['load_cement_002']['permitted_side'],'buy')
        self.assertEqual(buyers['vpp_001']['kind'],'vpp')
        self.assertEqual(buyers['vpp_001']['permitted_side'],'both')
        self.assertEqual(buyers['vpp_001']['role'],'bidirectional_buyer_seller')
        self.assertGreater(buyers['vpp_001']['forecast_mwh'],0)
        self.assertAlmostEqual(buyers['vpp_001']['initial_coverage'],
            buyers['vpp_001']['initial_mwh']/buyers['vpp_001']['forecast_mwh'])
        self.assertEqual(result['coverage_intervention_scope'],'all_opening_buyers_and_sellers')
        self.assertIn('does not isolate buyer',result['physical_hash_scope'])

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
