"""Copy to tests/test_historical_room_http.py after approving the D09 patch."""
from copy import deepcopy
import unittest
from arena import server as api
from tests import test_world_http_views as fixtures

class HistoricalRoomHttpTests(unittest.TestCase):
    setUp = fixtures.WorldHttpViewTests.setUp
    tearDown = fixtures.WorldHttpViewTests.tearDown
    request = fixtures.WorldHttpViewTests.request
    view = fixtures.WorldHttpViewTests.view

    def advance(self):
        revision=self.view('organizer','teacher')['room']['revision']
        self.assertEqual(self.request('/api/world/rooms/'+self.rid+'/advance?view=organizer',
            {'revision':revision,'steps':96},self.admin)[0],200)

    def economy(self):
        room=api.ROOMS[self.rid]
        return deepcopy((room.commands,room.market.events,room.market.orders,
                         room.market.trades,room.market._actions,room.physical.rows))

    def test_historical_read_preserves_selected_contracts_without_reopening_writes(self):
        tokens={u:self.request('/api/manage/overview?room_id='+self.rid,
                token=self.tokens[u])[1]['room_session']['token'] for u in ('buyer','seller')}
        before={u:self.request('/api/rooms/'+self.rid+'?delivery_day=2026-10-31',
                              token=tokens[u])[1]['own']['positions_mwh'] for u in tokens}
        for u,side,price in [('buyer','buy',.22),('seller','sell',.18)]:
            self.assertEqual(self.request('/api/rooms/'+self.rid+'/orders',
                dict(side=side,delivery_day='2026-10-31',period=0,price=price,
                     quantity_mwh=.001),tokens[u])[0],200)
        self.advance()
        for final in (False,True):
            if final:
                self.advance();self.advance()
            unchanged=self.economy()
            for u,sign in [('buyer',1),('seller',-1)]:
                status,selected=self.request('/api/rooms/'+self.rid+'?delivery_day=2026-10-31',token=tokens[u])
                self.assertEqual(status,200,selected)
                self.assertEqual(selected['selected_delivery_day'],'2026-10-31')
                self.assertFalse(selected['selected_day_tradable'])
                self.assertEqual(len(selected['own']['positions_mwh']),24)
                self.assertAlmostEqual(selected['own']['positions_mwh'][0],before[u][0]+sign*.001)
                self.assertEqual(selected['own']['available_buy_mwh'],[0.]*24)
                self.assertEqual(selected['own']['available_sell_mwh'],[0.]*24)
                fallback=self.request('/api/rooms/'+self.rid,token=tokens[u])[1]
                self.assertEqual(fallback['own']['positions_mwh'],selected['own']['positions_mwh'])
                world=self.view('enterprise',u)
                self.assertIsNone(world['room']['earliest_delivery'])
                self.assertAlmostEqual(world['own']['hourly'][0]['contract_mwh'],selected['own']['positions_mwh'][0],places=3)
            self.assertEqual(self.economy(),unchanged)
            for date in ('2026-10-28','2026-11-01','invalid'):
                self.assertEqual(self.request('/api/rooms/'+self.rid+'?delivery_day='+date,token=tokens['buyer'])[0],400)
                self.assertEqual(self.request('/api/world/rooms/'+self.rid+'?delivery_day='+date,token=self.tokens['buyer'])[0],400)
            for body in (dict(side='buy',delivery_day='2026-10-31',period=0,price=.22,quantity_mwh=.001),
                         dict(side='buy',delivery_day='2026-11-01',period=0,price=.22,quantity_mwh=.001)):
                self.assertEqual(self.request('/api/rooms/'+self.rid+'/orders',body,tokens['buyer'])[0],400)
            revision=self.view('enterprise')['room']['revision']
            self.assertEqual(self.request('/api/world/rooms/'+self.rid+'/plan',
                dict(revision=revision,delivery_day='2026-10-31',mode='normal'),self.tokens['buyer'])[0],400)
            self.assertEqual(self.economy(),unchanged)

if __name__=='__main__':unittest.main(verbosity=2)
