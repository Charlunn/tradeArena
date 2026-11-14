from dataclasses import replace
from datetime import date
import inspect
import unittest
from unittest.mock import patch
from arena.agents import AdaptiveAgent, Observation, VisibleOrder
from scripts.check_vpp_risk_cap import (capped_gap, CappedSeller, policy_factory,
    candidate_method, risk_cap, hour, room_module)


def observation(gap=.0016, book=()):
    return Observation(date(2026,11,9),date(2026,11,11),20,10.,700,(),.2,gap,.1,.4,
                       load_forecast_mwh=10.,book=book,max_order_quantity_mwh=100.)


class VppRiskCapTests(unittest.TestCase):
    def test_pinned_high_risk_example_stops_mechanical_sale(self):
        forecast=11.2066; position=8.96528; coverage=.8962549550
        self.assertGreater(forecast*.25,0)
        self.assertEqual(capped_gap(forecast*.25,position,forecast,coverage),0.)

    def test_heterogeneous_low_risk_can_still_sell(self):
        self.assertAlmostEqual(capped_gap(2.5,8.,10.,.45),2.5)
        self.assertAlmostEqual(capped_gap(2.5,8.,10.,.75),.5)
        self.assertEqual(capped_gap(2.5,8.,10.,.9),0.)

    def test_no_cap_expansion_zero_negative_and_net_export(self):
        self.assertEqual(capped_gap(-1.,20.,10.,.9),0.)
        self.assertEqual(capped_gap(0.,20.,10.,.9),0.)
        self.assertEqual(capped_gap(1.,0.,0.,.5),0.)
        self.assertEqual(capped_gap(5.,-3.,-10.,.5),2.)
        for bad in (float('nan'),float('inf')):
            with self.assertRaises(ValueError): capped_gap(bad,1,1,.5)
        with self.assertRaises(ValueError): capped_gap(1,1,1,1.01)

    def test_original_rounding_exceeds_cap_and_candidate_floors(self):
        obs=observation()
        self.assertGreater(AdaptiveAgent('sell',margin=0,fraction=.95).decide(obs)[0].quantity_mwh,.0016)
        self.assertEqual(CappedSeller('sell',margin=0,fraction=.95).decide(obs)[0].quantity_mwh,.001)

    def test_full_own_book_counts_beyond_top_ten(self):
        own=tuple(VisibleOrder(i,'sell',.2,.001,True) for i in range(12))
        other=VisibleOrder(20,'sell',.2,100.,False)
        opposite=VisibleOrder(21,'buy',.2,100.,True)
        obs=observation(.0136,own+(other,opposite))
        self.assertEqual(CappedSeller('sell',margin=0,fraction=.95).decide(obs)[0].quantity_mwh,.001)

    def test_cancel_existing_excess_one_at_a_time(self):
        obs=observation(0.,(VisibleOrder(1,'sell',.2,1.,True),VisibleOrder(2,'sell',.2,1.,True)))
        result=CappedSeller('sell',margin=0,fraction=.95).decide(obs)
        self.assertEqual(len(result),1)
        self.assertEqual((result[0].action,result[0].order_id),('cancel',1))

    def test_wait_quota_band_price_and_limit_unchanged(self):
        policy=CappedSeller('sell',margin=0,fraction=.95)
        for obs in (observation(0.),replace(observation(2.),actions_remaining=0),
                    replace(observation(2.),private_expected_spot_price=.5)):
            self.assertEqual(policy.decide(obs)[0].action,'wait')
        self.assertEqual(policy.decide(replace(observation(2.),max_order_quantity_mwh=.25))[0].quantity_mwh,.25)
        self.assertEqual(policy.decide(observation(2.))[0].price,.2)

    def test_only_vpp_seller_uses_adapter(self):
        for kind,side in (('vpp','buy'),('generator','sell'),('industrial','buy')):
            self.assertIs(type(policy_factory(kind,side,margin=0,fraction=.8)),AdaptiveAgent)
        self.assertIs(type(policy_factory('vpp','sell',margin=0,fraction=.8)),CappedSeller)
        with self.assertRaises(ValueError): CappedSeller('buy').decide(observation())

    def test_source_edits_fail_closed_and_include_no_new_future_inputs(self):
        method,source=candidate_method()
        self.assertEqual(source.count('_diagnostic_vpp_gap('),1)
        self.assertIn('own_working_sell_mwh',source)
        self.assertIs(method.__globals__,room_module.__dict__)
        with patch.object(hour,'ORIGINAL_ORDERS',capped_gap):
            with self.assertRaises(AssertionError): candidate_method()

    def test_nested_rotation_and_exception_restore_all_patches(self):
        original=hour.ORIGINAL_ORDERS
        with self.assertRaises(RuntimeError):
            with risk_cap('capped'):
                self.assertIsNot(hour.ORIGINAL_ORDERS,original)
                with hour.hour_selection('rotating'):
                    raise RuntimeError('test interruption')
        self.assertIs(hour.ORIGINAL_ORDERS,original)
        self.assertIs(room_module.TrainingRoom._legacy_ai_orders,original)
        self.assertFalse(hasattr(room_module,'_diagnostic_vpp_gap'))
        with risk_cap('baseline'): self.assertIs(hour.ORIGINAL_ORDERS,original)
        with self.assertRaises(ValueError):
            with risk_cap('unknown'): pass


if __name__=='__main__': unittest.main()
