"""Real HTTP races with synthetic accounts and isolated ephemeral storage."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from threading import Barrier
import unittest

from arena import server as api
from tests import test_world_http_views as fixtures


class WorldConcurrencyTests(unittest.TestCase):
    setUp = fixtures.WorldHttpViewTests.setUp
    tearDown = fixtures.WorldHttpViewTests.tearDown
    request = fixtures.WorldHttpViewTests.request
    view = fixtures.WorldHttpViewTests.view

    def race(self, calls):
        gate = Barrier(len(calls))
        def execute(call):
            gate.wait(timeout=10)
            return self.request(*call)
        with ThreadPoolExecutor(max_workers=len(calls)) as pool:
            return list(pool.map(execute, calls))

    def world_path(self, action):
        return f'/api/world/rooms/{self.rid}/{action}?view=trade'

    def terminal_token(self, user):
        return self.request('/api/manage/overview?room_id=' + self.rid,
                            token=self.tokens[user])[1]['room_session']['token']

    def economics(self):
        room = api.ROOMS[self.rid]
        return deepcopy((room.commands, room.market.events, room.market.orders,
                         room.market.trades, room.market._actions))

    def assert_replay(self):
        current = api.ROOMS[self.rid]
        replay = api.load_room(self.rid)
        self.assertEqual(replay.market.orders, current.market.orders)
        self.assertEqual(replay.market.trades, current.market.trades)
        self.assertEqual(replay.market._actions, current.market._actions)
        self.assertEqual(replay.commands, current.commands)

    def test_same_request_duplicate_order_commits_once_then_replays(self):
        revision = self.view('trade')['room']['revision']
        body = dict(revision=revision, request_id='concurrent-order-request-0001', side='buy', hour=0,
                    quantity_mwh=.001, price_yuan_per_mwh=80)
        call = self.world_path('orders'), body, self.tokens['buyer']
        results = self.race([call, call])
        self.assertEqual([status for status, _ in results], [200, 200], results)
        self.assertEqual(sum(bool(body['request_replayed']) for _, body in results), 1)
        self.assertEqual(results[0][1]['request_receipt'], results[1][1]['request_receipt'])
        self.assertEqual(self.room.market.actions_used(self.buyer), 1)
        self.assertEqual(len(self.room.market.orders), 1)
        self.assert_replay()

    def test_same_request_duplicate_cancel_commits_once_then_replays(self):
        token = self.terminal_token('seller')
        self.assertEqual(self.request(f'/api/rooms/{self.rid}/orders',
            dict(side='sell', delivery_day='2026-10-31', period=0,
                 price=.2, quantity_mwh=.001), token)[0], 200)
        revision = self.view('trade', 'seller')['room']['revision']
        call = self.world_path('cancel'), dict(revision=revision, order_id=1, request_id='concurrent-cancel-request-0001'), self.tokens['seller']
        results = self.race([call, call])
        self.assertEqual([status for status, _ in results], [200, 200], results)
        self.assertEqual(sum(bool(body['request_replayed']) for _, body in results), 1)
        self.assertEqual(results[0][1]['request_receipt'], results[1][1]['request_receipt'])
        self.assertEqual(self.room.market.orders[1].status, 'cancelled')
        self.assertEqual(self.room.market.actions_used(self.seller), 2)
        self.assert_replay()

    def test_terminal_match_and_cancel_race_has_only_serializable_outcomes(self):
        seller, buyer = self.terminal_token('seller'), self.terminal_token('buyer')
        self.assertEqual(self.request(f'/api/rooms/{self.rid}/orders',
            dict(side='sell', delivery_day='2026-10-31', period=0,
                 price=.18, quantity_mwh=.001), seller)[0], 200)
        results = self.race([
            (f'/api/rooms/{self.rid}/orders', dict(side='buy', delivery_day='2026-10-31',
              period=0, price=.22, quantity_mwh=.001), buyer),
            (f'/api/rooms/{self.rid}/cancel', dict(order_id=1), seller)])
        self.assertEqual(results[0][0], 200, results)
        quote = self.room.market.orders[1]
        if quote.status == 'filled':
            self.assertEqual(results[1][0], 400, results)
            self.assertEqual(len(self.room.market.trades), 1)
            self.assertAlmostEqual(self.room.market.trades[0].quantity_mwh, .001)
            self.assertEqual(self.room.market.actions_used(self.seller), 1)
        else:
            self.assertEqual(quote.status, 'cancelled')
            self.assertEqual(results[1][0], 200, results)
            self.assertEqual(self.room.market.trades, [])
            self.assertEqual(self.room.market.orders[2].status, 'open')
            self.assertEqual(self.room.market.actions_used(self.seller), 2)
        self.assertEqual(self.room.market.actions_used(self.buyer), 1)
        self.assert_replay()

    def test_mixed_valid_invalid_batch_does_not_partially_match_or_charge(self):
        seller, buyer = self.terminal_token('seller'), self.terminal_token('buyer')
        valid = dict(side='buy', delivery_day='2026-10-31', period=0, price=.22, quantity_mwh=.001)
        self.assertEqual(self.request(f'/api/rooms/{self.rid}/orders',
            {**valid, 'side': 'sell', 'price': .18}, seller)[0], 200)
        before = self.economics()
        for invalid in ({**valid, 'period': 24}, {**valid, 'quantity_mwh': -1},
                        {**valid, 'period': 1, 'price': float('nan')}):
            status, response = self.request(f'/api/rooms/{self.rid}/orders-batch',
                                           {'orders': [valid, invalid]}, buyer)
            self.assertEqual(status, 400, response)
            self.assertEqual(self.economics(), before)
            self.assertEqual(self.room.market.actions_used(self.buyer), 0)
        self.assert_replay()

    def test_parallel_role_and_room_scope_denials_leave_both_rooms_unchanged(self):
        foreign_id = 'isolated0001'
        foreign = deepcopy(self.room)
        for seat in foreign.seats.values():
            seat.token_digest = None
        api.ROOMS[foreign_id] = foreign
        before = self.economics()
        foreign_before = deepcopy((foreign.commands, foreign.market.events,
                                   foreign.market.orders, foreign.market._actions))
        revision = self.view('trade')['room']['revision']
        order = dict(revision=revision, side='buy', hour=0,
                     quantity_mwh=.001, price_yuan_per_mwh=80)
        results = self.race([
            (self.world_path('orders'), order, self.admin),
            (f'/api/world/rooms/{self.rid}/advance?view=trade',
             dict(revision=revision, steps=1), self.tokens['buyer']),
            (f'/api/world/rooms/{foreign_id}/orders?view=trade', order,
             self.tokens['buyer'])])
        self.assertEqual([status for status, _ in results], [403, 403, 403])
        self.assertEqual(self.economics(), before)
        self.assertEqual((foreign.commands, foreign.market.events,
                          foreign.market.orders, foreign.market._actions), foreign_before)


if __name__ == '__main__':
    unittest.main()
