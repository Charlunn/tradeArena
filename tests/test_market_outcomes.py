from dataclasses import replace
from datetime import date
from types import SimpleNamespace
import unittest
from arena.settlement import SettlementResult
from scripts.check_market_outcomes import validate_bill,vpp_point_rows,financial_outcomes,check_attendance,POINT_FIELDS

class Sequence(list):
    def iter_summaries(self):return iter(self)


def bill(**updates):
    b=SettlementResult('vpp_001',date(2026,11,9),70.,45.,120.,recovery_charge_yuan=5.,spot_only_yuan=100.)
    return replace(b,**updates)


class MarketOutcomeTests(unittest.TestCase):
    def test_daily_cash_components_are_not_spot_only_plus_contract_cash(self):
        self.assertEqual(validate_bill(bill()),0.)
        with self.assertRaises(AssertionError): validate_bill(bill(total_yuan=150.))

    def test_independent_rounding_allowed_but_material_gap_rejected(self):
        self.assertAlmostEqual(validate_bill(bill(total_yuan=120.01)),.01)
        with self.assertRaises(AssertionError):validate_bill(bill(total_yuan=120.03))

    def point(self):
        p=dict.fromkeys(POINT_FIELDS,0)
        p.update(day='2026-11-09',physical_cash_yuan=100.,contract_effect_yuan=15.,
            recovery_charge_yuan=5.,cash_yuan=120.,spot_cash_yuan=70.,contract_cash_yuan=45.,
            settlement_status='provisional',contract_price_source='own_contract')
        return p

    def test_vpp_exact_two_cash_identities(self):
        points=vpp_point_rows('vpp_001',bill(point_rows=(self.point(),)))
        self.assertEqual(points[0]['cash_yuan'],120.)
        p=self.point();p['physical_cash_yuan']=101
        with self.assertRaises(AssertionError):vpp_point_rows('vpp_001',bill(point_rows=(p,)))
        p=self.point();p['spot_cash_yuan']=71
        with self.assertRaises(AssertionError):vpp_point_rows('vpp_001',bill(point_rows=(p,)))

    def test_vpp_missing_or_unbalanced_points_rejected(self):
        with self.assertRaises(AssertionError):vpp_point_rows('vpp_001',bill())
        with self.assertRaises(AssertionError):vpp_point_rows('vpp_001',bill(point_rows=(self.point(),),total_yuan=119.))

    def test_status_pending_and_client_double_count_boundary(self):
        p=SimpleNamespace(claimable=True,kind='vpp',archetype='vpp',size='大型')
        room=SimpleNamespace(participants={'vpp_001':p,'client':SimpleNamespace(claimable=False)},
            settlements={'vpp_001':Sequence([bill(point_rows=(self.point(),),pending_reference_points=1,settlement_status='pending_reference')]),
                         'client':Sequence([bill(total_yuan=999)])},financial_finalized=False)
        r=financial_outcomes(room)
        self.assertEqual(r['summary']['actor_daily_bill_count'],1)
        self.assertEqual(r['summary']['pending_reference_points'],1)
        self.assertEqual(r['summary']['status_counts'],{'pending_reference':1})
        self.assertFalse(r['summary']['calendar_month_finalized'])

    def test_incomplete_and_empty_attendance_rejected(self):
        with self.assertRaises(AssertionError):check_attendance({'daily':[],'original_quote_decisions':[]})
        with self.assertRaises(AssertionError):check_attendance({'daily':[{'day':'2026-11-09','eligible_trading_day':True}],
                                                              'original_quote_decisions':[]})
        records=[{'trading_day':'2026-11-09','seat_id':str(i//24)} for i in range(2496)]
        result={'daily':[{'day':'2026-11-09','eligible_trading_day':True}],'original_quote_decisions':records}
        self.assertTrue(check_attendance(result)['passed'])
        result['original_quote_decisions']=records[24:]
        with self.assertRaises(AssertionError):check_attendance(result)

if __name__=='__main__':unittest.main()
