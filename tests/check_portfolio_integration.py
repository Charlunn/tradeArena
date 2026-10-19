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
  status,p=call('/api/manage/room',{'start_day':'2026-10-19','seed':42,'clock':{'mode':'manual'},'physical_options':{'npc_enabled':False}},admin);assert status==201,p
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
  # The alternate enterprise-workbench claim must return success, not a 403
  # after durably assigning a multi-unit company.
  status,p=call('/api/manage/member',{'username':'worldmember','password':'virtual-test-123','name':'企业入口','mode':'self'},admin);assert status==201,p
  _,p=call('/api/manage/login',{'username':'worldmember','password':'virtual-test-123'});worldmember=p['token']
  status,p=call('/api/world?view=enterprise&room_id='+rid,token=worldmember);assert status==200,p
  other=next(x for x in p['actors'] if x.get('archetype')=='mixed' and x['claimable'])
  status,p=call('/api/world/rooms/'+rid+'/claim?view=enterprise',{'actor':other['id'],'revision':p['room']['revision']},worldmember);assert status==200,p
  assert p['viewer']['actor'] in other['unit_ids'] and len(p['units'])>=2
  status,p=call('/api/manage/overview?room_id='+rid,token=member,unit=units[0]);rt=p['room_session']['token']
  status,p=call('/api/manage/start',{},admin);assert status==200,p
  order_ids=[]
  for i,u in enumerate(units):
   status,snap=call('/api/rooms/'+rid,token=rt,unit=u);assert status==200,snap
   available=snap['own']['available_sell_mwh'];hour=max(range(24),key=lambda h:available[h]);quantity=round(min(10,available[hour]/2),3);assert quantity>0
   order={'side':'sell','delivery_day':snap['selected_delivery_day'],'period':hour,'price':.284,'quantity_mwh':quantity,'request_id':'portfolio-order-'+str(i)}
   status,p=call('/api/rooms/'+rid+'/orders',order,rt,u);assert status==200,p
   assert p['own']['seat_id']==u and p['own']['actions_used']==1,p
   ids=[o['id'] for o in p['own']['orders']];assert ids
   order_ids.append(ids[-1])
   status,repeat=call('/api/rooms/'+rid+'/orders',order,rt,u);assert status==200,repeat
   assert repeat['own']['actions_used']==1 and repeat['request_replayed'],repeat
  status,p=call('/api/rooms/'+rid+'/cancel',{'order_id':order_ids[0],'request_id':'foreign-cancel-0001'},rt,units[1]);assert status in (400,403),p
  status,p=call('/api/rooms/'+rid,token=rt,unit=units[0]);assert status==200,p
  assert next(o for o in p['own']['orders'] if o['id']==order_ids[0])['status']=='open'
  print('PASS separate-unit order ownership, independent action quotas, idempotent requests and cross-unit cancellation rejection')
  print('PASS: category ownership, whole-company claim, every unit room/world reads, foreign rejection, explicit write context, reset revocation and renewed grants')
 finally:http.shutdown()
