"""Independent balance and causal-history checks for the shared authority."""
from copy import deepcopy
from dataclasses import asdict, replace
from datetime import date, timedelta
import unittest
from unittest.mock import patch

from arena.config import load_rules_for_date
from arena.room import TrainingRoom, token_hash
from arena.roster import make_roster
from arena.physical_world import WATER_MWH_PER_M3


def tiny_room(**options):
    day=date(2026,10,28); original={p.id:p for p in make_roster()}
    seats=[original['gen_'+kind+'_001'] for kind in ('solar','wind','hydro','thermal')]
    direct=replace(original['load_cement_002'],kind='industrial',side='buy',retailer_id=None,claimable=True)
    customer=replace(original['load_food_processing_010'],kind='retail_customer',side='none',retailer_id='vpp_001',claimable=False)
    vpp=replace(original['vpp_001'],client_ids=(customer.id,))
    seats += [direct,customer,vpp]
    physical_options = {'npc_enabled': False, **options.pop('physical_options', {})}
    return TrainingRoom(load_rules_for_date(day),day,73,token_hash('host'),token_hash('invite'),
                        roster_saved=[asdict(p) for p in seats],
                        roster_settings={'generation_scale':1,'industry_base_load_factor':.07},
                        physical_options=physical_options,**options)


