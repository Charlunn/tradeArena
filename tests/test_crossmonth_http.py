"""Real HTTP across Oct/Nov, on an isolated ephemeral server and small roster."""
from copy import deepcopy
from http.server import ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from unittest.mock import patch

from arena import server as api
from arena.management import Management
from arena.roster import make_roster
from test_shared_physical import tiny_room
import test_world_http_views as fixtures


class CrossMonthHttpTests(unittest.TestCase):
    request = fixtures.WorldHttpViewTests.request

    def setUp(self):
        self.temp=TemporaryDirectory(); self.old=api.MANAGEMENT,api.ROOM_DATA,api.ROOMS
        api.MANAGEMENT=Management(Path(self.temp.name)/"management.json")
        api.ROOM_DATA=Path(self.temp.name)/"rooms";api.ROOMS={}
        template=tiny_room()
        self.roster_patch=patch("arena.room.make_roster",side_effect=lambda saved=None:make_roster(saved) if saved else template.roster)
        self.config_patch=patch("arena.room.roster_config",return_value=template.roster_settings)
        self.roster_patch.start();self.config_patch.start()
        self.http=ThreadingHTTPServer(("127.0.0.1",0),api.ArenaHandler)
        self.thread=Thread(target=self.http.serve_forever,daemon=True);self.thread.start()
        self.base="http://127.0.0.1:"+str(self.http.server_port)
        self.admin=self.request("/api/manage/bootstrap",{"username":"teacher","password":"LocalOnly-Pr8-379a","name":"Teacher"})[1]["token"]

    def tearDown(self):
        self.http.shutdown();self.http.server_close();self.thread.join()
        api.MANAGEMENT,api.ROOM_DATA,api.ROOMS=self.old
        self.roster_patch.stop();self.config_patch.stop();self.temp.cleanup()

    def view(self, token=None, day=None):
        return self.request("/api/world/rooms/"+self.rid+"?view="+("enterprise" if token else "organizer")+
                            ("&delivery_day="+day if day else ""),token=token or self.admin)[1]

    def advance(self):
        rev=self.view()["room"]["revision"]
        result=self.request("/api/world/rooms/"+self.rid+"/advance?view=organizer",{"revision":rev,"steps":96},self.admin)
        self.assertEqual(result[0],200,result[1]);return result[1]

    def test_real_creation_month_window_old_reads_new_month_trade_and_download(self):
        status,data=self.request("/api/world/rooms?view=organizer",{"delivery_day":"2026-10-31","training_end_day":"2026-11-05","scripted_opponent":False,"clock":{"mode":"manual"}},self.admin)
        self.assertEqual(status,201,data);self.rid=data["room"]["id"]
        self.assertEqual(data["room"]["training_end_day"],"2026-11-05")
        self.assertEqual(data["room"]["current_month_end"],"2026-10-31")
        self.assertEqual(data["room"]["total_physical_steps"],768)
        tokens={}; roomtokens={}
        for user,seat in (("buyer","load_cement_002"),("seller","gen_hydro_001")):
            self.request("/api/manage/member",{"username":user,"password":"LocalOnly-Pr8-379a","name":user},self.admin)
            self.assertEqual(self.request("/api/manage/assign",{"username":user,"seat_id":seat},self.admin)[0],200)
            tokens[user]=self.request("/api/manage/login",{"username":user,"password":"LocalOnly-Pr8-379a"})[1]["token"]
            roomtokens[user]=self.request("/api/manage/overview",token=tokens[user])[1]["room_session"]["token"]
        self.assertEqual(self.request("/api/manage/start",{},self.admin)[0],200)
        for user,side in (("buyer","buy"),("seller","sell")):
            self.assertEqual(self.request("/api/rooms/"+self.rid+"/orders",{"side":side,"delivery_day":"2026-10-31","period":0,"price":.18,"quantity_mwh":.001},roomtokens[user])[0],200)
        old_positions=self.view(tokens["buyer"])["own"]["hourly"]
        self.assertIsNone(self.advance()["room"]["earliest_delivery"])
        self.assertIsNone(self.advance()["room"]["earliest_delivery"])
        nov1=self.advance()
        self.assertEqual(nov1["room"]["trading_day"],"2026-11-01")
        self.assertEqual(nov1["room"]["earliest_delivery"],"2026-11-03")
        self.assertFalse(nov1["room"]["completed"])
        self.assertFalse(nov1["room"]["is_trading_day"])
        self.assertTrue(nov1["room"]["closed"])
        room_view = self.request("/api/rooms/"+self.rid, token=roomtokens["buyer"])
        self.assertEqual(room_view[0], 200, room_view[1])
        self.assertFalse(room_view[1]["is_trading_day"])
        closed = self.view(tokens["buyer"], "2026-11-03")
        self.assertEqual(self.request("/api/world/rooms/"+self.rid+"/orders?view=trade&delivery_day=2026-11-03",
            {"revision":closed["room"]["revision"], "delivery_day":"2026-11-03", "hour":0,
             "side":"buy", "price_yuan_per_mwh":180, "quantity_mwh":.001}, tokens["buyer"])[0], 400)
        self.assertEqual(nov1["room"]["current_month_end"],"2026-11-05")
        self.assertEqual(self.view(tokens["buyer"])["own"]["actions_used"],0)
        old=deepcopy(api.ROOMS[self.rid].physical.rows[:288])
        old_adjust=deepcopy(api.ROOMS[self.rid].monthly_adjustment_ledger)
        monday = self.advance()
        self.assertTrue(monday["room"]["is_trading_day"])
        self.assertFalse(monday["room"]["closed"])
        for day in ("2026-11-04","2026-11-05"):
            for user,side in (("buyer","buy"),("seller","sell")):
                current=self.view(tokens[user],day)
                status,data=self.request("/api/world/rooms/"+self.rid+"/orders?view=trade&delivery_day="+day,
                    {"revision":current["room"]["revision"],"delivery_day":day,"hour":0,"side":side,"price_yuan_per_mwh":180,"quantity_mwh":.001},tokens[user])
                self.assertEqual(status,200,data)
        self.assertEqual(self.view(tokens["buyer"])["own"]["actions_used"],2)
        history=self.view(tokens["buyer"],"2026-10-31")
        self.assertEqual(history["own"]["hourly"][0]["contract_mwh"],old_positions[0]["contract_mwh"])
        self.assertEqual(history["own"]["hourly"][0]["available_buy_mwh"],0)
        rev=history["room"]["revision"]
        self.assertEqual(self.request("/api/world/rooms/"+self.rid+"/plan",{"revision":rev,"delivery_day":"2026-10-31","mode":"normal"},tokens["buyer"])[0],400)
        self.assertEqual(self.request("/api/rooms/"+self.rid+"/orders",{"side":"buy","delivery_day":"2026-10-31","period":0,"price":.18,"quantity_mwh":.001},roomtokens["buyer"])[0],400)
        while not self.view()["room"]["completed"]: self.advance()
        final=self.view(tokens["buyer"],"2026-10-31")
        self.assertEqual(final["room"]["id"],self.rid)
        self.assertEqual(final["own"]["actor"],"load_cement_002")
        self.assertEqual(len(final["own"]["ledger"]),768)
        self.assertFalse(final["own"]["financial_status"]["calendar_month_finalized"])
        self.assertEqual([m["phase"] for m in final["own"]["financial_status"]["months"]],["final","provisional"])
        self.assertEqual(api.ROOMS[self.rid].physical.rows[:288],old)
        self.assertEqual(api.ROOMS[self.rid].monthly_adjustment_ledger,old_adjust)
        self.assertEqual(list(api.ROOMS),[self.rid])
        report=self.request("/api/manage/decision-export?room_id="+self.rid,token=self.admin)
        self.assertEqual(report[0],200,report[1])
        self.assertEqual(report[1]["training_end_day"],"2026-11-05")
        self.assertEqual(len(report[1]["physical_rows"]),768)
        self.assertIn("2026-10",report[1]["finalized_months"])

    def test_new_end_validation_and_legacy_single_full_month_and_horizon_creation(self):
        base={"delivery_day":"2026-10-31","scripted_opponent":False}
        status,data=self.request("/api/world/rooms?view=organizer",{**base,"training_end_day":"2026-10-30"},self.admin)
        self.assertEqual(status,400,data)
        self.assertIsNone(api.MANAGEMENT.read()["room_id"])
        for options,end in (({},"2026-10-31"),({"horizon_days":None},"2026-10-31"),
                            ({"horizon_days":4},"2026-11-03"),({"training_end_day":"2026-11-05"},"2026-11-05")):
            with self.subTest(options=options):
                status,data=self.request("/api/world/rooms?view=organizer",{**base,**options},self.admin)
                self.assertEqual(status,201,data)
                self.assertEqual(data["room"]["training_end_day"],end)
                # Each case gets a fresh creation context; no running room is altered.
                config=api.MANAGEMENT.read();config["room_id"]=None;api.MANAGEMENT.save(config)


if __name__ == "__main__": unittest.main()
