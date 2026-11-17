from datetime import date
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch
from scripts import check_attendance_coverage as c


class AttendanceCoverageTests(unittest.TestCase):
    def frozen(self):
        rows=tuple((f'{pool}{size}{i}',pool,size,weight,True,False)
            for pool in ('solar','industry') for size,weight in (('large',5.),('small',.18)) for i in range(6))
        return rows,(('industrial_per_sector',2),('solar',3)),42,date(2026,11,9),date(2026,11,15),True,2

    def test_pool_and_size_quotas_match_each_day(self):
        f=self.frozen();a=c.schedule(f,date(2026,11,15),'baseline');b=c.schedule(f,date(2026,11,15),'balanced')
        self.assertEqual(len(a),5)
        for x,y in zip(a,b):
            self.assertEqual([(z['pool'],z['size'],z['quota']) for z in x['layers']],[(z['pool'],z['size'],z['quota']) for z in y['layers']])
            self.assertEqual(len(y['selected']),5)

    def test_prefix_no_future_rank_queries(self):
        f=self.frozen();original=c.hour.ORIGINAL_RNG;through=date(2026,11,10)
        def guarded(seed,day,*args):
            self.assertLessEqual(day,through)
            return original(seed,day,*args)
        with patch.object(c.hour,'ORIGINAL_RNG',guarded):early=c.schedule(f,through,'balanced')
        self.assertEqual(early,c.schedule(f,date(2026,11,15),'balanced')[:2])

    def test_prior_count_exact_and_repeated_call_stable(self):
        f=self.frozen();rows=c.schedule(f,date(2026,11,15),'balanced');seen={}
        for d in rows:
            for a in d['selected']:
                self.assertEqual(d['prior_counts'][a],seen.get(a,0));seen[a]=seen.get(a,0)+1
        self.assertEqual(rows,c.schedule(f,date(2026,11,15),'balanced'))

    def test_short_pool_saturation_repeats_legally(self):
        f=list(self.frozen());f[0]=(f[0][0],);f=tuple(f)
        rows=c.schedule(f,date(2026,11,15),'balanced')
        self.assertEqual([list(d['prior_counts'].values()) for d in rows],[[0],[1],[2],[3],[4]])

    def test_weekend_and_delivery_cutoff(self):
        f=list(self.frozen());f[4]=date(2026,11,12)
        self.assertEqual([d['day'] for d in c.schedule(tuple(f),f[4],'balanced')],['2026-11-09','2026-11-10'])
        f=list(self.frozen());f[3]=date(2026,11,14);f[4]=date(2026,11,18)
        self.assertEqual([d['day'] for d in c.schedule(tuple(f),f[4],'balanced')],['2026-11-16'])

    def test_human_and_nonclaimable_excluded(self):
        f=list(self.frozen());rows=list(f[0]);rows[0]=(*rows[0][:4],False,False);rows[1]=(*rows[1][:4],True,True);f[0]=tuple(rows)
        result=c.schedule(tuple(f),f[4],'balanced')
        self.assertFalse({rows[0][0],rows[1][0]} & {a for d in result for a in d['selected']})

    def fake_room(self):
        f=self.frozen()
        return NS(roster=[NS(id=r[0],archetype=r[1],kind='industrial',size=r[2],size_weight=r[3],claimable=r[4]) for r in f[0]],
            seats={r[0]:NS(is_human=r[5]) for r in f[0]},roster_settings={'ai_daily_quota':dict(f[1])},seed=f[2],start_day=f[3],training_end_day=f[4],trading_day=f[3],
            rules=NS(trading_weekdays_only=f[5],earliest_delivery_offset_days=f[6]))

    def test_context_repeated_calls_and_restoration(self):
        r=self.fake_room()
        with self.assertRaises(RuntimeError):
            with c.attendance('balanced'):
                one=c.hour.room_module.TrainingRoom._active_ai(r)
                self.assertEqual(one,c.hour.room_module.TrainingRoom._active_ai(r))
                raise RuntimeError('test')
        self.assertIs(c.hour.room_module.TrainingRoom._active_ai,c.ORIGINAL)

    def test_human_quota_eligibility_changes_fail_closed(self):
        for mutate in (lambda r:setattr(r.seats[r.roster[0].id],'is_human',True),lambda r:r.roster_settings['ai_daily_quota'].__setitem__('solar',9),lambda r:setattr(r.roster[0],'claimable',False)):
            r=self.fake_room()
            with c.attendance('balanced'):
                c.hour.room_module.TrainingRoom._active_ai(r);mutate(r)
                with self.assertRaises(ValueError):c.hour.room_module.TrainingRoom._active_ai(r)

    def test_baseline_matches_original_exactly(self):
        r=self.fake_room();expected=c.ORIGINAL(r)
        with c.attendance('baseline'):
            self.assertEqual(expected,c.hour.room_module.TrainingRoom._active_ai(r))

    def test_partial_endpoints_match_selected_lists(self):
        f=self.frozen()
        for fraction,mode in ((0.,'baseline'),(1.,'balanced')):
            a=c.schedule(f,f[4],'partial',fraction);b=c.schedule(f,f[4],mode)
            self.assertEqual(a,b)

    def test_partial_retains_baseline_budget_per_layer(self):
        f=list(self.frozen());f[1]=( ('industrial_per_sector',8),('solar',9) );f=tuple(f)
        rows=c.schedule(f,f[4],'partial',.5)
        for day in rows:
            for layer in day['layers']:
                budget=layer['quota']//2
                self.assertEqual(layer['rotation_slots'],budget)
                self.assertEqual(len(layer['selected']),layer['quota'])
                self.assertEqual(len(set(layer['selected'])),layer['quota'])
                self.assertEqual(layer['retained'],layer['baseline_selected'][:layer['quota']-budget])
                self.assertTrue(set(layer['retained']) <= set(layer['selected']))
                self.assertLessEqual(len(set(layer['selected'])-set(layer['baseline_selected'])),budget)

    def test_partial_prefix_and_prior_history(self):
        f=self.frozen();rows=c.schedule(f,f[4],'partial',.5)
        self.assertEqual(rows[:2],c.schedule(f,date(2026,11,10),'partial',.5))
        seen={}
        for day in rows:
            for actor in day['selected']:
                self.assertEqual(day['prior_counts'][actor],seen.get(actor,0))
                seen[actor]=seen.get(actor,0)+1

    def test_partial_invalid_fraction_and_context(self):
        f=self.frozen()
        for value in (-.1,1.1,float('nan'),float('inf')):
            with self.assertRaises(ValueError):c.schedule(f,f[4],'partial',value)
            with self.assertRaises(ValueError):
                with c.attendance('partial',value):pass
        room=self.fake_room()
        with c.attendance('partial',.5):
            self.assertEqual(c.hour.room_module.TrainingRoom._active_ai(room),set(c.schedule(f,f[3],'partial',.5)[0]['selected']))
        self.assertIs(c.hour.room_module.TrainingRoom._active_ai,c.ORIGINAL)

    def test_invalid_parameters(self):
        with self.assertRaises(ValueError):c.schedule(self.frozen(),date(2026,11,8),'balanced')
        with self.assertRaises(ValueError):c.schedule(self.frozen(),date(2026,11,9),'unknown')
        with self.assertRaises(ValueError):
            with c.attendance('unknown'):pass
        r=self.fake_room();r.roster_settings['ai_daily_quota']['solar']=-1
        with self.assertRaises(ValueError):c.freeze(r)

if __name__=='__main__':unittest.main()
