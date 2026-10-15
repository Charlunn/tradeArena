"""Targeted invariants for the real optional pre-start auction, not UI acceptance."""
from copy import deepcopy
from datetime import date
from itertools import permutations
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from arena.config import load_rules_for_date
from arena.room import TrainingRoom, token_hash
from arena.preseason import open_bidding, submit, close_bidding, snapshot
from arena.preseason_clearing import clear_product, split_units
from tests.unified_fixture import WorldAPITestCase
import arena.server as server


def make_room(npc=False):
    start=date(2026,10,1)
    return TrainingRoom(load_rules_for_date(start),start,73,token_hash('host'),token_hash('invite'),
        roster_saved=WorldAPITestCase.small_roster(),training_end_day=date(2026,10,3),
        physical_options={'preseason_auction':True,'npc_enabled':npc})


class PreseasonTests(unittest.TestCase):
    def test_exact_capacity_and_short_side_rule(self):
        from dataclasses import replace
        from arena.preseason import _limits
        r=make_room();r.rules=replace(r.rules,max_user_contract_to_forecast_ratio=1.)
        with patch.object(r,'_initial_contract_forecast',return_value=10.):
            limits,basis=_limits(r)
            self.assertEqual(limits['load_cement_002']['2026-10:00'],30)
        r.training_end_day=r.start_day
        with patch.object(r,'_initial_contract_forecast',return_value=1.):
            self.assertEqual(_limits(r)[0]['load_cement_002']['2026-10:00'],1)
        with patch.object(r,'_initial_contract_forecast',return_value=.999):
            self.assertEqual(_limits(r)[0]['load_cement_002']['2026-10:00'],0)
        bids=[dict(actor=a,side=side,price_ticks=p,quantity_units=q) for a,side,p,q in [('a','buy',100,10),('b','buy',90,10),('c','sell',50,10)]]
        result=clear_product(bids)
        self.assertEqual(result['price_ticks_fraction'],[75,1])
        self.assertEqual(result['allocations']['b'],0)

    def test_prorata_permutation_and_price(self):
        bids=[dict(actor=a,side=s,price_ticks=p,quantity_units=q) for a,s,p,q in [('b1','buy',100,10),('b2','buy',100,30),('s','sell',80,20)]]
        result=clear_product(bids)
        self.assertEqual(result['allocations'],{'b1':5,'b2':15,'s':20})
        for perm in permutations(bids):self.assertEqual(result,clear_product(perm))
        self.assertEqual(sum(split_units(1000000000,list(range(31))).values()),1000000000)

    def test_sealed_replacement_clear_atomic_and_replay(self):
        r=make_room();buyer='load_cement_002';seller='gen_hydro_001';product='2026-10:12'
        r.assign_seat(buyer,'buyer',token_hash('buyer'));r.assign_seat(seller,'seller',token_hash('seller'))
        with self.assertRaises(ValueError):r.start()
        open_bidding(r)
        with self.assertRaises(ValueError):r.assign_seat('gen_solar_001','late',token_hash('late'))
        q=min(6,r.preseason['limits'][buyer][product],r.preseason['limits'][seller][product])
        rows=[{'product_id':product,'quantity_mwh':q,'price_yuan_per_mwh':200}]
        submit(r,buyer,rows,'request-buyer',0);submit(r,buyer,rows,'request-buyer',0)
        self.assertEqual(r.preseason['revision'][buyer],1)
        before=deepcopy(r.preseason)
        with self.assertRaises(ValueError):submit(r,buyer,[{**rows[0],'quantity_mwh':999999}],'request-invalid',1)
        self.assertEqual(before,r.preseason)
        self.assertEqual(snapshot(r,seller)['own_bids'],{})
        self.assertNotIn('bids',snapshot(r,None,True))
        with self.assertRaises(PermissionError):r.export('host')
        with self.assertRaises(PermissionError):server.capture_training_export('testroom0001',r)
        submit(r,seller,[{**rows[0],'price_yuan_per_mwh':100}],'request-seller',0)
        # A failed commit must not publish the candidate's closed state/contracts.
        with patch.object(server,'save_room',side_effect=OSError('synthetic write failure')):
            with self.assertRaises(server.RoomCommitError):server._clock_candidate(r,'testroom0001',close_bidding,freeze_on_operation_error=False,freeze_on_save_error=False)
        self.assertEqual(r.preseason['phase'],'bidding');self.assertEqual(r._baseline(buyer,date(2026,10,1),12),0)
        self.assertIsNone(r.clock.error)
        close_bidding(r);count=len(r.commands);close_bidding(r);self.assertEqual(count,len(r.commands))
        self.assertEqual(len(r.market.trades),0)
        self.assertEqual(r.market.actions_used(buyer),0)
        self.assertAlmostEqual(sum(r._baseline(buyer,date(2026,10,d),12) for d in range(1,4)),q)
        self.assertAlmostEqual(sum(r._baseline(seller,date(2026,10,d),12) for d in range(1,4)),-q)
        self.assertEqual(r._baseline(buyer,date(2026,10,4),12),0)
        r.start()
        with TemporaryDirectory() as td:
            server.save_room('testroom0001',r,directory=Path(td));rr=server.load_room('testroom0001',directory=Path(td))
            self.assertEqual(rr.preseason,r.preseason);self.assertEqual(rr.contract_book.records,r.contract_book.records)
            self.assertEqual(rr.day_ahead_results,r.day_ahead_results)
        self.assertEqual(r.contract_book.manifest['origin'],'paired_preseason_allocations')

    def test_npcs_and_abstainer(self):
        r=make_room(True);actor='load_cement_002';r.assign_seat(actor,'abstain',token_hash('member'))
        open_bidding(r);self.assertTrue(any(r.preseason['bids'].values()))
        self.assertNotIn(actor,r.preseason['bids'])
        close_bidding(r)
        self.assertTrue(all(r._baseline(actor,date(2026,10,1),h)==0 for h in range(24)))
        self.assertEqual(sum(r._baseline(a,date(2026,10,1),12) for a in r.participants if r.participants[a].claimable),0)

if __name__=='__main__':unittest.main()
