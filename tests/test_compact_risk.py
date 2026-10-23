"""Exact equivalence to independent25eb full-row arithmetic; no persistent cache."""
from copy import deepcopy
from dataclasses import asdict,replace
from datetime import timedelta
import random
import unittest
from unittest.mock import patch
from arena import npc_utility as current
from arena.settlement import volume_difference_point
from arena.npc_controller import _declaration
from arena.npc_schedule import profile_for_room
from tests.reference import utility_quarter_before_compact as reference
from tests.reference.settlement_before_compact import volume_difference_point as full_reference
from tests.test_shared_physical import tiny_room
from scripts.check_compact_risk import observations,RULES


class CompactRiskTests(unittest.TestCase):
    def test_full_rows_and_compact_costs_exactly_match_frozen_canonical_formula(self):
        rng=random.Random(7325)
        for n in range(1000):
            meter=rng.uniform(-100,100);contract=rng.choice((0.,rng.uniform(-100,100)))
            cash=contract*rng.uniform(.08,.284)*1000
            args=(meter,contract,cash,rng.uniform(.08,.65),RULES,('user','generator','exempt_generator')[n%3])
            kwargs={'fallback_reference':None if n%5==0 else {'price_yuan_per_kwh':.2},'min_contract_price':.08,'max_contract_price':.65}
            expected=full_reference(*args,**kwargs)
            self.assertEqual(volume_difference_point(*args,**kwargs),expected)
            self.assertEqual(volume_difference_point(*args,**kwargs,_cost_only=True),(expected['total_yuan'],expected['recovery_pending']))

    def test_scores_choices_and_mixed_sign_meters_match_without_tolerance(self):
        for n,obs in enumerate(observations(240)):
            if n%4==0:
                obs=replace(obs,scenarios=tuple(replace(s,meters_mwh=tuple(v if i%2 else -v for i,v in enumerate(s.meters_mwh))) for s in obs.scenarios))
            for q in (0.,max(0.,obs.quantity_limit_mwh-obs.working_same_side_mwh)/2):
                self.assertEqual(asdict(current.score_hedge(obs,q,RULES)),asdict(reference.score_hedge(obs,q,RULES)))
            self.assertEqual(asdict(current.choose_hedge(obs,RULES,actions_remaining=n%9)),asdict(reference.choose_hedge(obs,RULES,actions_remaining=n%9)))

    def test_each_score_uses_current_contract_meter_price_and_recovery_rules(self):
        base=observations(20)[4];rules=deepcopy(RULES)
        variants=(base,replace(base,contracts_mwh=(0.,)*4,contract_values_yuan=(0.,)*4),replace(base,scenarios=tuple(replace(s,prices_yuan_per_kwh=(.65,)*4) for s in base.scenarios)),replace(base,scenarios=tuple(replace(s,meters_mwh=(0.,)*4) for s in base.scenarios)))
        for obs in variants:
            current.score_hedge(base,0.,rules)  # Prime prior observation/quantity.
            self.assertEqual(asdict(current.score_hedge(obs,0.,rules)),asdict(reference.score_hedge(obs,0.,rules)))
        rules['recovery']['user_over']['lambda']*=.5
        self.assertEqual(asdict(current.score_hedge(base,0.,rules)),asdict(reference.score_hedge(base,0.,rules)))

    def test_room_updates_weather_plans_contract_storage_and_day_are_not_cached(self):
        room=tiny_room(horizon_days=1);room.start();day=room.earliest_delivery
        def compare(actor,hour=18,target=None):
            target=target or day;a={};b={}
            now=_declaration(room,actor,target,hour,profile_for_room(room,actor),100,assessment=a)
            with patch('arena.npc_controller.choose_hedge',reference.choose_hedge):
                old=_declaration(room,actor,target,hour,profile_for_room(room,actor),100,assessment=b)
            self.assertEqual(now,old);self.assertEqual(asdict(a['observation']) if 'observation' in a else a,asdict(b['observation']) if 'observation' in b else b)
            self.assertEqual(asdict(a['choice']) if 'choice' in a else None,asdict(b['choice']) if 'choice' in b else None)
            return asdict(a['observation']) if 'observation' in a else a
        before=compare('gen_solar_001');room.set_generation_plan('gen_solar_001',day,.5)
        self.assertNotEqual(before,compare('gen_solar_001'))
        before=compare('load_cement_002');room.set_production_plan('load_cement_002',day,'avoid_peak')
        compare('load_cement_002')
        room.physical.cloud=.05;compare('load_cement_002')
        room.physical.cloud=.9;compare('load_cement_002')
        room.submit('gen_hydro_001','sell',day,18,.08,.01)
        room.submit('load_cement_002','buy',day,18,.20,.01)
        self.assertEqual(len(room.market.trades),1);compare('load_cement_002')
        room.set_battery_plan('vpp_001',-1.);compare('vpp_001')
        room.physical.batteries['vpp_001']['stored_mwh']=0.;compare('vpp_001')
        room.advance_tick();compare('gen_solar_001');compare('load_cement_002')
        room.advance_day();compare('gen_solar_001',hour=7,target=room.earliest_delivery)

    def test_invalid_and_pending_inputs_keep_the_same_boundary(self):
        obs=observations(1)[0]
        for bad in (replace(obs,quote_price=float('nan')),replace(obs,risk_aversion=-1)):
            for module in (current,reference):
                with self.assertRaises(ValueError):module.choose_hedge(bad,RULES,actions_remaining=2)
        pending=replace(obs,subject_type='user',contracts_mwh=(0.,)*4,contract_values_yuan=(0.,)*4,fallback_reference_price=None,scenarios=(current.PriceLoadScenario(1.,(1.,)*4,(.2,)*4),))
        self.assertEqual(current.score_hedge(pending,0.,RULES).reason,'missing_reference')
        self.assertEqual(asdict(current.score_hedge(pending,0.,RULES)),asdict(reference.score_hedge(pending,0.,RULES)))


if __name__=='__main__':unittest.main()
