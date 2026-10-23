"""Business acceptance of the bounded negative plan-choice finding."""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from math import fsum
import os,unittest
from unittest.mock import patch
from arena.npc_production import prepare_factory_plan
from arena.npc_schedule import EnterpriseState,profile_for
from scripts.factory_shape_acceptance import ACTOR,RID,make_room,choose_once,analyze,run_native,business
from arena import server


class FactoryShapeAcceptanceTests(unittest.TestCase):
    def test_acceptance_rejects_changed_npc_contents_with_equal_counts(self):
        r=make_room(native=True);r.start();r.advance_tick()
        state=next(iter(r.npc_states.values()))
        state.production_assessments['acceptance_mutation_probe']={'value':1}
        with TemporaryDirectory() as td:
            path=Path(td);server.save_room(RID,r,directory=path)
            before=business(r,path)
            state.production_assessments['acceptance_mutation_probe']['value']=2
            self.assertNotEqual(business(r,path)['npc'],before['npc'])

    def test_equal_hour_energy_shape_changes_fee_but_not_this_material_choice(self):
        r=make_room();r.start();comparison,actual=choose_once(r)
        self.assertFalse(comparison['choice_changed'])
        self.assertEqual(actual['mode'],comparison['shape']['mode'])
        self.assertGreater(max(abs(comparison['shape']['candidates'][m]['score_yuan']-
            comparison['flat']['candidates'][m]['score_yuan']) for m in ('normal','avoid_peak')),.01)
        for mode in comparison['curves']:
            for c in comparison['curves'][mode]:
                self.assertAlmostEqual(fsum(c['shape_mwh']),fsum(c['flat_mwh']),places=12)
        self.assertAlmostEqual(comparison['gross_mwh']['normal'],comparison['gross_mwh']['avoid_peak'])

    def test_flat_published_information_has_same_totals_and_plan(self):
        r=make_room();r.start();original=r.physical.forecast_factory_points
        before=analyze(r);day=r.earliest_delivery
        def flat(*args,**kwargs):
            points=original(*args,**kwargs)
            mean={k:fsum(row[k] for row in points)/4 for k in points[0]}
            return tuple(deepcopy(mean) for _ in range(4))
        with patch.object(r.physical,'forecast_factory_points',side_effect=flat):
            after,actual=choose_once(r)
        self.assertEqual(actual['mode'],before['shape']['mode'])
        for mode in before['curves']:
            for a,b in zip(before['curves'][mode],after['curves'][mode]):
                self.assertEqual(a['hour_total_mwh'],b['hour_total_mwh'])
                self.assertAlmostEqual(max(b['shape_mwh'])-min(b['shape_mwh']),0.)

    def test_zero_pv_and_zero_load_flat_curves_keep_score_equivalent(self):
        for options in ({'zero_pv':True},{'load_factor':0.}):
            with self.subTest(options=options):
                r=make_room(**options);r.start();comparison,_=choose_once(r)
                for mode in ('normal','avoid_peak'):
                    self.assertAlmostEqual(comparison['shape']['candidates'][mode]['score_yuan'],
                                           comparison['flat']['candidates'][mode]['score_yuan'])

    def test_both_retail_contracts_do_not_grant_customer_factory_control(self):
        choices=[]
        for mode in ('cost_plus','fixed_price'):
            r=make_room(mode);r.start();comparison,actual=choose_once(r);choices.append(actual['mode'])
            client='load_data_center_010';state=EnterpriseState(client);day=r.earliest_delivery
            prepare_factory_plan(r,client,day,profile_for(r.seed,client,'industrial'),state)
            self.assertNotIn(day,r.production[client].plans)
            self.assertFalse(state.production_assessments)
        self.assertEqual(choices[0],choices[1])

    def test_real_rounded_matched_contracts_keep_same_choice_under_both_fee_resolutions(self):
        r=make_room(coverage=0.);r.start();actor='load_polysilicon_001';day=r.earliest_delivery
        before=deepcopy(list(r.physical.rows))
        for h in range(24):
            q=round(r.physical.forecast_factory_hourly(actor,day,h,'avoid_peak'),3)
            if q:
                price=r.rules.initial_user_contract_price
                r.submit('gen_thermal_001','sell',day,h,price,q)
                r.submit(actor,'buy',day,h,price,q)
                self.assertAlmostEqual(r._position(actor,day,h),q)
        self.assertEqual(len(r.market.trades),24)
        self.assertEqual(r.physical.rows,before)
        comparison,actual=choose_once(r,actor)
        self.assertEqual(actual['mode'],comparison['shape']['mode'])
        self.assertFalse(comparison['choice_changed'])
        self.assertGreater(max(abs(comparison['shape']['candidates'][m]['score_yuan']-
            comparison['flat']['candidates'][m]['score_yuan']) for m in ('normal','avoid_peak')),.01)

    def test_native_planning_execution_settlement_and_fresh_replay_both_contracts(self):
        with TemporaryDirectory() as td:
            root=Path(os.environ.get('FACTORY_SHAPE_OUTPUT',td))
            for mode in ('cost_plus','fixed_price'):
                with self.subTest(mode=mode):
                    result=run_native(mode,root/mode)
                    self.assertTrue(result['fresh_process_exact_replay'])
                    self.assertEqual(result['points'],384)
                    self.assertEqual(result['retail']['current']['contract']['mode'],mode)