class SharedPhysicalTests(unittest.TestCase):
    def test_registered_ownership_and_dc_balance_independent_of_contracts(self):
        r=tiny_room(horizon_days=1); r.start(); before=deepcopy(r.physical.rows)
        day=r.start_day+timedelta(days=2)
        r.submit('gen_thermal_001','sell',day,18,.18,.1)
        r.submit('load_cement_002','buy',day,18,.20,.1)
        self.assertEqual(before,r.physical.rows)
        self.assertEqual(len(r.market.trades),1)
        self.assertEqual(r.physical.step,40)
        for row in r.physical.rows:
            meters=row['meters_mwh']; self.assertAlmostEqual(sum(meters.values()),0,places=7)
            self.assertNotIn('vpp_001',meters)
            self.assertIn('load_food_processing_010',meters)
            self.assertAlmostEqual(r.physical.account_meter(row,r.participants['vpp_001']),
                                   meters['load_food_processing_010']+meters['battery:vpp_001'],places=8)
            for line in row['lines']:
                flow=row['flows_mw'][line['id']]
                self.assertLessEqual(abs(flow),line['capacity_mw']+1e-7)
                self.assertAlmostEqual(flow,100*(row['angles_rad'][line['source']]-row['angles_rad'][line['target']])/line['reactance_pu'],places=6)
            for ledger in r.interval_ledger:
                self.assertAlmostEqual(ledger['sum_contract_mwh'],0,places=7)
                self.assertAlmostEqual(ledger['sum_contract_cash_yuan'],0,places=7)
                self.assertAlmostEqual(ledger['account_cash_yuan']+ledger['clearing_pool_cash_yuan'],0,places=7)
                self.assertAlmostEqual(ledger['clearing_pool_cash_yuan'],sum(ledger['clearing_pool_components'].values()),places=6)

    def test_storage_hydro_and_task_inventory_survive_midnight(self):
        r=tiny_room(horizon_days=1);r.start();r.set_battery_plan('vpp_001',1.)
        r.advance_day()
        self.assertEqual(r.physical.step,136)
        self.assertEqual(len(r.physical.day_rows(r.start_day)),96)
        for row in r.physical.rows:
            for water in row['water'].values():
                self.assertAlmostEqual(water['after_m3'],water['before_m3']+water['inflow_m3']-water['spill_m3']-water['release_m3'],places=6)
            for storage in row['storage'].values():
                eta=storage['efficiency']
                self.assertAlmostEqual(storage['after_mwh'],storage['before_mwh']+eta*storage['charge_mwh']-storage['discharge_mwh']/eta,places=8)
                self.assertFalse(storage['charge_mwh']>0 and storage['discharge_mwh']>0)
        midnight=r.physical.rows[96]
        previous=r.physical.rows[95]
        self.assertEqual(midnight['storage']['vpp_001']['before_mwh'],previous['storage']['vpp_001']['after_mwh'])
        self.assertEqual(midnight['water']['gen_hydro_001']['before_m3'],previous['water']['gen_hydro_001']['after_m3'])
        state=r.physical.production_state['load_cement_002']
        self.assertAlmostEqual(state['task_units'],state['produced_units']+state['remaining_units'],places=7)
        r.set_battery_plan('vpp_001',-1.);r.advance_tick()
        self.assertGreater(r.physical.rows[-1]['storage']['vpp_001']['discharge_mwh'],0)

    def test_forecast_reads_do_not_advance_or_expose_future_actuals(self):
        a=tiny_room();b=tiny_room();a.start();b.start()
        initial=deepcopy(a.physical.rows);f=a.physical.forecast()
        for _ in range(3):a.world_snapshot('vpp_001');a.snapshot('host');a.physical.forecast()
        f['points'][0]['solar_factor']=9999
        self.assertNotEqual(a.physical.forecast()['points'][0]['solar_factor'],9999)
        self.assertEqual(initial,a.physical.rows)
        self.assertEqual(a.scenario.prices(a.start_day+timedelta(days=2)),[])
        a.advance_tick();b.advance_tick();self.assertEqual(a.physical.rows,b.physical.rows)
        self.assertEqual(a.world_snapshot('vpp_001')['step'],41)
        self.assertEqual(len(a.world_snapshot('vpp_001')['own_ledger']),41)

    def test_physical_failure_commits_neither_inventory_nor_cash(self):
        r=tiny_room();r.start();state=deepcopy(r.physical.generator_state);rows=deepcopy(r.physical.rows);ledger=deepcopy(r.interval_ledger)
        with patch('arena.physical_world.dc_dispatch',side_effect=RuntimeError('solver failed')):
            with self.assertRaises(RuntimeError):r.advance_tick()
        self.assertEqual(state,r.physical.generator_state);self.assertEqual(rows,r.physical.rows);self.assertEqual(ledger,r.interval_ledger)
        self.assertEqual(r.current_point,40)

    def test_balanced_meter_tampering_cannot_hide_in_the_clearing_pool(self):
        r=tiny_room();r.start()
        row,state=r.physical.propose(r.trading_day,r.current_point,r.generation_plans)
        row['meters_mwh']['load_cement_002']+=.01
        row['meters_mwh']['background:west']-=.01
        self.assertAlmostEqual(sum(row['meters_mwh'].values()),0,places=7)
        before=deepcopy(r.physical.rows)
        with patch.object(r.physical,'propose',return_value=(row,state)):
            with self.assertRaisesRegex(ValueError,'nodal energy'):r.advance_tick()
        self.assertEqual(r.physical.rows,before)
        self.assertEqual(r.current_point,40)

    def test_batch_rejection_cannot_leave_orders_in_live_indexes(self):
        r=tiny_room();r.start();day=r.start_day+timedelta(days=2)
        requests=[{'side':'buy','delivery_day':day.isoformat(),'period':hour,'price':.1,'quantity_mwh':.001} for hour in (0,1)]
        requests[1]['price']=999
        with self.assertRaises(ValueError):r.submit_batch('load_cement_002',requests)
        self.assertEqual(r.market.orders,{})
        self.assertEqual(list(r.market.orders_for(day,0)),[])
        self.assertEqual(r.market.actions_used('load_cement_002'),0)

    def test_solo_midnight_and_room_ten_am_share_one_physical_prefix(self):
        from arena.game import GameSession
        day=date(2026,10,28)
        solo=GameSession(load_rules_for_date(day),day,55,production_profile="cement",network_enabled=True)
        room=deepcopy(solo._training_room)
        for _ in range(40):solo.advance_tick()
        room._open_day()
        self.assertEqual(solo.physical.rows,room.physical.rows)
        self.assertEqual(solo._training_room.interval_ledger,room.interval_ledger)
        self.assertEqual(len(room.physical.rows),40)

    def test_teacher_event_is_published_only_after_its_physical_interval(self):
        r=tiny_room();r.physical.options['scenario']='outage';r.start()
        self.assertFalse(any(n['source']=='teacher_scenario' for n in r.world_snapshot().get('public_notices',[]) if 'source' in n))
        r.advance_tick()
        notices=r.world_snapshot()['public_notices']
        self.assertTrue(any(n.get('source')=='teacher_scenario' and n['published_step']==41 for n in notices))
        self.assertTrue(all(n['published_step']<=41 for n in notices))

    def test_single_delivery_and_multi_share_identical_physical_prefix(self):
        single=tiny_room(horizon_days=1);multi=tiny_room(horizon_days=2)
        self.assertEqual(single.training_end_day,single.start_day+timedelta(days=2))
        single.start();multi.start();single.advance_day();multi.advance_day()
        self.assertEqual(single.physical.rows,multi.physical.rows)
        while not single.finished:single.advance_day()
        self.assertEqual(len(single.physical.rows),3*96)
        bill=single.settlements['load_cement_002'][-1]
        rows=single.world_snapshot('load_cement_002')['own_ledger'][-96:]
        self.assertAlmostEqual(bill.total_yuan,round(sum(p['cash_yuan'] for p in rows),2),places=2)
        self.assertEqual(len(bill.point_rows),96)


if __name__=='__main__':unittest.main()
