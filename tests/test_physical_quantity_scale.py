"""Common synthetic quantity scaling: real physical/replay paths, not price fitting."""
from copy import deepcopy
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from arena.room import TrainingRoom,token_hash
from arena.config import load_rules_for_date
from arena.server import save_room,load_room
from tests.test_shared_physical import tiny_room
from dataclasses import asdict


def room(multiplier=1, base=1):
    template=tiny_room()
    return TrainingRoom(load_rules_for_date(template.start_day), template.start_day,73,
        token_hash('host'),token_hash('invite'),roster_saved=[asdict(p) for p in template.roster],
        roster_settings={'generation_scale':base,'industry_base_load_factor':.07,
                         'physical_quantity_multiplier':multiplier},
        physical_options={'npc_enabled':False,'west_east_capacity_mw':2*base},horizon_days=1)

class PhysicalQuantityScaleTests(unittest.TestCase):
    def test_common_scale_covers_world_forecasts_inventory_and_dispatch(self):
        a,b=room(),room(30)
        for key,asset in a.physical.assets.items():
            if 'capacity_mw' in asset:
                self.assertAlmostEqual(b.physical.assets[key]['capacity_mw'],30*asset['capacity_mw'])
        for key,model in a.production.items():
            for hour in (0,12,18):
                self.assertAlmostEqual(b.production[key].forecast_hourly(a.start_day,hour),30*model.forecast_hourly(a.start_day,hour),delta=.0031)
        self.assertEqual(b.rules.max_order_quantity_mwh,30*a.rules.max_order_quantity_mwh)
        self.assertEqual(b.physical.batteries['vpp_001']['capacity_mwh'],30*a.physical.batteries['vpp_001']['capacity_mwh'])
        a.start();b.start()
        a.set_battery_plan('vpp_001',1);b.set_battery_plan('vpp_001',30)
        a.advance_tick();b.advance_tick()
        for ra,rb in zip(a.physical.rows,b.physical.rows):
            for node in ra['requested_mw']:
                self.assertAlmostEqual(rb['requested_mw'][node],30*ra['requested_mw'][node],delta=.0031)
            self.assertAlmostEqual(sum(rb['meters_mwh'].values()),0,places=5)
            self.assertAlmostEqual(rb['user_price_yuan_per_mwh'],ra['user_price_yuan_per_mwh'],places=5)
            for line in rb['lines']:
                self.assertAlmostEqual(rb['flows_mw'][line['id']],line['base_mva']*(rb['angles_rad'][line['source']]-rb['angles_rad'][line['target']])/line['reactance_pu'],places=5)
        self.assertEqual(a.day_ahead_results[a.start_day.isoformat()]['prices'],b.day_ahead_results[b.start_day.isoformat()]['prices'])

    def test_saved_absolute_quantities_restore_once_and_reject_factor_change(self):
        r=room(30);r.start();r.advance_tick()
        with TemporaryDirectory() as td:
            save_room('scale3000001',r,directory=Path(td));restored=load_room('scale3000001',directory=Path(td))
            self.assertEqual(restored.rules,r.rules)
            self.assertEqual(restored.physical.assets,r.physical.assets)
            self.assertEqual(restored.physical.batteries,r.physical.batteries)
            self.assertEqual(list(restored.physical.rows),list(r.physical.rows))
            self.assertEqual(restored.physical.lines,r.physical.lines)
        bad=deepcopy(r.roster_settings);bad['physical_quantity_multiplier']=20
        with self.assertRaisesRegex(ValueError,'cannot be changed'):
            TrainingRoom(r.rules,r.start_day,73,r.host_digest,r.invite_digest,roster_settings=bad)

    def test_invalid_or_unbound_scaled_snapshot_rejected(self):
        for value in (0,-1,float('nan'),float('inf'),101,True,'30'):
            with self.subTest(value=value), self.assertRaises(ValueError):room(value)
        r=room()
        with self.assertRaisesRegex(ValueError,'fresh inputs'):
            TrainingRoom(r.rules,r.start_day,73,r.host_digest,r.invite_digest,
                         roster_settings={'physical_quantity_multiplier':30},generation_snapshot=r.generation_snapshot)

    def test_boolean_lines_and_empty_restored_profiles_rejected(self):
        r = room(30)
        for key in ("west_central_capacity_mw", "east_central_capacity_mw", "west_east_capacity_mw"):
            kwargs = {"physical_options": {key: True}} if key == "west_east_capacity_mw" else {"scenario_controls": {key: True}}
            with self.subTest(line=key), self.assertRaisesRegex(ValueError, "unscaled line"):
                TrainingRoom(load_rules_for_date(r.start_day), r.start_day, 73, r.host_digest,
                             r.invite_digest, roster_settings={"physical_quantity_multiplier": 30}, **kwargs)
        for empty in ({}, None):
            snapshots={key:dict(model.profile) for key,model in r.production.items()}
            snapshots[next(iter(snapshots))] = empty
            with self.subTest(empty=empty), self.assertRaisesRegex(ValueError, "nonempty factory"):
                TrainingRoom(r.rules, r.start_day, 73, r.host_digest, r.invite_digest,
                             scenario_controls=r.scenario_controls, physical_options=r.physical_options,
                             roster_settings=r.roster_settings, roster_saved=[asdict(p) for p in r.roster],
                             profile_snapshots=snapshots, generation_snapshot=r.generation_snapshot)

if __name__=='__main__':unittest.main()
