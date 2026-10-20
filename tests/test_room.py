import json
from copy import deepcopy
from datetime import date
from http.server import ThreadingHTTPServer
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from arena.config import load_rules_for_date
from arena.core import Market
from arena.room import TrainingRoom, token_hash
from arena.roster import make_roster, roster_summary
from arena.presets import month_preset
import arena.server as arena_server


def room() -> TrainingRoom:
    day = date(2026, 10, 28)
    return TrainingRoom(load_rules_for_date(day), day, 13,
                        token_hash("organizer-token"), token_hash("INVITE42"))


class RoomTests(unittest.TestCase):
    def test_batch_24_then_cancel_24_costs_25_and_replays(self):
        match = room()
        match.join("INVITE42", "load_cement_002", "甲", token_hash("batch-token"))
        match.start()
        seat = "load_cement_002"
        orders = [{"side": "buy", "delivery_day": "2026-10-30", "period": hour,
                   "price": match.rules.fusion_price_min, "quantity_mwh": 0.001}
                  for hour in range(24)]
        result = match.submit_batch(seat, orders)
        self.assertEqual(match.market.actions_used(seat), 1)
        for item in result:
            match.cancel_period(seat, [item["id"]])
        self.assertEqual(match.market.actions_used(seat), 25)
        replayed = Market.replay(match.rules, match.start_day, match.market.events)
        self.assertEqual(replayed.actions_used(seat), 25)
        match.submit(seat, "buy", date(2026, 10, 30), 0, match.rules.fusion_price_min, .001)
        self.assertEqual(match.market.actions_used(seat), 26)
        prior_root = arena_server.ROOM_DATA
        try:
            with TemporaryDirectory() as directory:
                arena_server.ROOM_DATA = Path(directory)
                arena_server.save_room("batchtest001", match)
                restored = arena_server.load_room("batchtest001")
                self.assertEqual(restored.market.actions_used(seat), 26)
                self.assertEqual(restored.market.events, match.market.events)
        finally:
            arena_server.ROOM_DATA = prior_root

    def test_cancellation_rejects_multiple_periods_and_counts_same_period_once(self):
        match = room()
        match.join("INVITE42", "load_cement_002", "甲", token_hash("batch-token"))
        match.start()
        seat = "load_cement_002"
        result = match.submit_batch(seat, [{"side": "buy", "delivery_day": "2026-10-30",
            "period": hour, "price": match.rules.fusion_price_min, "quantity_mwh": .001} for hour in [0, 1]])
        with self.assertRaisesRegex(ValueError, "multiple periods"):
            match.cancel_period(seat, [item["id"] for item in result])
        self.assertEqual(match.market.actions_used(seat), 1)
        extra = match.submit(seat, "buy", date(2026, 10, 30), 0, match.rules.fusion_price_min, .001)
        match.cancel_period(seat, [result[0]["id"], extra["id"]])
        self.assertEqual(match.market.actions_used(seat), 3)
        self.assertEqual(Market.replay(match.rules, match.start_day, match.market.events).actions_used(seat), 3)

    def test_batch_invalid_row_is_atomic_and_one_remaining_action_suffices(self):
        match = room()
        match.join("INVITE42", "load_cement_002", "甲", token_hash("batch-token"))
        match.start()
        seat = "load_cement_002"
        orders = [{"side": "buy", "delivery_day": "2026-10-30", "period": hour,
                   "price": match.rules.fusion_price_min, "quantity_mwh": .001}
                  for hour in range(24)]
        before = len(match.market.events)
        orders[-1]["price"] = float("nan")
        with self.assertRaises(ValueError):
            match.submit_batch(seat, orders)
        self.assertEqual(len(match.market.events), before)
        self.assertEqual(match.market.actions_used(seat), 0)
        orders[-1]["price"] = match.rules.fusion_price_min
        match.market._actions[(seat, 2026, 10)] = match.rules.max_monthly_actions - 1
        match.submit_batch(seat, orders)
        self.assertEqual(match.market.actions_used(seat), match.rules.max_monthly_actions)
        with self.assertRaises(ValueError):
            match.submit_batch(seat, orders)

    def test_large_generator_can_move_tight_market_more_than_small_generator(self):
        day = date(2026, 10, 28)
        delivery = date(2026, 10, 30)
        controls = {"load_factor": 1.0, "import_capacity_factor": 1.4}

        def make():
            match = TrainingRoom(load_rules_for_date(day), day, 11,
                                 token_hash("host"), token_hash("invite"), controls)
            match.start()
            return match

        large = make()
        baseline = deepcopy(large)
        self.assertEqual(large.scenario.prices(delivery), [])
        large_quotes = large._ai_quotes(large.participants["gen_thermal_001"],
                                        "sell", delivery, 18, 0, 10.0, Random(1))
        small_quotes = large._ai_quotes(large.participants["gen_thermal_030"],
                                        "sell", delivery, 18, 0, 10.0, Random(1))
        self.assertEqual(len(large_quotes), 2)
        self.assertEqual(len(small_quotes), 1)
        self.assertGreater(sum(q for _, q in large_quotes), 10 * sum(q for _, q in small_quotes))
        small = deepcopy(large)
        historical = deepcopy(large.physical.rows)
        large.set_generation_plan("gen_thermal_001", delivery, 0.0)
        small.set_generation_plan("gen_thermal_030", delivery, 0.0)
        self.assertEqual(large._forecast("gen_thermal_001", delivery, 18), 0)
        self.assertEqual(large.physical.rows, historical)
        for match in (baseline, large, small):
            while match.trading_day <= delivery and not match.finished:
                match.advance_day()
        large_prices = large.scenario.prices(delivery)
        self.assertEqual(len(large_prices), 96)
        thermal_total = sum(-sum(large._actual(row.id, delivery)[72:76])
                            for row in large.roster if row.kind == "generator" and row.archetype == "thermal")
        dispatched = sum(large.scenario.grid_at(delivery, point)["metered_generation"]["thermal_mw"]
                         for point in range(72, 76)) / 4
        self.assertAlmostEqual(thermal_total, dispatched, delta=.01)
        self.assertEqual(sum(large._actual("gen_thermal_001", delivery)), 0)
        self.assertEqual(sum(small._actual("gen_thermal_030", delivery)), 0)
        def unavailable_capacity(match):
            original = baseline.physical.day_rows(delivery)
            actual = match.physical.day_rows(delivery)
            return sum(sum(hi for lo,hi in before["generation_bounds"].values()) -
                       sum(hi for lo,hi in after["generation_bounds"].values())
                       for before,after in zip(original,actual))
        self.assertGreater(unavailable_capacity(large), unavailable_capacity(small) * 3)
        # Price need not rise if other physical supply substitutes or the training
        # price cap already binds. The large missing unit must alter actual supply.
        self.assertNotEqual([r["asset_generation_mw"] for r in baseline.physical.day_rows(delivery)],
                            [r["asset_generation_mw"] for r in large.physical.day_rows(delivery)])

        with TemporaryDirectory() as folder:
            old = arena_server.ROOM_DATA
            arena_server.ROOM_DATA = Path(folder)
            try:
                arena_server.save_room("largeplan123", large)
                replayed = arena_server.load_room("largeplan123")
            finally:
                arena_server.ROOM_DATA = old
        self.assertEqual(replayed.scenario.prices(delivery), large_prices)
        self.assertEqual(replayed.generation_plans, large.generation_plans)

    def test_large_buyer_can_clear_deeper_order_book(self):
        day = date(2026, 10, 28)
        delivery = date(2026, 10, 30)
        rules = load_rules_for_date(day)

        def trade_with(buyer_id):
            match = TrainingRoom(rules, day, 11, token_hash("host"), token_hash("invite"))
            match.market = Market(rules, day)
            for index, price in enumerate((.13, .15, .17), 1):
                match.market.submit(f"seller-{index}", "sell", delivery, 18, price, .2)
            row = match.participants[buyer_id]
            for price, quantity in match._ai_quotes(row, "buy", delivery, 18, 0, 10.0, Random(1)):
                match.market.submit(buyer_id, "buy", delivery, 18,
                                    round(price, 4), round(quantity, 3))
            return match.market.trades

        large = trade_with("retailer_001")
        small = trade_with("retailer_130")
        self.assertGreater(sum(trade.quantity_mwh for trade in large),
                           5 * sum(trade.quantity_mwh for trade in small))
        self.assertGreater(max(trade.price for trade in large),
                           max(trade.price for trade in small))

    def test_empty_legacy_room_can_reopen_with_new_roster(self):
        with TemporaryDirectory() as folder:
            old = arena_server.ROOM_DATA
            arena_server.ROOM_DATA = Path(folder)
            try:
                path = Path(folder) / "oldroom12345.json"
                path.write_text(json.dumps({
                    "schema_version": 1,
                    "rules": load_rules_for_date(date(2026, 10, 1)).__dict__,
                    "start_day": "2026-10-01", "seed": 42,
                    "host_digest": token_hash("organizer-token"),
                    "invite_digest": token_hash("INVITE42"),
                    "commands": []}), encoding="utf-8")
                restored = arena_server.load_room("oldroom12345")
                self.assertEqual(restored.roster_summary["total"], 1350)
                self.assertEqual(json.loads(path.read_text(encoding="utf-8"))["schema_version"], 2)
            finally:
                arena_server.ROOM_DATA = old

    def test_roster_scale_portfolios_and_annual_preset(self):
        roster = make_roster()
        summary = roster_summary(roster)
        self.assertEqual(summary["total"], 1350)
        self.assertEqual(summary["counts"]["generator"], 650)
        self.assertEqual(summary["counts"]["retail_customer"], 310)
        self.assertEqual(len(summary["industry_sectors"]), 18)
        by_id = {row.id: row for row in roster}
        for row in roster:
            if row.kind in {"retailer", "vpp"}:
                self.assertTrue(row.client_ids)
                self.assertTrue(all(by_id[client].retailer_id == row.id
                                    for client in row.client_ids))
        self.assertGreater(by_id["gen_hydro_001"].size_weight,
                           by_id["gen_hydro_060"].size_weight)
        self.assertGreater(sum(by_id[client].size_weight
                               for client in by_id["retailer_001"].client_ids),
                           10 * sum(by_id[client].size_weight
                                    for client in by_id["retailer_130"].client_ids))
        months = [month_preset(date(2026, month, 1)) for month in range(1, 13)]
        self.assertEqual(len({row["month"] for row in months}), 12)
        self.assertGreater(months[7]["controls"]["hydro_inflow"],
                           months[0]["controls"]["hydro_inflow"])

    def test_retail_portfolio_and_vpp_control_change_real_load(self):
        match = room()
        match.join("INVITE42", "retailer_001", "甲", token_hash("retail-token"))
        match.join("INVITE42", "vpp_001", "乙", token_hash("vpp-token"))
        match.start()
        day = match.trading_day
        retail = match.participants["retailer_001"]
        vpp = match.participants["vpp_001"]
        self.assertEqual(match._forecast(retail.id, day, 12),
                         round(sum(match._forecast(client, day, 12)
                                   for client in retail.client_ids), 4))
        self.assertEqual(match._forecast(vpp.id, day, 12),
                         round(sum(match._forecast(client, day, 12)
                                   for client in vpp.client_ids), 4))
        while match.current_point < 12 * 4:
            match.advance_tick()
        comparison = deepcopy(match)
        committed = deepcopy(match.physical.rows)
        match.curtail(vpp.id, 4, 0.2)
        self.assertEqual(match.physical.rows, committed)
        for _ in range(4):
            match.advance_tick(); comparison.advance_tick()
        self.assertLess(sum(match._actual(vpp.id, day)[48:52]),
                        sum(comparison._actual(vpp.id, day)[48:52]))
        for row in match.physical.rows:
            self.assertNotIn(vpp.id, row["meters_mwh"])
            self.assertAlmostEqual(match.physical.account_meter(row,vpp),
                                   sum(row["meters_mwh"][client] for client in vpp.client_ids)+row["meters_mwh"]["battery:"+vpp.id])
        match.advance_day()
        self.assertEqual(match.settlements[retail.client_ids[0]], [])
        self.assertEqual(len(match.settlements[retail.id]), 1)
        self.assertEqual(len(match.settlements[vpp.id]), 1)

    def test_two_humans_share_book_but_not_private_orders(self):
        match = room()
        match.join("INVITE42", "load_cement_002", "甲", token_hash("token-a"), "iot")
        match.join("INVITE42", "gen_thermal_001", "乙", token_hash("token-b"))
        with self.assertRaisesRegex(ValueError, "already taken"):
            match.join("INVITE42", "load_cement_002", "丙", token_hash("token-c"))
        match.start()
        delivery = date(2026, 10, 30)
        match.submit("load_cement_002", "buy", delivery, 15, 0.28, 0.1)
        match.submit("gen_thermal_001", "sell", delivery, 15, 0.08, 0.1)
        a = match.snapshot("token-a")
        b = match.snapshot("token-b")
        self.assertEqual(a["viewer"]["seat_id"], "load_cement_002")
        self.assertEqual(b["viewer"]["seat_id"], "gen_thermal_001")
        self.assertTrue(all(order["seat_id"] == "load_cement_002" for order in a["own"]["orders"]))
        self.assertTrue(all(order["seat_id"] == "gen_thermal_001" for order in b["own"]["orders"]))
        self.assertEqual(a["recent_trades"], b["recent_trades"])
        self.assertEqual(a["book"], b["book"])
        self.assertNotIn("host_summary", a)
        self.assertIn("host_summary", match.snapshot("organizer-token"))
        with self.assertRaises(PermissionError):
            match.export("token-a")

    def test_room_replay_keeps_ai_clock_and_settlement_deterministic(self):
        match = room()
        match.join("INVITE42", "load_cement_002", "甲", token_hash("token-a"), "iot")
        match.start()
        match.ai_round()
        match.advance_day()
        self.assertEqual(len(match.settlements["load_cement_002"]), 1)
        with TemporaryDirectory() as folder:
            old = arena_server.ROOM_DATA
            try:
                arena_server.ROOM_DATA = Path(folder)
                arena_server.save_room("room12345678", match)
                restored = arena_server.load_room("room12345678")
            finally:
                arena_server.ROOM_DATA = old
        self.assertEqual(restored.snapshot("token-a"), match.snapshot("token-a"))
        self.assertEqual(restored.market.events, match.market.events)

    def test_industrial_seat_schedule_changes_shared_price_and_private_load(self):
        match = room()
        match.join("INVITE42", "load_cement_002", "甲", token_hash("token-a"), "iot")
        match.start()
        delivery = date(2026, 10, 30)
        before = match.snapshot("token-a")
        old_prices = match.scenario.prices(delivery)
        match.set_production_plan("load_cement_002", delivery, "avoid_peak")
        after = match.snapshot("token-a")
        self.assertNotEqual(before["own"]["forecast_mwh"], after["own"]["forecast_mwh"])
        self.assertEqual(old_prices, [])
        self.assertEqual(match.scenario.prices(delivery), [])
        while match.current_point < 14 * 4:
            match.advance_tick()
        comparison=deepcopy(match)
        history=deepcopy(match.physical.rows)
        match.curtail("load_cement_002", 4, 0.5)
        self.assertEqual(history,match.physical.rows)
        for _ in range(4):
            match.advance_tick();comparison.advance_tick()
        self.assertLess(sum(match._actual("load_cement_002",match.trading_day)[56:60]),
                        sum(comparison._actual("load_cement_002",comparison.trading_day)[56:60]))

    def test_http_room_tokens_and_organizer_controls(self):
        with TemporaryDirectory() as folder:
            old_data, old_rooms = arena_server.ROOM_DATA, arena_server.ROOMS
            arena_server.ROOM_DATA, arena_server.ROOMS = Path(folder), {}
            server = ThreadingHTTPServer(("127.0.0.1", 0), arena_server.ArenaHandler)
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            base = f"http://127.0.0.1:{server.server_port}"

            def call(path, body=None, token=None):
                data = json.dumps(body).encode() if body is not None else None
                headers = {"Content-Type": "application/json"}
                if token:
                    headers["Authorization"] = f"Bearer {token}"
                request = Request(base + path, data=data, headers=headers)
                with urlopen(request) as response:
                    return json.load(response)

            try:
                created = call("/api/rooms", {"start_day": "2026-10-28", "seed": 13,
                                                   "clock": {"mode": "manual"}})
                path = f"/api/rooms/{created['id']}"
                lobby = call(path + "/lobby", {"invite_code": created["invite_code"]})
                self.assertTrue(lobby["seats"][0]["available"])
                a = call(path + "/join", {"invite_code": created["invite_code"],
                                          "seat_id": "load_cement_002", "name": "甲",
                                          "telemetry_mode": "iot"})
                b = call(path + "/join", {"invite_code": created["invite_code"],
                                          "seat_id": "gen_thermal_001", "name": "乙"})
                with self.assertRaises(HTTPError) as denied:
                    call(path + "/start", {}, a["seat_token"])
                self.assertEqual(denied.exception.code, 403)
                denied.exception.close()
                call(path + "/start", {}, created["host_token"])
                self.assertEqual(call(path, token=a["seat_token"])["viewer"]["seat_id"], "load_cement_002")
                self.assertEqual(call(path, token=b["seat_token"])["viewer"]["seat_id"], "gen_thermal_001")
                self.assertNotIn("own", call(path, token=created["host_token"]))
                orders = [{"side": "buy", "delivery_day": "2026-10-30", "period": hour,
                           "price": .08, "quantity_mwh": .001} for hour in range(24)]
                declared = call(path + "/orders-batch", {"orders": orders}, a["seat_token"])
                self.assertEqual(declared["own"]["actions_used"], 1)
                self.assertEqual(len(declared["own"]["orders"]), 24)
                for order in declared["own"]["orders"]:
                    cancelled = call(path + "/cancel-period", {"order_ids": [order["id"]]}, a["seat_token"])
                self.assertEqual(cancelled["own"]["actions_used"], 25)
            finally:
                server.shutdown(); server.server_close(); thread.join(timeout=2)
                arena_server.ROOM_DATA, arena_server.ROOMS = old_data, old_rooms


if __name__ == "__main__":
    unittest.main()

