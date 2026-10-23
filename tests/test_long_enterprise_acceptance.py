"""Acceptance guards must reject changed audit originals and hidden policy inputs."""
from copy import deepcopy
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
import sqlite3,unittest
from unittest.mock import patch
from arena.decision_data import DecisionStore,new_record
from arena import npc_arrival_adapter
from scripts.check_long_enterprise import compare,digest,make_room,original_prefix,policy_boundary,RID


class LongEnterpriseAcceptanceGuards(unittest.TestCase):
    def test_complete_comparison_rejects_audit_mutation_with_equal_totals(self):
        expected={'components':{'ledger':'same','original_audit':'original'},'trades':3}
        actual=deepcopy(expected);actual['components']['original_audit']='mutated'
        with self.assertRaisesRegex(AssertionError,'original_audit'):compare(actual,expected,'mutation')
        self.assertNotEqual(digest([{'cash_yuan':1.00000001}]),digest([{'cash_yuan':1.00000002}]))

    def test_original_prefix_checks_ids_times_and_nested_observation(self):
        from types import SimpleNamespace
        with TemporaryDirectory() as td:
            path=Path(td);row=new_record(RID,'gen_solar_001','ai','assessment',{'nested':{'load':1.}}, {},{})
            DecisionStore(path/'decisions.sqlite3').append([row])
            r=SimpleNamespace(physical=SimpleNamespace(rows=[]),interval_ledger=[],settlements={},monthly_adjustment_ledger=[])
            before=original_prefix(r,path,0,{},1,0)
            with sqlite3.connect(path/'decisions.sqlite3') as db:
                db.execute('UPDATE decisions SET recorded_at=?,observation_json=?',('changed','{"nested":{"load":2.0}}'))
            self.assertNotEqual(before['audit'],original_prefix(r,path,0,{},1,0)['audit'])

    def test_policy_guard_blocks_future_oracle_and_restores_execution(self):
        room=make_room();original=room.physical._rng
        def oracle(r,*args,**kwargs):return r.physical._rng('hidden-future')
        with patch.object(npc_arrival_adapter,'assess_delivery_plan',oracle):
            with policy_boundary():
                with self.assertRaisesRegex(AssertionError,'unrevealed'):
                    npc_arrival_adapter.assess_delivery_plan(room)
        self.assertEqual(original('visible').random(),room.physical._rng('visible').random())


if __name__=='__main__':unittest.main()
