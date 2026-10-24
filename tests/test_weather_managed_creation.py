"""Existing admin creation route must admit only the explicit weather option."""
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from http.server import ThreadingHTTPServer
from urllib.request import Request,urlopen
from urllib.error import HTTPError
from unittest.mock import patch
import json,unittest
from arena import server
from arena.management import Management
from arena.public_forecast import delivery_forecast
from arena.weather_publication import OPTION

class ManagedWeatherCreationTests(unittest.TestCase):
    def test_existing_admin_route_enables_protocol_without_changing_authorization(self):
        with TemporaryDirectory() as td:
            root=Path(td)
            with patch.object(server,'MANAGEMENT',Management(root/'management.json')),patch.object(server,'ROOM_DATA',root/'rooms'),patch.object(server,'ROOMS',{}):
                http=ThreadingHTTPServer(('127.0.0.1',0),server.ArenaHandler);thread=Thread(target=http.serve_forever,daemon=True);thread.start()
                def request(path,body=None,token=None):
                    req=Request('http://127.0.0.1:'+str(http.server_port)+path,data=json.dumps(body).encode() if body is not None else None,headers={'Content-Type':'application/json',**({'Authorization':'Bearer '+token} if token else {})})
                    try:
                        with urlopen(req,timeout=30) as r:return r.status,json.load(r)
                    except HTTPError as r:return r.code,json.load(r)
                try:
                    status,data=request('/api/manage/bootstrap',{'username':'teacher','password':'Synthetic-Only-2026','name':'Teacher'});self.assertEqual(status,201);admin=data['token']
                    status,_=request('/api/manage/member',{'username':'member','password':'Synthetic-Only-2026','name':'Member'},admin);self.assertEqual(status,201)
                    _,member=request('/api/manage/login',{'username':'member','password':'Synthetic-Only-2026'})
                    body={'start_day':'2026-10-28','seed':73,'horizon_days':1,'clock':{'mode':'manual'},'physical_options':{'npc_enabled':False,'weather_forecast_protocol':OPTION}}
                    self.assertEqual(request('/api/manage/room',body,member['token'])[0],403)
                    self.assertEqual(server.ROOMS,{})
                    self.assertEqual(request('/api/manage/room',{**body,'physical_options':{'weather_forecast_protocol':'unknown-v9'}},admin)[0],400)
                    self.assertEqual(request('/api/manage/room',{**body,'physical_options':{'unrelated_setting':True}},admin)[0],400)
                    self.assertEqual(server.ROOMS,{})
                    status,payload=request('/api/manage/room',body,admin)
                    self.assertEqual(status,201,payload)
                    rid=payload['room']['id'];room=server.ROOMS[rid]
                    self.assertEqual(room.physical_options['weather_forecast_protocol'],OPTION)
                    path=server.ROOM_DATA/(rid+'.json');saved=path.read_bytes()
                    status,view=request('/api/world/rooms/'+rid+'?view=organizer',token=admin);self.assertEqual(status,200,view)
                    identity=view['forecast']['publication']['publication_id']
                    restored=server.load_room(rid,directory=server.ROOM_DATA,management=server.MANAGEMENT)
                    self.assertEqual(identity,delivery_forecast(restored,restored.earliest_delivery)['publication']['publication_id'])
                    self.assertEqual(saved,path.read_bytes())
                finally:http.shutdown();http.server_close();thread.join()

if __name__=='__main__':unittest.main()
