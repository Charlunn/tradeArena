"""Regressions from independent browser use and targeted boundary checks."""
from datetime import date
from urllib.request import Request, urlopen
import json
import unittest
import time
from threading import Event
from unittest.mock import patch
from concurrent.futures import ThreadPoolExecutor
from queue import Full

from arena.core import MarketError, Trade
from arena.room import token_hash
from tests import test_integrity as integrity
from tests.test_room import room


class AcceptanceRegressions(unittest.TestCase):
    setUp = integrity.IntegrityTests.setUp
    tearDown = integrity.IntegrityTests.tearDown
    call = integrity.IntegrityTests.call
    def test_cold_restore_returns_progress_without_blocking_or_mutating(self):
        from arena import server as api
        _, account = self.call('/api/manage/bootstrap', {
            'username': 'cold-host', 'password': 'synthetic-pass', 'name': 'Host'})
        host = account['token']
        _, created = self.call('/api/manage/room', {'start_day': '2026-10-28', 'seed': 13}, host)
        room_id = created['room']['id']
        _, before = self.call('/api/manage/overview', token=host)
        room_token = before['room_session']['token']
        release, entered = Event(), Event()
        original = api.load_room
        def paused_load(*args, **kwargs):
            entered.set()
            self.assertTrue(release.wait(10))
            return original(*args, **kwargs)
        api.ROOMS.clear()
        with patch.object(api, 'load_room', side_effect=paused_load) as loader:
            try:
                started = time.monotonic()
                status, pending = self.call('/api/manage/overview', token=host)
                self.assertEqual(status, 202)
                self.assertEqual(pending['code'], 'room_restoring')
                self.assertLess(time.monotonic() - started, 2)
                self.assertTrue(entered.wait(2))
                with ThreadPoolExecutor(max_workers=4) as pool:
                    responses = list(pool.map(lambda _: self.call('/api/manage/overview', token=host)[0], range(8)))
                self.assertEqual(responses, [202] * 8)
                self.assertEqual(loader.call_count, 1)
                self.assertEqual(self.call('/api/manage/login', {
                    'username': 'cold-host', 'password': 'synthetic-pass'})[0], 200)
                self.assertEqual(self.call('/api/manage/start', {}, host)[0], 503)
                self.assertEqual(self.call(f'/api/rooms/{room_id}/advance', {}, room_token)[0], 503)
                self.assertEqual(self.call(f'/api/rooms/{room_id}', token='invalid-long-room-token-123')[0], 403)
            finally:
                release.set()
            for _ in range(200):
                status, restored = self.call('/api/manage/overview', token=host)
                if status == 200:
                    break
                time.sleep(.05)
            self.assertEqual(status, 200)
            self.assertFalse(restored['room']['started'])
            self.assertEqual(loader.call_count, 1)

    def test_restore_failure_is_bounded_and_does_not_expose_diagnostics(self):
        from arena import server as api
        _, account = self.call('/api/manage/bootstrap', {
            'username': 'failed-host', 'password': 'synthetic-pass', 'name': 'Host'})
        host = account['token']
        self.call('/api/manage/room', {'start_day': '2026-10-28', 'seed': 13}, host)
        api.ROOMS.clear()
        with patch.object(api, 'load_room', side_effect=ValueError('private diagnostic')) as loader:
            self.assertEqual(self.call('/api/manage/overview', token=host)[0], 202)
            for _ in range(50):
                status, result = self.call('/api/manage/overview', token=host)
                if status == 503:
                    break
                time.sleep(.01)
            self.assertEqual(status, 503)
            self.assertEqual(result['code'], 'room_restore_failed')
            self.assertNotIn('private diagnostic', json.dumps(result))
            self.assertEqual(self.call('/api/manage/overview', token=host)[0], 503)
            self.assertEqual(loader.call_count, 1)

    def test_full_restore_queue_returns_busy_without_admitting_a_job(self):
        from arena import server as api
        _, account = self.call('/api/manage/bootstrap', {
            'username': 'queued-host', 'password': 'synthetic-pass', 'name': 'Host'})
        host = account['token']
        _, created = self.call('/api/manage/room', {'start_day': '2026-10-28', 'seed': 13}, host)
        room_id = created['room']['id']
        api.ROOMS.clear()
        with patch.object(api.RESTORE_QUEUE, 'put_nowait', side_effect=Full):
            status, result = self.call('/api/manage/overview', token=host)
            self.assertEqual(status, 503)
            self.assertEqual(result['code'], 'room_restore_busy')
            self.assertNotIn(room_id, api.ROOMS)
            self.assertNotIn((str(api.ROOM_DATA.resolve()), room_id), api.RESTORATIONS)
    def test_login_and_logout_do_not_wait_for_room_calculation(self):
        _, account = self.call('/api/manage/bootstrap', {
            'username': 'local-host', 'password': 'synthetic-pass', 'name': 'Host'})
        from arena import server as api
        with api.ROOM_LOCK:
            request = Request(self.base + '/api/manage/login',
                              data=json.dumps({'username': 'local-host',
                                               'password': 'synthetic-pass'}).encode(),
                              headers={'Content-Type': 'application/json'})
            with urlopen(request, timeout=3) as response:
                token = json.load(response)['token']
            self.assertEqual(self.call('/api/manage/logout', {}, token)[0], 200)
        self.assertEqual(self.call('/api/manage/overview', token=account['token'])[0], 200)

    def test_buy_only_direction_rejected_atomically_on_all_submission_paths(self):
        match = room()
        match.start()
        seat = 'retailer_001'
        self.assertEqual(match.seats[seat].side, 'buy')
        day = date(2026, 10, 30)
        order = {'side': 'sell', 'delivery_day': day.isoformat(), 'period': 0,
                 'price': match.rules.fusion_price_min, 'quantity_mwh': .001}
        for submit in [lambda: match.submit(seat, 'sell', day, 0, order['price'], .001),
                       lambda: match.submit_batch(seat, [order]),
                       lambda: match.auction_submit(seat, [order])]:
            with self.assertRaisesRegex(MarketError, 'direction'):
                submit()
            self.assertEqual(match.market.actions_used(seat), 0)
            self.assertEqual(len(match.market.orders), 0)

    def test_invalid_period_rejected_before_forecast_array_access(self):
        match = room()
        match.start()
        for period in [-1, 24, True, 0.5]:
            with self.assertRaisesRegex(MarketError, 'period'):
                match.submit('retailer_001', 'buy', date(2026, 10, 30), period, .18, .001)
            self.assertEqual(match.market.actions_used('retailer_001'), 0)

    def test_position_index_includes_appended_auction_trades(self):
        match = room()
        day = date(2026, 10, 30)
        ledger = match.market.trades
        ledger.append(Trade(1, 'buyer', 'seller', day, 0, .4, .2, 1, 2))
        self.assertEqual(match.market.position_mwh('buyer', day, 0), .4)
        ledger.append(Trade(2, 'buyer', 'seller', day, 0, .1, .2, 3, 4))
        self.assertEqual(match.market.position_mwh('buyer', day, 0), .5)
        self.assertEqual(match.market.position_mwh('seller', day, 0), -.5)

    def test_displayed_available_capacity_never_exceeds_enforced_capacity(self):
        match = room()
        seat = 'load_cement_002'
        match.join('INVITE42', seat, 'Buyer', token_hash('buyer-token'))
        match.start()
        day = match.earliest_delivery
        snapshot = match.snapshot('buyer-token', day)
        for hour, displayed in enumerate(snapshot['own']['available_buy_mwh']):
            raw = match._forecast(seat, day, hour) * match.rules.max_user_contract_to_forecast_ratio - match._position(seat, day, hour)
            self.assertLessEqual(displayed, max(0, raw) + 1e-9)
