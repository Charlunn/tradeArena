"""Real own-factory planning boundaries and deterministic automatic replay."""
from copy import deepcopy
from dataclasses import replace,asdict
from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from arena.npc_production import prepare_factory_plan
from arena.npc_schedule import EnterpriseState,profile_for
from arena.room import TrainingRoom
from arena.config import load_rules_for_date
from arena.server import save_room,load_room
from tests.test_shared_physical import tiny_room

class NPCProductionTests(unittest.TestCase):
    def setup_room(self):
        r=tiny_room(horizon_days=1)
        r.rules=replace(r.rules,initial_user_contract_ratio=0)
        r.start();r.npc_enabled=True;r.physical_options['npc_production_plans']=True
        actor='load_cement_002';day=r.earliest_delivery
        return r,actor,day,profile_for(r.seed,actor,'industrial'),EnterpriseState(actor)

    def test_public_prices_can_choose_shift_without_future_reads_or_commands(self):
        r,a,d,p,s=self.setup_room();model=r.production[a]
        book=r.contract_book.records;commands=deepcopy(r.commands)
        normal=model.hourly_parts(d,'normal');shift=model.hourly_parts(d,'avoid_peak')
        self.assertAlmostEqual(sum(map(sum,normal)),sum(map(sum,shift)))
        self.assertEqual(normal[0],shift[0])
        with patch.object(r,'_public_hour_price_reference',side_effect=lambda h:.08 if 10<=h<18 else .65), \
             patch.object(model,'actual_breakdown',side_effect=AssertionError('future actual read')):
            prepare_factory_plan(r,a,d,p,s)
        self.assertEqual(model.plans[d],'avoid_peak')
        self.assertEqual(r.commands,commands)
        self.assertEqual(r.contract_book.records,book)
        self.assertGreater(s.production_assessments[str(d)]['risk_adjusted_saving_yuan'],0)
        with patch.object(r,'_public_hour_price_reference',side_effect=AssertionError('repeated plan')):
            prepare_factory_plan(r,a,d,p,s)

    def test_normal_can_win_and_owned_working_orders_prevent_replanning(self):
        r,a,d,p,s=self.setup_room()
        with patch.object(r,'_public_hour_price_reference',side_effect=lambda h:.08 if 14<=h<22 else .65):
            prepare_factory_plan(r,a,d,p,s)
        self.assertEqual(r.production[a].plans[d],'normal')
        r,a,d,p,s=self.setup_room()
        r.submit(a,'buy',d,14,.08,.001)
        prepare_factory_plan(r,a,d,p,s)
        self.assertNotIn(d,r.production[a].plans)
        self.assertEqual(s.production_assessments[str(d)]['reason'],'existing_working_orders')

    def test_human_explicit_and_client_plans_unchanged(self):
        r,a,d,p,s=self.setup_room();r.production[a].set_plan(d,'normal')
        prepare_factory_plan(r,a,d,p,s);self.assertFalse(s.production_assessments)
        r,a,d,p,s=self.setup_room();r.seats[a].token_digest='synthetic-human'
        prepare_factory_plan(r,a,d,p,s);self.assertNotIn(d,r.production[a].plans)
        client='load_food_processing_010'
        prepare_factory_plan(r,client,d,p,EnterpriseState(client))
        self.assertNotIn(d,r.production[client].plans)
        prepare_factory_plan(r,'vpp_001',d,p,EnterpriseState('vpp_001'))
        self.assertNotIn(d,r.production[client].plans)

    def test_automatic_arrival_save_and_replay_preserve_decision_once(self):
        t=tiny_room(horizon_days=1)
        r=TrainingRoom(load_rules_for_date(t.start_day),t.start_day,73,t.host_digest,t.invite_digest,
            roster_saved=[asdict(p) for p in t.roster],roster_settings={'generation_scale':1,'industry_base_load_factor':.07},
            horizon_days=1,physical_options={'npc_policy':'enterprise-reconstruction-v1','npc_arrivals':True,'npc_production_plans':True})
        r.start();r.advance_tick()
        a='load_cement_002';d=r.earliest_delivery
        self.assertIn(d,r.production[a].plans)
        self.assertIn(str(d),r.npc_states[a].production_assessments)
        self.assertFalse(any(c['type']=='production_plan' for c in r.commands))
        with TemporaryDirectory() as td:
            save_room('prodplan0001',r,directory=Path(td));restored=load_room('prodplan0001',directory=Path(td))
            self.assertEqual(r.production[a].plans,restored.production[a].plans)
            self.assertEqual(r.npc_states[a].export(),restored.npc_states[a].export())
            self.assertEqual(list(r.market.events),list(restored.market.events))

if __name__=='__main__':unittest.main()
