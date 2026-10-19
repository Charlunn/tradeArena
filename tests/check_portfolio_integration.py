import json, tempfile, threading, urllib.request, urllib.error
from pathlib import Path
from http.server import ThreadingHTTPServer
from arena import server as s
from arena.management import Management
with tempfile.TemporaryDirectory() as d:
 s.MANAGEMENT=Management(Path(d)/'management.json');s.ROOM_DATA=Path(d)/'rooms';s.ROOMS={}
 http=ThreadingHTTPServer(('127.0.0.1',0),s.ArenaHandler);threading.Thread(target=http.serve_forever,daemon=True).start()
 def call(path,body=None,token=None,unit=None):
  headers={'Content-Type':'application/json'}
  if token:headers['Authorization']='Bearer '+token
  if unit:headers['X-Arena-Unit']=unit
  q=urllib.request.Request('http://127.0.0.1:'+str(http.server_port)+path,data=json.dumps(body).encode() if body is not None else None,headers=headers)
  try:
   with urllib.request.urlopen(q) as r:return r.status,json.load(r)
  except urllib.error.HTTPError as e:return e.code,json.load(e)
 try:
  _,a=call('/api/manage/bootstrap',{'username':'owner','password':'virtual-test-123'});admin=a['token']
  status,p=call('/api/manage/room',{'start_day':'2026-10-19','seed':42,'clock':{'mode':'manual'}},admin);assert status==201,p
  rid=p['room']['id']
  status,p=call('/api/manage/overview',token=admin);assert status==200,p
  mixed=[x for x in p['seats'] if x.get('archetype')=='mixed'];assert mixed
  choice=mixed[0]
  assert not any(x['id'] in choice['unit_ids'] for x in p['seats'])
  status,p=call('/api/manage/member',{'username':'member','password':'virtual-test-123','name':'组合测试','mode':'self'},admin);assert status==201,p
  _,p=call('/api/manage/login',{'username':'member','password':'virtual-test-123'});member=p['token']
  status,p=call('/api/manage/claim',{'room_id':rid,'seat_id':choice['id']},member);assert status==200,p
  rt=p['room_session']['token'];units=choice['unit_ids']
  for u in units:
   status,p=call('/api/manage/overview?room_id='+rid,token=member,unit=u);assert status==200,p;assert p['active_unit']==u
   status,p=call('/api/rooms/'+rid,token=rt,unit=u);assert status==200,p;assert p['viewer']['seat_id']==u
   status,p=call('/api/world?view=enterprise&room_id='+rid,token=member,unit=u);assert status==200,p;assert p['viewer']['actor']==u
  status,p=call('/api/rooms/'+rid,token=rt,unit='foreign');assert status==403,p
  status,p=call('/api/rooms/'+rid+'/receipt-status',{'request_id':'never'},rt);assert status==403,p
  status,p=call('/api/manage/account-password',{'username':'member','password':'rotated-test-123'},admin);assert status==200,p
  status,p=call('/api/rooms/'+rid,token=rt,unit=units[0]);assert status==403,p
  _,p=call('/api/manage/login',{'username':'member','password':'rotated-test-123'});member=p['token']
  for u in units:
   status,p=call('/api/manage/overview?room_id='+rid,token=member,unit=u);assert status==200,p
   status,p=call('/api/rooms/'+rid,token=p['room_session']['token'],unit=u);assert status==200,p;assert p['viewer']['seat_id']==u
  print('PASS: category ownership, whole-company claim, every unit room/world reads, foreign rejection, explicit write context, reset revocation and renewed grants')
 finally:http.shutdown()
