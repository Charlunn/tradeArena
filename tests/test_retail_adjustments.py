"""Retail receivables are energy-only projections, not independent wholesale bills."""
from copy import deepcopy
from dataclasses import asdict,replace
from datetime import date
from decimal import Decimal
from math import fsum
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from contextlib import closing
from types import SimpleNamespace
from arena.decision_data import DecisionStore,new_record
from scripts.check_long_enterprise import original_prefix
from arena.config import load_rules_for_date
from arena.roster import make_roster
from arena.room import TrainingRoom,token_hash
from arena.retail_contracts import statement,money
from arena import server
from arena.management import Management
from scripts.check_long_enterprise import digest

from scripts.retail_adjustment_fixture import RETAILER,CLIENTS,retail_room,accounts,retail,sample,oracle

class RetailAdjustmentTests(unittest.TestCase):
    def check_bridge(self,room):
        rows=accounts(room);result=statement(room,RETAILER,rows);expected=oracle(room,rows);D=lambda v:Decimal(str(v))
        self.assertEqual(D(result['retail_revenue_yuan']),sum((D(c['retail_bill_yuan']) for c in result['clients']),Decimal(0)))
        self.assertEqual(D(result['retail_revenue_yuan'])-D(result['wholesale_energy_cost_yuan']),D(result['energy_margin_yuan']))
        self.assertEqual(sum((D(c['allocated_wholesale_yuan']) for c in result['clients']),Decimal(0))+D(result['unallocated_cost_and_rounding_yuan']),D(result['wholesale_energy_cost_yuan']))
        for client in result['clients']:
            c=client['id'];self.assertAlmostEqual(client['meter_mwh'],expected['meters'][c],places=8)
            self.assertEqual(client['allocated_wholesale_yuan'],float(money(expected['cost'][c])))
            revenue=expected['meters'][c]*result['contract']['rate_yuan_per_mwh']
            if result['contract']['mode']=='cost_plus':revenue+=expected['cost'][c]
            self.assertEqual(client['retail_bill_yuan'],float(money(revenue)))
            self.assertAlmostEqual(expected['original'][c]+expected['adjustment'][c],expected['cost'][c],places=7)
            self.assertEqual(list(room.settlements[c]),[],'retail customer must not acquire a wholesale bill')
        self.assertEqual(result['recovery_pending_points'],sum(bool(r['recovery_pending']) for r in rows))
        return result

    def test_nonzero_month_corrections_both_contracts_and_originals(self):
        for mode in ('cost_plus','fixed_price'):
            with self.subTest(mode=mode):
                room=retail_room(mode);room.start();physical=digest(room.physical.rows);before=retail(room)
                self.assertGreater(before['recovery_pending_points'],0);sample(room)
                self.assertEqual(digest(room.physical.rows),physical)
                self.assertEqual(retail(room),before,'future trade must not rewrite published retail projection before month close')
                room.advance_day();original=deepcopy(room.settlements[RETAILER][0]);original_prefix=digest(room.physical.rows[:96])
                while room.trading_day<date(2026,11,1):room.advance_day()
                self.assertEqual(room.settlements[RETAILER][0],original)
                self.assertEqual(digest(room.physical.rows[:96]),original_prefix)
                self.assertTrue(any(abs(x['adjustment_yuan'])>.001 for x in room.settlement_adjustments[RETAILER]))
                self.check_bridge(room);self.assertIn('2026-10',room.finalized_months)
                self.assertNotIn('2026-11',room.finalized_months)
                unchanged=deepcopy((room.settlement_adjustments,room.monthly_adjustment_ledger,retail(room)))
                room._finalize_month(date(2026,10,31))
                self.assertEqual(unchanged,(room.settlement_adjustments,room.monthly_adjustment_ledger,retail(room)))
                while not room.finished:room.advance_day()
                self.check_bridge(room)
                with TemporaryDirectory() as td:
                    root=Path(td);server.save_room('retailadj001',room,directory=root)
                    restored=server.load_room('retailadj001',directory=root,management=Management(root/'management.json'))
                    self.assertEqual(retail(restored),retail(room));self.assertEqual(room.settlement_adjustments,restored.settlement_adjustments)

    def test_streamed_ledger_matches_materialized_pending_projection(self):
        room=retail_room();room.start();rows=accounts(room)
        self.assertEqual(statement(room,RETAILER,iter(rows)),statement(room,RETAILER,rows))

    def test_zero_meter_procurement_losses_stay_with_company(self):
        for mode,rate,revenue in [('cost_plus',5.,7.),('fixed_price',260.,260.)]:
            room=SimpleNamespace(participants={RETAILER:SimpleNamespace(kind='retailer',client_ids=CLIENTS),**{c:SimpleNamespace(retailer_id=RETAILER) for c in CLIENTS}},seats={c:SimpleNamespace(name=c) for c in CLIENTS},physical_options={'retail_contract':{'mode':mode,'rate_yuan_per_mwh':rate}},physical=SimpleNamespace(settlement_rows=lambda:iter([{'step':0,'meters_mwh':{c:0. for c in CLIENTS}},{'step':1,'meters_mwh':{CLIENTS[0]:1.,CLIENTS[1]:0.}}])),statement_totals=lambda *a:{'cumulative_known_yuan':12.})
            rows=[{'step':0,'cash_yuan':10.,'recovery_pending':True},{'step':1,'cash_yuan':2.,'recovery_pending':False}]
            result=statement(room,RETAILER,rows)
            self.assertEqual(result['retail_revenue_yuan'],revenue)
            self.assertEqual(result['unallocated_cost_and_rounding_yuan'],10.)
            self.assertEqual(result['energy_margin_yuan'],revenue-12.)
            self.assertEqual(result['clients'][1]['retail_bill_yuan'],0.)
            self.assertEqual(result['recovery_pending_points'],1)

    def test_foreign_client_and_nonretail_subject_are_not_charged(self):
        room=retail_room();room.start();rows=accounts(room)
        room.participants[CLIENTS[0]]=replace(room.participants[CLIENTS[0]],retailer_id='retailer_other')
        with self.assertRaisesRegex(ValueError,'代理关系'):statement(room,RETAILER,rows)
        room.participants[RETAILER]=replace(room.participants[RETAILER],kind='industrial')
        def forbidden():raise AssertionError('non-retailer must not even consume this ledger');yield
        self.assertIsNone(statement(room,RETAILER,forbidden()))

    def test_original_prefix_uses_actual_retail_room_identity(self):
        with TemporaryDirectory() as td:
            path=Path(td);rid='retailadj001'
            DecisionStore(path/'decisions.sqlite3').append([new_record(rid,RETAILER,'ai','assessment',{}, {},{})])
            room=SimpleNamespace(room_id=rid,physical=SimpleNamespace(rows=[]),interval_ledger=[],settlements={},monthly_adjustment_ledger=[])
            self.assertNotEqual(original_prefix(room,path,0,{},1,0)['audit'],digest([]))

    def test_contract_modes_same_procurement_different_retail_semantics(self):
        room=retail_room();room.start();sample(room)
        while not room.finished:room.advance_day()
        passed=self.check_bridge(room);fixed_room=deepcopy(room)
        fixed_room.physical_options['retail_contract']={'mode':'fixed_price','rate_yuan_per_mwh':260.}
        fixed=self.check_bridge(fixed_room)
        self.assertEqual(passed['wholesale_energy_cost_yuan'],fixed['wholesale_energy_cost_yuan'])
        self.assertEqual(passed['actual_meter_mwh'],fixed['actual_meter_mwh'])
        self.assertNotEqual(passed['retail_revenue_yuan'],fixed['retail_revenue_yuan'])
        # A direct industrial actor or VPP does not inherit a retailer contract.
        direct=deepcopy(room);direct.participants[RETAILER]=replace(direct.participants[RETAILER],kind='vpp')
        self.assertIsNone(statement(direct,RETAILER,accounts(direct)))


if __name__=='__main__':unittest.main()
