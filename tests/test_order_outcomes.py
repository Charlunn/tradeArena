from copy import deepcopy
import unittest
from scripts.summarize_order_outcomes import summarize


def record(i, actor, side, *, action='submit', accepted=True, qty=2., price=.2, book=(), kind=None):
    kind=kind or ('industrial' if side=='buy' else 'generator')
    return {'id':str(i),'kind':'quote_decision','seat_id':actor,'trading_day':'2026-11-09',
        'point':41,'intent':{'action':action,'side':side if action=='submit' else 'buy',
            'price':price,'quantity_mwh':qty},
        'outcome':{'accepted':accepted,**({'order_id':i} if action=='submit' and accepted else {})},
        'observation':{'seat':{'id':actor,'kind':kind,'side':side},'delivery_day':'2026-11-11',
            'period':8,'actions_remaining':700,'public_book_top':list(book),
            'ai_private_signal':{'expected_uncovered_mwh':qty,'reservation_price':price}}}


def order(i, actor, side, *, qty=2., remaining=0., price=.2):
    return {'id':i,'agent_id':actor,'side':side,'delivery_day':'2026-11-11','period':8,
        'price':price,'quantity_mwh':qty,'remaining_mwh':remaining,'submitted_day':'2026-11-09',
        'status':'filled' if not remaining else 'expired'}


def fixture():
    records=[record(1,'buyer','buy',qty=3.,price=.3),record(2,'seller','sell',price=.2,
        book=({'side':'buy','price':.3,'remaining_mwh':3.,'seat_id':'buyer'},)),
        record(3,'other','buy',price=.1)]
    orders=[order(1,'buyer','buy',qty=3.,remaining=1.,price=.3),order(2,'seller','sell'),
            order(3,'other','buy',remaining=2.,price=.1)]
    trades=[{'id':1,'buy_order_id':1,'sell_order_id':2,'buyer_id':'buyer','seller_id':'seller',
             'delivery_day':'2026-11-11','period':8,'price':.3,'quantity_mwh':2.}]
    return records,orders,trades


class OrderOutcomeTests(unittest.TestCase):
    def test_partial_full_none_and_double_entry_reconcile_without_mutation(self):
        args=fixture();before=deepcopy(args);r=summarize(*args)
        self.assertEqual(args,before)
        self.assertEqual(r['summary']['market_traded_mwh'],2.)
        self.assertEqual(r['summary']['two_sided_filled_mwh'],4.)
        self.assertEqual(r['summary']['filled_mwh_by_side'],{'buy':2.,'sell':2.})
        self.assertEqual([o['fill_outcome'] for o in r['per_order']],['partial','full','none'])
        self.assertEqual(r['per_order'][0]['pre_submit_book_state'],'no_visible_opposite')
        self.assertEqual(r['per_order'][0]['filled_mwh'],2.)  # Later fill, no causal inference.
        self.assertEqual(r['per_order'][1]['pre_submit_book_state'],'visible_crossing')

    def test_wait_and_rejection_are_not_orders_and_wait_side_is_not_dummy(self):
        a=record(1,'seller','sell',action='wait',qty=0.,price=.5)
        a['observation']['actions_remaining']=0
        b=record(2,'buyer','buy',accepted=False);b['outcome']['reason_code']='quota'
        r=summarize([a,b],[],[],price_bounds=(.1,.4))
        self.assertEqual(r['summary']['accepted_submit_count'],0)
        g=r['summary']['groups']['generator:sell']
        self.assertEqual(g['action_outcomes'],{'accepted_wait':1})
        self.assertEqual(len(g['wait_flags_overlapping']),3)
        self.assertEqual(r['summary']['groups']['industrial:buy']['rejection_reasons'],{'quota':1})

    def test_no_price_bounds_does_not_guess_price_band_reason(self):
        a=record(1,'seller','sell',action='wait',qty=3.,price=999.)
        r=summarize([a],[],[])
        self.assertFalse(r['summary']['price_band_wait_classification_available'])
        self.assertEqual(r['summary']['groups']['generator:sell']['wait_flags_overlapping'],
                         {'no_proven_flag_in_retained_observation':1})

    def test_visible_own_working_volume_is_only_a_sufficient_lower_bound(self):
        a=record(1,'buyer','buy',action='wait',book=({'side':'buy','price':.2,
            'remaining_mwh':2.,'seat_id':'buyer'},))
        r=summarize([a],[],[])
        self.assertIn('visible_own_working_volume_covers_target_gap',r['summary']['groups']['industrial:buy']['wait_flags_overlapping'])

    def test_vpp_wait_direction_uses_hour(self):
        a=record(1,'vpp','buy',action='wait',kind='vpp');a['observation']['period']=20
        self.assertIn('vpp:sell',summarize([a],[],[])['summary']['groups'])

    def test_visible_non_crossing_bucket_and_best_opposite(self):
        args=fixture();args[0][2]['observation']['public_book_top']=[{'side':'sell','price':.2},{'side':'sell','price':.25}]
        r=summarize(*args);self.assertEqual(r['per_order'][2]['pre_submit_book_state'],'visible_non_crossing')
        self.assertEqual(r['per_order'][2]['visible_best_opposite_price'],.2)

    def test_missing_or_extra_order_evidence_rejected(self):
        for index in (0,1):
            args=list(fixture());args[index]=args[index][1:]
            with self.assertRaises(ValueError):summarize(*args)

    def test_duplicate_decisions_orders_trades_or_submit_mapping_rejected(self):
        for index in range(3):
            args=list(fixture());args[index]=args[index]+[args[index][0]]
            with self.assertRaises(ValueError):summarize(*args)
        args=fixture();extra=deepcopy(args[0][0]);extra['id']='other-id';args[0].append(extra)
        with self.assertRaises(ValueError):summarize(*args)

    def test_missing_trade_or_wrong_remaining_rejected(self):
        args=fixture();args[2].clear()
        with self.assertRaises(ValueError):summarize(*args)
        args=fixture();args[1][0]['remaining_mwh']=2
        with self.assertRaises(ValueError):summarize(*args)

    def test_corrupt_trade_identity_slot_price_or_quantity_rejected(self):
        for key,value in [('buyer_id','other'),('period',9),('price',.5),('quantity_mwh',-1),('buy_order_id',99)]:
            args=fixture();args[2][0][key]=value
            with self.assertRaises(ValueError):summarize(*args)

    def test_corrupt_submit_identity_or_quantity_rejected(self):
        for key,value in [('agent_id','other'),('quantity_mwh',4.),('price',float('nan')),('period',9)]:
            args=fixture();args[1][0][key]=value
            with self.assertRaises(ValueError):summarize(*args)

    def test_status_and_price_bound_consistency(self):
        args=fixture();args[1][0]['status']='filled'
        with self.assertRaises(ValueError):summarize(*args)
        with self.assertRaises(ValueError):summarize([],[],[],price_bounds=(.4,.1))


if __name__=='__main__':unittest.main()
