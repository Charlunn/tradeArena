import unittest
import json
from dataclasses import replace
from http.server import ThreadingHTTPServer
from threading import Thread
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from arena.core import Market, MarketError
from arena.config import load_rules_for_date
from arena.auction import clear_market, snapshot
from tests.test_room import room, token_hash
import arena.server as server


class AuctionTests(unittest.TestCase):
    def test_query_marks_cleared_auction_trades(self):
        match = room()
        match.join("INVITE42", "load_cement_002", "甲", token_hash("buyer-token"))
        match.join("INVITE42", "gen_thermal_001", "乙", token_hash("seller-token"))
        match.start()
        base = {"delivery_day": "2026-10-30", "period": 0, "quantity_mwh": .001}
        match.auction_submit("load_cement_002", [{**base, "side": "buy", "price": .28}])
        match.auction_submit("gen_thermal_001", [{**base, "side": "sell", "price": .08}])
        observation = match.decision_observation("load_cement_002", date(2026, 10, 30), 0)
        self.assertTrue(all(o["market_type"] == "continuous" for o in observation["public_book_top"]))
        match.auction_clear(date(2026, 10, 30))
        trades = match.snapshot("buyer-token")["query_data"]["trades"]
        self.assertEqual(trades[-1]["market_type"], "auction")

    def test_expired_window_clear_is_atomic_and_incoming_isolation(self):
        rules = replace(load_rules_for_date(date(2026, 10, 28)), order_lifetime="until_cancelled")
        market = Market(rules, date(2026, 10, 28))
        day = date(2026, 10, 30)
        market.submit("seller", "sell", day, 0, .08, 1)
        auction = market.submit("buyer", "buy", day, 0, .28, 1, market_type="auction")
        market._match(auction)
        self.assertEqual(market.trades, [])
        market.advance_to(date(2026, 10, 29))
        prior = list(market.events)
        with self.assertRaisesRegex(MarketError, "outside open"):
            clear_market(market, day)
        self.assertEqual(market.events, prior)
        self.assertEqual(auction.status, "open")
        self.assertFalse(any(e["type"] == "auction_clear" for e in market.events))
        replay = Market.replay(rules, date(2026, 10, 28), market.events)
        self.assertEqual(replay.events, market.events)

    def test_self_trades_and_shared_limits(self):
        rules = replace(load_rules_for_date(date(2026, 10, 28)), direction_lock="none",
                        max_order_quantity_mwh=2, max_hourly_gross_mwh=2)
        market = Market(rules, date(2026, 10, 28))
        day = date(2026, 10, 30)
        market.submit("same", "buy", day, 0, .28, 1, market_type="auction")
        market.submit("same", "sell", day, 0, .08, 1, market_type="auction")
        used = market.actions_used("same")
        with self.assertRaises(MarketError):
            market.submit("same", "buy", day, 0, .2, .1)
        self.assertEqual(market.actions_used("same"), used)
        clear_market(market, day)
        self.assertEqual(market.trades, [])

    def test_api_permissions_and_private_declarations(self):
        previous_data, previous_rooms = server.ROOM_DATA, server.ROOMS
        with TemporaryDirectory() as directory:
            server.ROOM_DATA, server.ROOMS = Path(directory), {}
            http = ThreadingHTTPServer(("127.0.0.1", 0), server.ArenaHandler)
            thread = Thread(target=http.serve_forever, daemon=True)
            thread.start()
            def call(path, body=None, token=None):
                request = Request(f"http://127.0.0.1:{http.server_port}" + path,
                                  data=json.dumps(body).encode() if body is not None else None,
                                  headers={"Content-Type": "application/json",
                                           "Authorization": f"Bearer {token}"})
                with urlopen(request) as response:
                    return json.load(response)
            try:
                created = call("/api/rooms", {"start_day": "2026-10-28", "seed": 13,
                                                   "clock": {"mode": "manual"}})
                path = "/api/rooms/" + created["id"]
                joined = call(path + "/join", {"invite_code": created["invite_code"],
                              "seat_id": "load_cement_002", "name": "甲"})
                token = joined["seat_token"]
                call(path + "/start", {}, created["host_token"])
                result = call(path + "/auction-submit", {"orders": [{"side": "buy",
                    "delivery_day": "2026-10-30", "period": 0, "price": .2,
                    "quantity_mwh": .001}]}, token)
                self.assertEqual(len(result["auction"]["orders"]), 1)
                self.assertFalse(any(o["market_type"] == "auction" for o in result["book"]))
                with self.assertRaises(HTTPError) as denied:
                    call(path + "/auction-clear", {"delivery_day": "2026-10-30"}, token)
                self.assertEqual(denied.exception.code, 403)
                denied.exception.close()
                call(path + "/auction-clear", {"delivery_day": "2026-10-30"}, created["host_token"])
                self.assertEqual(len(call(path + "/auction", token=token)["results"]), 1)
            finally:
                http.shutdown()
                http.server_close()
                thread.join(timeout=2)
                server.ROOM_DATA, server.ROOMS = previous_data, previous_rooms

    def test_uniform_clearing_isolated_from_continuous_and_replayed(self):
        rules = load_rules_for_date(date(2026, 10, 28))
        market = Market(rules, date(2026, 10, 28))
        day = date(2026, 10, 30)
        market.submit("buyer", "buy", day, 0, .28, 2, market_type="auction")
        market.submit("seller", "sell", day, 0, .1, 1, market_type="auction")
        market.submit("seller2", "sell", day, 0, .2, 1, market_type="auction")
        market.submit("continuous", "sell", day, 0, .1, 1)
        self.assertEqual(market.trades, [])
        clear_market(market, day)
        self.assertEqual([t.price for t in market.trades], [.24, .24])
        self.assertEqual(market.position_mwh("buyer", day, 0), 2)
        self.assertEqual(market.orders[4].status, "open")
        replay = Market.replay(rules, date(2026, 10, 28), market.events)
        self.assertEqual(replay.events, market.events)
        self.assertEqual(replay.orders, market.orders)
        with self.assertRaises(MarketError):
            clear_market(market, day)
        with self.assertRaises(MarketError):
            market.submit("buyer", "buy", day, 0, .2, 1, market_type="auction")

    def test_atomic_limits_cancellation_privacy_and_room_restore(self):
        match = room()
        match.join("INVITE42", "load_cement_002", "甲", token_hash("auction-token"))
        match.start()
        seat = "load_cement_002"
        items = [{"side": "buy", "delivery_day": "2026-10-30", "period": p,
                  "price": .2, "quantity_mwh": .001} for p in [0, 1]]
        bad = [items[0], {**items[1], "quantity_mwh": -1}]
        before = list(match.market.events)
        with self.assertRaises(ValueError):
            match.auction_submit(seat, bad)
        self.assertEqual(match.market.events, before)
        self.assertEqual(match.market.actions_used(seat), 0)
        orders = match.auction_submit(seat, items)
        self.assertEqual(match.market.actions_used(seat), 1)
        with self.assertRaises(ValueError):
            match.auction_cancel(seat, [o["id"] for o in orders])
        match.auction_cancel(seat, [orders[0]["id"]])
        self.assertEqual(match.market.actions_used(seat), 2)
        self.assertEqual(snapshot(match, "other")["orders"], [])
        match.auction_clear(date(2026, 10, 30))
        self.assertIsNone(snapshot(match, seat)["results"][0]["price"])
        previous = server.ROOM_DATA
        try:
            with TemporaryDirectory() as directory:
                server.ROOM_DATA = Path(directory)
                server.save_room("auctiontest1", match)
                restored = server.load_room("auctiontest1")
                self.assertEqual(restored.market.events, match.market.events)
                self.assertEqual(restored.market.orders, match.market.orders)
                self.assertEqual(restored.market.actions_used(seat), 2)
        finally:
            server.ROOM_DATA = previous


if __name__ == "__main__":
    unittest.main()
