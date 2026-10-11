"""Exercise the actual module launch, not an imported in-process server fixture."""
import json
from pathlib import Path
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
import unittest
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


class ModuleLaunchTests(unittest.TestCase):
    def test_real_launch_views_and_rotated_credentials_use_configured_repository(self):
        with TemporaryDirectory() as directory:
            with socket.socket() as reservation:
                reservation.bind(('127.0.0.1', 0));port=reservation.getsockname()[1]
            root=Path(__file__).resolve().parents[1]
            with open(Path(directory)/'service.log','w+') as log:
                process=subprocess.Popen([sys.executable,'-m','arena.server','--host','127.0.0.1',
                                          '--port',str(port),'--data-dir',directory],cwd=root,stdout=log,stderr=log)
                base='http://127.0.0.1:'+str(port)
                def call(path,body=None,token=None):
                    request=Request(base+path,data=json.dumps(body).encode() if body is not None else None,
                                    headers={'Content-Type':'application/json',**({'Authorization':'Bearer '+token} if token else {})})
                    try:
                        with urlopen(request,timeout=120) as response:return response.status,json.load(response)
                    except HTTPError as error:return error.code,json.load(error)
                try:
                    for _ in range(100):
                        try:
                            if call('/api/manage/bootstrap')[0]==200:break
                        except URLError:
                            if process.poll() is not None:
                                log.seek(0);self.fail(log.read())
                            time.sleep(.05)
                    else:self.fail('actual server did not become ready')
                    admin=call('/api/manage/bootstrap',{'username':'launch_host','password':'LocalOnly-Launch-379a','name':'Host'})[1]['token']
                    self.assertEqual(call('/api/manage/member',{'username':'launch_buyer','password':'LocalOnly-Launch-379a','name':'Buyer'},admin)[0],201)
                    room=call('/api/manage/room',{'start_day':'2026-10-29','seed':73,'horizon_days':1},admin)[1]['room']['id']
                    self.assertEqual(call('/api/manage/assign',{'username':'launch_buyer','seat_id':'load_cement_002'},admin)[0],200)
                    buyer=call('/api/manage/login',{'username':'launch_buyer','password':'LocalOnly-Launch-379a'})[1]['token']
                    old_room_token=call('/api/manage/overview',token=buyer)[1]['room_session']['token']
                    for view,token in (('organizer',admin),('public',buyer),('enterprise',buyer)):
                        status,payload=call('/api/world?view='+view+'&room_id='+room,token=token)
                        self.assertEqual(status,200,payload);self.assertEqual(payload['room']['id'],room)
                        if view=='enterprise':self.assertEqual(payload['own']['actor'],'load_cement_002')
                    self.assertFalse((Path(directory)/'world').exists())
                    self.assertEqual(call('/api/manage/account-password',{'username':'launch_buyer','password':'LocalOnly-Rotated-379a'},admin)[0],200)
                    self.assertEqual(call('/api/rooms/'+room,token=old_room_token)[0],403)
                    buyer=call('/api/manage/login',{'username':'launch_buyer','password':'LocalOnly-Rotated-379a'})[1]['token']
                    status,payload=call('/api/world?view=enterprise&room_id='+room,token=buyer)
                    self.assertEqual(status,200,payload);self.assertEqual(payload['own']['actor'],'load_cement_002')
                    new_room_token=call('/api/manage/overview',token=buyer)[1]['room_session']['token']
                    self.assertEqual(call('/api/rooms/'+room,token=new_room_token)[0],200)
                    self.assertNotEqual(old_room_token,new_room_token)
                finally:
                    process.terminate()
                    try:process.wait(timeout=10)
                    except subprocess.TimeoutExpired:process.kill();process.wait()
