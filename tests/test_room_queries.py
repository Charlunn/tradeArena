from datetime import date
from unittest import TestCase
from unittest.mock import patch

from arena.config import load_rules_for_date
from arena.core import Trade
from arena.room import TrainingRoom, token_hash


class RoomQueryTests(TestCase):
    def make_room(self):
        day = date(2026, 10, 28)
        room = TrainingRoom(load_rules_for_date(day), day, 13,
                            token_hash("host"), token_hash("INVITE"))
        room.join("INVITE", "load_cement_002", "甲", token_hash("member"))
        return room

    def test_complete_own_trades_weighted_contract_and_host_boundary(self):
        room = self.make_room()
        day = date(2026, 10, 30)
        seat = "load_cement_002"
        room.market.trades = [Trade(i, seat, "other", day, 0, .01, .2, i, i)
                              for i in range(65)]
        room.market.trades.append(Trade(66, "other", "elsewhere", day, 1, 2, .3, 1, 2))
        room.market.trades.append(Trade(67, "other", seat, day, 0, .1, .3, 3, 4))
        query = room.snapshot("member")["query_data"]
        self.assertEqual(len(query["trades"]), 66)
        contract = next(row for row in query["contracts"]
                        if row["delivery_day"] == day.isoformat() and row["period"] == 0)
        opening = next(r for r in room.contract_book.records
                       if r["actor_id"] == seat and r["delivery_day"] == day.isoformat())
        base = opening["quantity_mwh"][0]
        self.assertAlmostEqual(contract["quantity_mwh"], base + .55, places=6)
        self.assertAlmostEqual(contract["price_yuan_per_mwh"],
                               (base * opening["price_yuan_per_kwh"][0] + .65 * .2 - .1 * .3)
                               * 1000 / (base + .55), places=6)
        host = room.snapshot("host")["query_data"]
        self.assertEqual(host["contracts"], [])
        self.assertEqual(host["trades"], [])
        self.assertEqual(host["settlements"], [])

    def test_realtime_publication_and_independent_replayable_day_ahead(self):
        room = self.make_room()
        self.assertEqual(room.snapshot("member")["query_data"]["day_ahead"], [])
        room.start()
        with patch.object(room.scenario, "prices", side_effect=AssertionError("future actual accessed")):
            first = room.snapshot("member")["query_data"]
            self.assertEqual([row["day"] for row in first["day_ahead"]], ["2026-10-28"])
            self.assertFalse(first["day_ahead"][0]["forecast"])
            self.assertEqual(first["day_ahead"][0]["source"], "forecast-sequential-dc-v2")
            self.assertEqual(first["day_ahead"][0]["published_step"], 0)
            self.assertEqual(first["day_ahead"], room.snapshot("member")["query_data"]["day_ahead"])
        self.assertEqual(len(first["realtime"][0]["prices"]), 40)
        room.advance_tick()
        query = room.snapshot("member")["query_data"]
        self.assertEqual(len(query["realtime"][0]["prices"]), 41)
        room.advance_day()
        query = room.snapshot("member")["query_data"]
        self.assertEqual(len(query["realtime"][0]["prices"]), room.rules.periods_per_day * room.rules.points_per_period)
        self.assertEqual([row["day"] for row in query["day_ahead"]], ["2026-10-28", "2026-10-29"])
        self.assertEqual(query["day_ahead"][1]["published_step"], 96)
        self.assertEqual(query["day_ahead"][0], first["day_ahead"][0])
        self.assertEqual(len(query["settlements"]), 1)
        self.assertEqual(len(query["settlements"][0]["point_rows"]), room.rules.periods_per_day * room.rules.points_per_period)

