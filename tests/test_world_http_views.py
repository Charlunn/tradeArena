"""Real HTTP regression: all views and the original terminal share one authority."""
import json
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from http.server import ThreadingHTTPServer
from urllib.request import Request, urlopen
from urllib.error import HTTPError
import unittest
from arena import server as s
from arena.management import Management

class WorldHttpViewTests(unittest.TestCase):
    def setUp(self):
        self.temp=TemporaryDirectory()
        self.old=s.MANAGEMENT,s.ROOM_DATA,s.ROOMS
        s.MANAGEMENT=Management(Path(self.temp.name)/"management.json")
        s.ROOM_DATA=Path(self.temp.name)/"rooms"; s.ROOMS={}
        self.http=ThreadingHTTPServer(("127.0.0.1",0),s.ArenaHandler)
        self.thread=Thread(target=self.http.serve_forever,daemon=True); self.thread.start()
        self.base="http://127.0.0.1:"+str(self.http.server_port)
        self.admin=self.request("/api/manage/bootstrap",{"username":"teacher","password":"LocalOnly-Pr8-379a","name":"Teacher"})[1]["token"]
        for user in ("buyer","seller","vpp"):
            self.request("/api/manage/member",{"username":user,"password":"LocalOnly-Pr8-379a","name":user},self.admin)
        payload=self.request("/api/manage/room",{"start_day":"2026-10-29","seed":42,"horizon_days":1,"clock":{"mode":"manual"},"physical_options":{"npc_enabled":False}},self.admin)[1]
        self.rid=payload["room"]["id"]; self.room=s.ROOMS[self.rid]
        self.buyer=next(p.id for p in self.room.roster if p.kind=="industrial")
        self.seller=next(p.id for p in self.room.roster if p.kind=="generator" and p.archetype=="hydro")
        self.tokens={}
        for user,seat in (("buyer",self.buyer),("seller",self.seller),("vpp","vpp_001")):
            self.request("/api/manage/assign",{"username":user,"seat_id":seat},self.admin)
            self.tokens[user]=self.request("/api/manage/login",{"username":user,"password":"LocalOnly-Pr8-379a"})[1]["token"]
        status, started = self.request("/api/manage/start",{},self.admin)
        self.assertEqual(status, 200, started)
        # Assignment commits publish a replacement room. Read the current
        # authority rather than the instance captured before assignments.
        self.room = s.ROOMS[self.rid]
    def tearDown(self):
        self.http.shutdown(); self.http.server_close(); self.thread.join()
        s.MANAGEMENT,s.ROOM_DATA,s.ROOMS=self.old
        self.temp.cleanup()
    def request(self,path,body=None,token=None):
        req=Request(self.base+path,data=json.dumps(body).encode() if body is not None else None,headers={"Content-Type":"application/json",**({"Authorization":"Bearer "+token} if token else {})})
        try:
            with urlopen(req,timeout=120) as r:return r.status,json.load(r)
        except HTTPError as e:return e.code,json.load(e)
    def view(self,view,user="buyer"):
        return self.request("/api/world/rooms/"+self.rid+"?view="+view,token=self.admin if user=="teacher" else self.tokens[user])[1]
    def test_original_terminal_trade_drives_workbench_96_point_bill_and_month_end(self):
        before=self.view("enterprise")
        self.assertEqual(before["room"]["id"],self.rid)
        self.assertEqual(before["own"]["actor"],self.buyer)
        self.assertEqual(before["room"]["steps"],40)
        room_tokens={}
        for user in ("buyer","seller"):
            overview=self.request("/api/manage/overview?room_id="+self.rid,token=self.tokens[user])[1]
            room_tokens[user]=overview["room_session"]["token"]
        for user,side,price in (("buyer","buy",.22),("seller","sell",.18)):
            status,_=self.request("/api/rooms/"+self.rid+"/orders",{"side":side,"delivery_day":"2026-10-31","period":0,"price":price,"quantity_mwh":.001},room_tokens[user])
            self.assertEqual(status,200)
        after=self.view("enterprise")
        self.assertEqual(len(after["own"]["trades"]),1)
        self.assertAlmostEqual(after["own"]["trades"][0]["price"],.20)
        self.assertAlmostEqual(after["own"]["hourly"][0]["contract_mwh"]-before["own"]["hourly"][0]["contract_mwh"],.001)
        public=self.view("public")
        self.assertEqual(public["room"]["clock"],after["room"]["clock"])
        self.assertNotIn("own",public); self.assertNotIn("organizer",public)
        for _ in range(3):
            admin=self.view("organizer","teacher")
            status,_=self.request("/api/world/rooms/"+self.rid+"/advance?view=organizer",{"steps":96,"revision":admin["room"]["revision"]},self.admin)
            self.assertEqual(status,200)
        final=self.view("enterprise")
        self.assertTrue(final["room"]["completed"])
        self.assertEqual(len(self.room.physical.rows),288)
        self.assertEqual(len(final["own"]["ledger"]),288)
        ledger=[r for r in final["own"]["ledger"] if r["day"]=="2026-10-31"]
        self.assertEqual(len(ledger),96)
        native=self.request("/api/rooms/"+self.rid,token=room_tokens["buyer"])[1]
        self.assertEqual(len(native["query_data"]["settlements"]),3)
        bill=native["query_data"]["settlements"][-1]
        self.assertAlmostEqual(sum(r["cash_yuan"] for r in ledger),bill["total_yuan"],places=2)
        self.assertAlmostEqual(sum(r["contract_mwh"] for r in ledger),bill["net_contract_mwh"],places=3)
        self.assertAlmostEqual(sum(r["meter_mwh"] for r in ledger),bill["actual_load_mwh"],places=3)
        self.assertEqual(final["room"]["trading_day"],"2026-10-31")
        self.assertEqual(list(s.ROOMS),[self.rid])
        self.assertFalse((Path(self.temp.name)/"world").exists())
    def test_real_post_scope_denied_views_spoofing_and_navigation_are_immutable(self):
        before=self.view("enterprise")
        self.assertIn('observed_pv_mwh',before['own']['telemetry'])
        original=(len(self.room.commands),len(self.room.market.events),len(self.room.physical.rows))
        status,_=self.request("/api/world/rooms/"+self.rid+"/orders?view=trade",{"revision":before["room"]["revision"],"actor":self.seller,"hour":0,"side":"buy","quantity_mwh":.001,"price_yuan_per_mwh":200},self.tokens["buyer"])
        self.assertEqual(status,400)
        status,_=self.request("/api/world/rooms/"+self.rid+"?view=organizer",token=self.tokens["buyer"])
        self.assertEqual(status,403)
        status,_=self.request("/api/world/rooms/"+self.rid+"/clock-step?view=organizer",{"revision":before["room"]["revision"]},self.tokens["buyer"])
        self.assertEqual(status,403)
        for view in ("public","enterprise","trade"):
            self.view(view)
        self.assertEqual(original,(len(self.room.commands),len(self.room.market.events),len(self.room.physical.rows)))
        trade=self.view("trade")
        self.assertNotIn("resources",trade["own"]); self.assertNotIn("plan",trade["own"])
        self.assertNotIn('telemetry',trade['own'])
        self.assertNotIn('own',self.view('public'))
        observation=self.room.client_observation(self.buyer,trade["observation_version"],{})["client_snapshot"]
        self.assertEqual(observation,{k:v for k,v in trade.items() if k!="observation_version"})
        self.assertNotIn("resources",observation["own"])

    def test_owned_battery_plan_changes_exposure_then_physical_meter_and_ledger(self):
        before=self.view("enterprise","vpp")
        stored=before["own"]["resources"]["battery"]["stored_mwh"]
        status,planned=self.request("/api/world/rooms/"+self.rid+"/plan?view=enterprise",{
            "revision":before["room"]["revision"],"battery_mw":1.},self.tokens["vpp"])
        self.assertEqual(status,200,planned)
        battery=before['own']['resources']['battery']
        target=date.fromisoformat(planned['room']['delivery_day'])
        lead_hours=max(0.,(target-self.room.start_day).days*24-self.room.physical.step/4)
        # One finite charging budget, including hours before the viewed day.
        expected_grid_mwh=max(0.,min(24.,(battery['capacity_mwh']-stored)/battery['efficiency']-lead_hours))
        contributions=[]
        for original,hour in zip(before["own"]["hourly"],planned["own"]["hourly"]):
            self.assertEqual(hour["forecast_mwh"],original["forecast_mwh"])
            delta=hour['planned_meter_mwh']-original['planned_meter_mwh']
            contributions.append(delta)
            self.assertGreaterEqual(delta,-1e-9);self.assertLessEqual(delta,1.+1e-9)
            self.assertAlmostEqual(hour["uncovered_mwh"]-original["uncovered_mwh"],delta)
            self.assertEqual(hour["available_buy_mwh"],original["available_buy_mwh"])
        self.assertAlmostEqual(sum(contributions),expected_grid_mwh)
        self.assertAlmostEqual(contributions[0],1.)
        self.assertAlmostEqual(contributions[-1],0.)
        self.assertEqual(planned['own']['resources']['battery']['stored_mwh'],stored)
        admin=self.view("organizer","teacher")
        status,_=self.request("/api/world/rooms/"+self.rid+"/advance?view=organizer",{
            "revision":admin["room"]["revision"],"steps":1},self.admin)
        self.assertEqual(status,200)
        after=self.view("enterprise","vpp")
        self.assertAlmostEqual(after["own"]["resources"]["battery"]["stored_mwh"]-stored,.25*.9)
        row=self.room.physical.rows[-1]
        self.assertAlmostEqual(row["meters_mwh"]["battery:vpp_001"],.25)
        expected=sum(row["meters_mwh"][c] for c in self.room.participants["vpp_001"].client_ids)+.25
        self.assertAlmostEqual(after["own"]["ledger"][-1]["meter_mwh"],expected)

if __name__=="__main__":unittest.main()
