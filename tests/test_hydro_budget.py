"""Known finite hydro water must bound the enterprise's owned projection."""
from copy import deepcopy
from math import fsum
import unittest
from unittest.mock import patch
from scripts.hydro_budget_acceptance import make_room,HYDRO,START
from arena.physical_world import WATER_MWH_PER_M3
from arena.npc_controller import _declaration
from arena.npc_schedule import profile_for_room


class HydroBudgetTests(unittest.TestCase):
    def test_zero_water_budget_cannot_create_owned_forecast_or_hedge(self):
        r=make_room(0.);r.start();day=r.earliest_delivery
        self.assertEqual(r.physical.generator_state[HYDRO]['reservoir_m3'],0.)
        self.assertEqual(r._forecast(HYDRO,day,12),0.)
        assessment={}
        proposal=_declaration(r,HYDRO,day,12,profile_for_room(r,HYDRO),100,assessment=assessment)
        self.assertIsNone(proposal)
        self.assertEqual(assessment['reason'],'no_uncovered_exposure')

    def test_same_issued_information_finite_budget_bounds_complete_day(self):
        for budget in (.1,52.):
            r=make_room(budget);w=r.physical
            before=deepcopy((w.generator_state,w.rows,r.commands,r.contract_book.records))
            with patch.object(w,'_rng',side_effect=AssertionError('future random')),patch.object(w,'propose',side_effect=AssertionError('future actual dispatch')):
                planned=-fsum(fsum(r.planned_meter_points(HYDRO,START,h)) for h in range(24))
            water=w.generator_state[HYDRO]['reservoir_m3']*WATER_MWH_PER_M3
            inflow=budget*w.controls['hydro_inflow']
            self.assertLessEqual(planned,water+inflow+1e-9)
            self.assertEqual(before,(w.generator_state,w.rows,r.commands,r.contract_book.records))

    def test_partial_hour_and_midnight_do_not_reset_water(self):
        from datetime import timedelta
        r=make_room(.1);w=r.physical;state=w.generator_state[HYDRO]
        state.update(reservoir_m3=0.,previous_mw=0.);w.step=2
        q=w.planned_hydro_points(HYDRO,START,0)
        self.assertEqual(q[:2],(0.,0.))
        self.assertAlmostEqual(fsum(q),.1*w.controls['hydro_inflow']/96*2,places=12)
        w.step=95
        q=w.planned_hydro_points(HYDRO,START+timedelta(days=1),0)
        self.assertAlmostEqual(fsum(q),.1*w.controls['hydro_inflow']/24,places=12)
        self.assertEqual(w.planned_hydro_points(HYDRO,START-timedelta(days=1),23),(0.,)*4)

    def test_current_inventory_and_past_availability_invalidate_projection(self):
        from datetime import timedelta
        r=make_room(.1);w=r.physical;future=START+timedelta(days=2)
        normal=r._forecast(HYDRO,future,0)
        r.generation_plans[(HYDRO,START)]=0.
        r.generation_plans[(HYDRO,START+timedelta(days=1))]=0.
        self.assertEqual(r._forecast(HYDRO,START,1),0.)
        self.assertGreater(r._forecast(HYDRO,future,0),normal)
        r.generation_plans.clear()
        self.assertEqual(r._forecast(HYDRO,future,0),normal)
        w.generator_state[HYDRO].update(reservoir_m3=0.,previous_mw=0.)
        empty=r._forecast(HYDRO,START,0)
        w.generator_state[HYDRO]['reservoir_m3']=w.assets[HYDRO]['reservoir_capacity_m3']
        self.assertGreater(r._forecast(HYDRO,START,0),empty)

    def test_known_availability_and_ramp_are_applied_once_to_quarter_shape(self):
        from datetime import timedelta
        r=make_room(52.);w=r.physical;day=START+timedelta(days=2)
        r.generation_plans[(HYDRO,day)]=.5
        points=w.planned_hydro_points(HYDRO,day,0,r.generation_plans)
        cap=w.assets[HYDRO]['capacity_mw']*.5
        self.assertTrue(all(0<=p<=cap*.25 for p in points))
        self.assertGreater(points[0],points[-1])
        signed=r.planned_meter_points(HYDRO,day,0)
        self.assertAlmostEqual(fsum(signed),r.planned_meter_hourly(HYDRO,day,0),places=12)
        self.assertTrue(all(-a<=b+1e-12 for a,b in zip(signed,points)))
        r.generation_plans[(HYDRO,day)]=0.
        self.assertEqual(r.planned_meter_points(HYDRO,day,0),(0.,)*4)

    def test_full_reservoir_spill_and_generation_use_existing_conversion(self):
        r=make_room(52.);w=r.physical
        w.generator_state[HYDRO]['reservoir_m3']=w.assets[HYDRO]['reservoir_capacity_m3']
        before=deepcopy(w.generator_state)
        row,_=w.propose(START,0,{(HYDRO,START):0.})
        water=row['water'][HYDRO]
        self.assertAlmostEqual(water['spill_m3'],water['inflow_m3'],places=6)
        self.assertEqual(water['release_m3'],0.)
        self.assertEqual(before,w.generator_state)
        self.assertAlmostEqual(water['before_m3']+water['inflow_m3']-water['spill_m3']-water['release_m3'],water['after_m3'],places=6)

    def test_same_public_vintage_budget_changes_real_policy_quote_without_future_reads(self):
        from arena.npc_beliefs import public_beliefs
        from scripts.check_long_enterprise import plain
        import json,os
        from pathlib import Path
        rooms=[make_room(b) for b in (0.,.1,52.)]
        for r in rooms:r.start()
        high=rooms[-1];day=high.earliest_delivery;beliefs=public_beliefs(high,day)
        samples=[]
        for r in rooms:
            self.assertEqual(r.physical.forecast(96),high.physical.forecast(96))
            original=deepcopy((r.physical.rows,r.physical.generator_state,r.contract_book.records))
            assessment={}
            with patch('arena.npc_controller.public_beliefs',return_value=beliefs),patch.object(r,'_public_hour_price_reference',side_effect=high._public_hour_price_reference),patch.object(r.physical,'_rng',side_effect=AssertionError('future draw')),patch.object(r.physical,'propose',side_effect=AssertionError('future dispatch')):
                proposal=_declaration(r,HYDRO,day,0,profile_for_room(r,HYDRO),100,assessment=assessment)
            self.assertEqual(original,(r.physical.rows,r.physical.generator_state,r.contract_book.records))
            if proposal:r._validate_position(HYDRO,proposal['side'],day,0,proposal['quantity_mwh'])
            samples.append(plain({'budget':r.generation_snapshot['hydro']['daily_water_mwh'],'proposal':proposal,'assessment':assessment}))
        self.assertIsNone(samples[0]['proposal'])
        self.assertGreater(samples[2]['proposal']['quantity_mwh'],samples[1]['proposal']['quantity_mwh'])
        self.assertEqual(samples[1]['assessment']['public_belief'],samples[2]['assessment']['public_belief'])
        if os.environ.get('HYDRO_BUDGET_OUTPUT'):
            out=Path(os.environ['HYDRO_BUDGET_OUTPUT']);out.mkdir(parents=True,exist_ok=True)
            (out/'fixed-public-quote-contrast.json').write_text(json.dumps(samples,indent=2))

    def test_two_budgets_two_contracts_cross_midnight_restore_and_independent_replay(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from scripts.hydro_budget_acceptance import run_case
        import os,json
        with TemporaryDirectory() as td:
            root=Path(os.environ.get('HYDRO_BUDGET_OUTPUT',td));summary=[]
            for budget in (.1,52.):
                for mode in ('cost_plus','fixed_price'):
                    out=root/(str(budget)+'-'+mode)
                    live=run_case(budget,mode,out/'uninterrupted')
                    resumed=run_case(budget,mode,out/'resumed',resume=True,expected=live)
                    self.assertEqual(set(live['checkpoints']),{'95','136','191','232','384'})
                    self.assertEqual(live['final'],resumed['final'])
                    self.assertEqual(live['water'],resumed['water'])
                    self.assertEqual(live['water']['midnight_steps'],[96,192,288])
                    self.assertTrue(live['independent_replay_equal'] and resumed['independent_replay_equal'])
                    summary.append({k:live[k] for k in ('budget_mwh_per_day','mode','water','orders','trades')})
                    summary[-1]['hydro_trades']=len(live['hydro_trades'])
            if os.environ.get('HYDRO_BUDGET_OUTPUT'):(root/'summary.json').write_text(json.dumps(summary,indent=2))
