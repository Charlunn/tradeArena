from copy import deepcopy
from datetime import date
from types import SimpleNamespace as NS
import unittest
from scripts import check_distinct_counterparty as c


class DistinctCounterpartyTests(unittest.TestCase):
    def room(self):
        self.day=date(2026,11,12)
        return NS(seed=42,trading_day=date(2026,11,9),current_point=41,
            ai_ordered=set(),rules=NS(periods_per_day=24),
            participants={'actor':NS(kind='industrial',side='buy')},
            market=NS(events=[],orders_for=lambda d,h:[]))

    def add(self,r,rnd,group):
        r.ai_ordered.update(('actor',self.day,h,rnd) for h in range(24) if (h+group)%3==0)

    def test_three_rounds_cover_24_and_preserve_screen_budget(self):
        r=self.room();covered=set()
        for rnd in (1,2,3):
            e=c.screen(r,{'actor'},[self.day],rnd)['actor']
            self.assertFalse(covered.intersection(e['selected_hours']))
            covered.update(e['selected_hours'])
            self.assertEqual(e['public_slot_screens'],24)
            self.assertEqual(len(e['used_groups']),rnd-1)
            self.add(r,rnd,e['selected_group'])
        self.assertEqual(covered,set(range(24)))

    def test_greedy_repeated_winner_excluded(self):
        self.assertEqual(c.choose_group([8,2,1],0,[]),0)
        self.assertEqual(c.choose_group([8,2,1],0,[0]),1)
        self.assertEqual(c.choose_group([8,2,1],0,[0,1]),2)

    def test_tie_priority_and_forced_last(self):
        self.assertEqual(c.choose_group([0,0,0],2,[2]),0)
        self.assertEqual(c.choose_group([9,9,0],0,[0,1]),2)

    def test_completed_call_no_extra_screen(self):
        r=self.room();self.add(r,1,0)
        self.assertEqual(c.screen(r,{'actor'},[self.day],1),{})

    def test_missing_partial_and_mixed_round_rejected(self):
        r=self.room()
        with self.assertRaises(ValueError):c.screen(r,{'actor'},[self.day],2)
        self.add(r,1,0);r.ai_ordered.pop()
        with self.assertRaises(ValueError):c.screen(r,{'actor'},[self.day],2)
        r.ai_ordered={('actor',self.day,h,1) for h in range(8)}
        with self.assertRaises(ValueError):c.screen(r,{'actor'},[self.day],2)

    def test_duplicate_group_and_future_round_rejected(self):
        r=self.room();self.add(r,1,0);self.add(r,2,0)
        with self.assertRaises(ValueError):c.screen(r,{'actor'},[self.day],3)
        with self.assertRaises(ValueError):c.screen(r,{'actor'},[self.day],1)

    def test_duplicate_hour_different_day_rejected(self):
        r=self.room();self.add(r,1,0)
        r.ai_ordered.add(('actor',date(2026,11,13),0,1))
        with self.assertRaises(ValueError):c.screen(r,{'actor'},[self.day],2)

    def test_wrong_maturity_rejected(self):
        r=self.room();self.add(r,1,0)
        with self.assertRaises(ValueError):c.screen(r,{'actor'},[date(2026,11,13)],2)

    def test_context_cleanup_and_invalid_mode(self):
        with self.assertRaises(RuntimeError):
            with c.selection_context('distinct'):
                raise RuntimeError('test')
        self.assertIs(c.base.room_module.TrainingRoom._legacy_ai_orders,c.base.ORIGINAL)
        self.assertFalse(hasattr(c.base.room_module,'_counterparty_screen'))
        with self.assertRaises(ValueError):c.run_case('unknown')

    def records(self):
        r=self.room();records=[]
        for rnd,point in ((1,41),(2,47),(3,54)):
            r.current_point=point
            e=c.screen(r,{'actor'},[self.day],rnd)['actor']
            for h in e['selected_hours']:
                records.append(dict(trading_day=r.trading_day.isoformat(),seat_id='actor',point=point,
                    market_event_index=0,observation={'period':h,'counterparty_selection':deepcopy(e)}))
            self.add(r,rnd,e['selected_group'])
        return records

    def test_summary_distinct_budget_and_copied_json_evidence(self):
        result=c.attention_summary(self.records(),'distinct')
        self.assertEqual(result['assessment_count'],24)
        self.assertEqual(result['additional_public_slot_screens'],72)
        self.assertEqual(result['unique_hours_per_actor_day'],{24:1})

    def test_summary_future_event_or_prior_tamper_rejected(self):
        records=self.records();records[0]['observation']['counterparty_selection']['market_event_index']=1
        with self.assertRaises(AssertionError):c.attention_summary(records,'distinct')
        records=self.records()
        for r in records[8:16]:r['observation']['counterparty_selection']['used_groups']=[]
        with self.assertRaises(AssertionError):c.attention_summary(records,'distinct')

if __name__=='__main__':unittest.main()
