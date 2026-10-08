"""One room crosses calendar months without reopening old accounts or physics."""
from copy import deepcopy
from dataclasses import asdict, replace
from datetime import date
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from arena import server
from arena.config import load_rules_for_date
from arena.room import TrainingRoom, token_hash
from test_shared_physical import tiny_room

START = date(2026, 10, 29)
END = date(2026, 11, 5)
BUYER = "load_cement_002"
SELLER = "gen_thermal_001"


def cross_room(**kwargs):
    template = tiny_room()
    end = kwargs.pop("training_end_day", END)
    return TrainingRoom(replace(load_rules_for_date(START), initial_user_contract_ratio=0.),
        START, 73, token_hash("host"), token_hash("invite"),
        roster_saved=[asdict(p) for p in template.roster],
        roster_settings=template.roster_settings, physical_options={"npc_enabled":False},
        training_end_day=end, **kwargs)


def trade(room, day, hour, price):
    room.submit(SELLER, "sell", day, hour, price, .01)
    room.submit(BUYER, "buy", day, hour, price, .01)


class CrossMonthEngineTests(unittest.TestCase):
    def test_second_natural_month_finalization_appends_only_its_own_adjustments(self):
        room=cross_room(training_end_day=date(2026,11,30));room.start()
        trade(room,date(2026,10,31),8,.284)
        for _ in range(3): room.advance_day()
        october=deepcopy(room.monthly_adjustment_ledger)
        october_bills=deepcopy(room.display_settlements(BUYER)[:3])
        room.advance_day()
        trade(room,date(2026,11,4),8,.18)
        while not room.finished: room.advance_day()
        self.assertTrue(room.financial_finalized)
        self.assertEqual(set(room.finalized_months),{"2026-10","2026-11"})
        self.assertEqual(room.monthly_adjustment_ledger[:288],october)
        self.assertEqual(room.display_settlements(BUYER)[:3],october_bills)
        self.assertEqual(len(room.monthly_adjustment_ledger),33*96)
        self.assertTrue(all(r["calendar_month"]=="2026-11" for r in room.monthly_adjustment_ledger[288:]))
        for actor,adjustments in room.settlement_adjustments.items():
            self.assertEqual(len({r["id"] for r in adjustments}),len(adjustments))
            for row in adjustments:
                self.assertEqual(row["calendar_month"],row["delivery_day"][:7])
        november=room._interval_account(BUYER,room.physical.rows[288+8*4])
        self.assertAlmostEqual(november["contract_price_yuan_per_kwh"],.18)
        self.assertEqual(november["settlement_status"],"final")

    def test_same_identity_monthly_actions_frozen_october_and_continuous_physics(self):
        room = cross_room()
        room.room_id = "crossmonth01"
        room.assign_seat(BUYER, "member", token_hash("member"))
        seat = room.seats[BUYER]
        physical = room.physical
        room.start()
        originals = deepcopy(room.physical.rows)
        room.set_battery_plan("vpp_001", .02)
        opening = deepcopy(room.contract_book.records)
        self.assertEqual([m["calendar_month"] for m in room.contract_book.manifest["months"]], ["2026-10", "2026-11"])
        trade(room, date(2026,10,31), 8, .284)
        self.assertEqual(room.market.actions_used(BUYER), 1)
        with self.assertRaises(ValueError):
            room.submit(BUYER, "buy", date(2026,11,4), 8, .18, .01)
        for _ in range(2):
            room.advance_day()
            self.assertIsNone(room.earliest_delivery)
            self.assertFalse(room.finished)
        room.advance_day()
        self.assertIs(room.physical, physical)
        self.assertIs(room.seats[BUYER], seat)
        self.assertEqual(room.trading_day, date(2026,11,1))
        self.assertEqual(room.earliest_delivery, date(2026,11,3))
        self.assertEqual(room.month_end, END)
        self.assertEqual(room.market.actions_used(BUYER), 0)
        self.assertEqual(room.market._actions[(BUYER,2026,10)], 1)
        self.assertEqual(room.authenticate("member"), (False, BUYER))
        self.assertFalse(room.financial_finalized)
        self.assertEqual(room.physical.rows[:40], originals)
        october_originals = deepcopy(room.physical.rows[:288])
        october_bills = deepcopy(room.settlements)
        october_adjustments = deepcopy(room.settlement_adjustments)
        october_pool = deepcopy(room.monthly_adjustment_ledger)
        october_accounts = deepcopy([room._interval_account(BUYER,r) for r in room.physical.rows[:288]])
        cutoff = room.finalized_months["2026-10"]["as_of_trade_count"]
        self.assertEqual(cutoff, 1)
        self.assertTrue(october_accounts[9*4]["recovery_pending"])
        self.assertAlmostEqual(october_accounts[8*4]["contract_price_yuan_per_kwh"], .284)
        self.assertTrue(all(r["calendar_month"] == "2026-10" for r in october_pool))
        with self.assertRaises(ValueError):
            trade(room,date(2026,11,3),9,.18)  # Nov 1 remains a Sunday.
        room.advance_day()
        self.assertEqual(room.trading_day, date(2026,11,2))
        trade(room,date(2026,11,4),9,.18)
        trade(room,date(2026,11,5),9,.20)
        self.assertEqual(room.market.actions_used(BUYER),2)
        with self.assertRaises(ValueError):
            room.submit(BUYER,"buy",date(2026,10,31),9,.18,.01)
        while not room.finished: room.advance_day()
        self.assertEqual(len(room.physical.rows), 8*96)
        self.assertEqual([r["step"] for r in room.physical.rows],list(range(8*96)))
        self.assertEqual(room.physical.rows[:288], october_originals)
        self.assertEqual(room.settlement_adjustments, october_adjustments)
        self.assertEqual(room.monthly_adjustment_ledger, october_pool)
        self.assertEqual([room._interval_account(BUYER,r) for r in room.physical.rows[:288]], october_accounts)
        self.assertEqual(room.settlements[BUYER][:3],october_bills[BUYER])
        self.assertEqual(room.finalized_months["2026-10"]["as_of_trade_count"],cutoff)
        self.assertEqual(room.contract_book.records,opening)
        self.assertFalse(room.financial_finalized)
        bills=room.display_settlements(BUYER)
        financial=room.world_snapshot(organizer=True)["financial_status"]
        self.assertEqual(financial["phase"],"pending_reference")
        self.assertEqual(financial["pending_reference_points"],sum(m["pending_reference_points"] for m in financial["months"]))
        self.assertTrue(financial["known_amount_only"])
        self.assertTrue(all(b["calendar_month_finalized"] for b in bills[:3]))
        self.assertTrue(all(not b["calendar_month_finalized"] for b in bills[3:]))
        self.assertEqual(bills[0]["point_rows"][8*4]["settlement_status"],"final")
        self.assertTrue(bills[0]["point_rows"][9*4]["recovery_pending"])
        novref=room.contract_book.reference(BUYER,date(2026,11,1),9,room.market.trades)
        self.assertAlmostEqual(novref["price_yuan_per_kwh"],.19)
        octref=room.contract_book.reference(BUYER,date(2026,10,1),9,room.market.trades)
        self.assertIsNone(octref["price_yuan_per_kwh"])
        for previous,current in zip(room.physical.rows,room.physical.rows[1:]):
            for owner,flow in current["water"].items():
                self.assertAlmostEqual(flow["before_m3"],previous["water"][owner]["after_m3"])
            for owner,flow in current["storage"].items():
                self.assertAlmostEqual(flow["before_mwh"],previous["storage"][owner]["after_mwh"])
        for actor,state in room.physical.production_state.items():
            task=sum(row["tasks_added_units"].get(actor,0.) for row in room.physical.rows)
            produced=sum(row["produced_units"].get(actor,0.) for row in room.physical.rows)
            self.assertAlmostEqual(state["task_units"],task)
            self.assertAlmostEqual(state["produced_units"],produced)
            self.assertAlmostEqual(state["remaining_units"],task-produced)
        self.assertEqual(room.battery_plans["vpp_001"],.02)
        room._finalize_month(date(2026,10,31))
        self.assertEqual(room.monthly_adjustment_ledger,october_pool)

    def test_save_load_exact_replay_and_auditable_crossmonth_zip(self):
        room=cross_room(); room.start()
        trade(room,date(2026,10,31),8,.284)
        for _ in range(4): room.advance_day()
        trade(room,date(2026,11,4),9,.18)
        with TemporaryDirectory() as directory:
            folder=Path(directory)
            server.save_room("crossmonth01",room,directory=folder)
            restored=server.load_room("crossmonth01",directory=folder)
            self.assertEqual(restored.training_end_day,END)
            self.assertEqual(restored.clock_cursor(),room.clock_cursor())
            self.assertEqual(restored.commands,room.commands)
            self.assertEqual(restored.market.events,room.market.events)
            self.assertEqual(restored.physical.rows,room.physical.rows)
            self.assertEqual(restored.physical.generator_state,room.physical.generator_state)
            self.assertEqual(restored.physical.production_state,room.physical.production_state)
            self.assertEqual(restored.physical.batteries,room.physical.batteries)
            self.assertEqual(restored.interval_ledger,room.interval_ledger)
            self.assertEqual(restored.finalized_months,room.finalized_months)
            for candidate in (room,restored):
                while not candidate.finished: candidate.advance_day()
            self.assertEqual(restored.export("host"),room.export("host"))
            with patch.object(server,"ROOM_DATA",folder):
                exported=server.training_export("crossmonth01",room)
                buffer=BytesIO();server.write_training_archive("crossmonth01",room,buffer)
            with ZipFile(buffer) as archive:
                config=json.loads(archive.read("configuration.json"))
                rows=[json.loads(line) for line in archive.open("physical_rows.jsonl")]
                pool=[json.loads(line) for line in archive.open("monthly_adjustment_ledger.jsonl")]
                bills=[json.loads(line) for line in archive.open("final_settlements.jsonl")]
            self.assertEqual(config["training_end_day"],END.isoformat())
            self.assertEqual(config["finalized_months"],room.finalized_months)
            self.assertEqual(len(rows),768)
            self.assertEqual(pool,room.monthly_adjustment_ledger)
            self.assertEqual(exported["financial_status"]["months"],room.financial_months())
            self.assertFalse(config["financial_finalized"])
            self.assertTrue(any(b["calendar_month_finalized"] for b in bills))
            self.assertTrue(any(not b["calendar_month_finalized"] for b in bills))

    def test_old_single_and_default_full_month_still_use_same_physical_prefix(self):
        template=tiny_room()
        options=dict(roster_saved=[asdict(p) for p in template.roster],roster_settings=template.roster_settings,
                     physical_options={"npc_enabled":False})
        single=TrainingRoom(load_rules_for_date(START),START,73,token_hash("host"),token_hash("invite"),horizon_days=1,**options)
        full=TrainingRoom(load_rules_for_date(START),START,73,token_hash("host"),token_hash("invite"),**options)
        self.assertEqual(single.training_end_day,date(2026,10,31))
        self.assertEqual(full.training_end_day,date(2026,10,31))
        for room in (single,full):
            room.start()
            while not room.finished: room.advance_day()
        self.assertEqual(single.physical.rows,full.physical.rows)


if __name__ == "__main__": unittest.main()
