"""No simulation-policy defaults are changed by the diagnostic selector."""
from datetime import date
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch
from scripts import check_counterparty_selection as c


class CounterpartySelectionTests(unittest.TestCase):
    def room(self, orders=(), kind='industrial'):
        day = date(2026, 11, 12)
        self.day = day
        return NS(seed=42, trading_day=date(2026,11,9), current_point=41,
            rules=NS(periods_per_day=24), ai_ordered=set(), participants={'actor': NS(kind=kind,side='buy')},
            market=NS(events=[], orders_for=lambda d,h:[o for o in orders if o.delivery_day==d and o.period==h]))

    def order(self, oid=1, **kwargs):
        data=dict(id=oid, price=.2, remaining_mwh=1., agent_id='other',status='open',
                  market_type='continuous',delivery_day=date(2026,11,12),period=0,side='sell')
        data.update(kwargs)
        return NS(**data)

    def test_empty_book_falls_back_to_rotation(self):
        r=self.room()
        for n in (1,2,3):
            e=c.screen(r,{'actor'},[self.day],n)['actor']
            self.assertEqual(set(e['selected_hours']),c.hour.selected_hours('actor',r.trading_day,n,'rotating'))
            self.assertEqual(e['public_slot_screens'],24)
            self.assertEqual(e['public_returned_order_rows'],0)

    def test_presence_rank_and_eight_slots(self):
        r=self.room([self.order(period=h) for h in range(0,24,3)])
        e=c.screen(r,{'actor'},[self.day],1)['actor']
        self.assertEqual(e['selected_group'],0)
        self.assertEqual(e['group_scores'],[8,0,0])
        self.assertEqual(e['selected_hours'],list(range(0,24,3)))

    def test_own_closed_auction_and_other_slot_excluded(self):
        orders=[self.order(agent_id='actor'),self.order(2,status='filled'),
            self.order(3,market_type='auction'),self.order(4,delivery_day=date(2026,11,13))]
        r=self.room(orders)
        e=c.screen(r,{'actor'},[self.day],1)['actor']
        self.assertEqual(e['group_scores'],[0,0,0])
        self.assertEqual(e['public_returned_order_rows'],1)

    def test_top_ten_no_hidden_depth_peek(self):
        r=self.room([self.order(i,agent_id='actor',price=.1) for i in range(1,11)]+[self.order(11,price=.2)])
        e=c.screen(r,{'actor'},[self.day],1)['actor']
        self.assertFalse(e['slots'][0]['has_nonself_opposite'])
        self.assertEqual(e['public_returned_order_rows'],10)

    def test_vpp_evening_side_is_sell(self):
        r=self.room([self.order(period=18,side='buy')],kind='vpp')
        e=c.screen(r,{'actor'},[self.day],1)['actor']
        self.assertEqual(e['slots'][18]['side'],'sell')
        self.assertTrue(e['slots'][18]['has_nonself_opposite'])
        self.assertEqual(e['slots'][23]['side'],'buy')

    def test_no_private_interface_needed_and_frozen_copy(self):
        o=self.order();r=self.room([o])
        e=c.screen(r,{'actor'},[self.day],1)['actor']
        o.remaining_mwh=0
        self.assertEqual(e['slots'][0]['opposite_top10'][0]['remaining_mwh'],1.)
        self.assertEqual(e['market_event_index'],0)

    def test_repeated_round_no_rescreen_partial_fails(self):
        r=self.room()
        r.ai_ordered={('actor',self.day,h,1) for h in range(8)}
        self.assertEqual(c.screen(r,{'actor'},[self.day],1),{})
        r.ai_ordered.pop()
        with self.assertRaises(ValueError):c.screen(r,{'actor'},[self.day],1)

    def test_invalid_round_and_period_count_fail(self):
        r=self.room()
        with self.assertRaises(ValueError):c.screen(r,{'actor'},[self.day],4)
        r.rules.periods_per_day=48
        with self.assertRaises(ValueError):c.screen(r,{'actor'},[self.day],1)

    def test_generated_method_only_selector_and_evidence(self):
        method,source=c.candidate_method()
        self.assertIn('forecast = self._forecast(seat_id, day, period)',source)
        self.assertIn('selection = _counterparty_screen',source)
        self.assertNotIn('_diagnostic_vpp',source)
        self.assertIsNot(method,c.ORIGINAL)

    def test_context_restored_on_exception(self):
        with self.assertRaises(RuntimeError):
            with c.selection_context('counterparty'):
                self.assertIsNot(c.room_module.TrainingRoom._legacy_ai_orders,c.ORIGINAL)
                raise RuntimeError('test')
        self.assertIs(c.room_module.TrainingRoom._legacy_ai_orders,c.ORIGINAL)
        self.assertFalse(hasattr(c.room_module,'_counterparty_screen'))

    def test_invalid_mode_does_not_run(self):
        with self.assertRaises(ValueError):c.run_case('invalid')

    def test_ranking_rejects_missing_slots(self):
        with self.assertRaises(ValueError):c.rank_groups([],0)

if __name__=='__main__':unittest.main()
