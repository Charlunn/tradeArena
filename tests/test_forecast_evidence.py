import unittest,json
from tests.test_data_center_cooling import room,config,OWNER
from arena.npc_controller import assess_delivery_plan
from arena.npc_schedule import profile_for_room
class ForecastEvidenceTests(unittest.TestCase):
 def test_selected_actor_records_consumed_values_without_actuals(self):
  r=room(cooling=config());r.physical_options['npc_forecast_evidence']={'protocol_version':1,'actor_id':OWNER};r.start()
  assess_delivery_plan(r,OWNER,r.earliest_delivery,profile_for_room(r,OWNER),100)
  evidence=r.pending_decisions[-1]['observation']['forecast_evidence']
  self.assertEqual(evidence['actor_id'],OWNER);self.assertEqual(len(evidence['periods']),24)
  self.assertNotIn('actual_celsius',json.dumps(evidence));self.assertEqual(evidence['origin'],'model_consumed_at_decision_not_user_view')
 def test_forward_only_default_off_nonselected_and_future_actual_isolation(self):
  from copy import deepcopy
  from unittest.mock import patch
  from scripts.check_forecast_evidence import make
  r=make('cost_plus',True,True,True);r.start();other=deepcopy(r)
  other.physical.cooling._actual=other.physical.cooling._actual[:192]+(99.,)*192
  payloads=[]
  for current in (r,other):
   with patch.object(current.physical.cooling,'actual',side_effect=AssertionError('future actual')):
    assess_delivery_plan(current,OWNER,current.earliest_delivery,profile_for_room(current,OWNER),100)
   payloads.append(current.pending_decisions[-1]['observation']['forecast_evidence'])
  self.assertEqual(payloads[0],payloads[1])
  legacy=make('cost_plus',False,False,False);legacy.start();assess_delivery_plan(legacy,OWNER,legacy.earliest_delivery,profile_for_room(legacy,OWNER),100)
  self.assertNotIn('forecast_evidence',legacy.pending_decisions[-1]['observation'])
  assess_delivery_plan(r,'gen_thermal_001',r.earliest_delivery,profile_for_room(r,'gen_thermal_001'),100)
  self.assertNotIn('forecast_evidence',r.pending_decisions[-1]['observation'])
 def test_configuration_rejects_unknown_actor_and_content_is_bounded_detached(self):
  from arena.forecast_evidence import validate,capture
  from unittest.mock import patch
  r=room();r.physical_options['npc_forecast_evidence']={'protocol_version':True,'actor_id':OWNER}
  with self.assertRaises(ValueError):validate(r)
  r.physical_options['npc_forecast_evidence']={'protocol_version':1,'actor_id':'missing'}
  with self.assertRaises(ValueError):validate(r)
  r.physical_options['npc_forecast_evidence']={'protocol_version':1,'actor_id':OWNER};r.start()
  with patch.object(r,'planned_meter_points',side_effect=AssertionError('do not recompute')):
   missing=capture(r,OWNER,r.earliest_delivery,[{'period':0,'planned_meter_mwh':1.,'reason':'no_uncovered_exposure'}])
  self.assertEqual(missing['periods'][0][2:5],[None,None,None]);self.assertEqual(missing['load_vectors_mwh'],[])
 def test_real_http_exports_own_inputs_only_and_admin_option_validation(self):
  from tempfile import TemporaryDirectory
  from pathlib import Path
  from unittest.mock import patch
  from http.server import ThreadingHTTPServer
  from threading import Thread
  from urllib.request import Request,urlopen
  from urllib.error import HTTPError
  from arena import server
  from arena.management import Management
  from arena.room import token_hash
  from scripts.check_forecast_evidence import make
  from tests.test_data_center_cooling import RID,START,END
  with TemporaryDirectory() as td:
   root=Path(td);manager=Management(root/'management.json');d=manager.read();d['room_id']=RID
   for user,role,seat in [('teacher','super_admin',None),('owner','member',OWNER),('other','member','gen_thermal_001')]:
    manager.create_account(d,user,'Synthetic-Only-2026',user,role,'assigned');d['accounts'][user].update(room_id=RID,seat_id=seat)
   manager.save(d);r=make('cost_plus',True,True,True);r.managed=True;r.host_digest=token_hash(manager.room_token(d,RID,'teacher'))
   for user,seat in [('owner',OWNER),('other','gen_thermal_001')]:r.assign_seat(seat,user,token_hash(manager.room_token(d,RID,user)))
   r.start();assess_delivery_plan(r,OWNER,r.earliest_delivery,profile_for_room(r,OWNER),100)
   with patch.object(server,'MANAGEMENT',manager),patch.object(server,'ROOM_DATA',root/'rooms'),patch.object(server,'ROOMS',{RID:r}):
    server.save_room(RID,r);http=ThreadingHTTPServer(('127.0.0.1',0),server.ArenaHandler);thread=Thread(target=http.serve_forever,daemon=True);thread.start()
    def request(path,token=None,body=None):
     q=Request('http://127.0.0.1:'+str(http.server_port)+path,data=json.dumps(body).encode() if body is not None else None,headers={'Content-Type':'application/json',**({'Authorization':'Bearer '+token} if token else {})})
     try:
      with urlopen(q,timeout=60) as v:return v.status,json.load(v)
     except HTTPError as e:return e.code,json.load(e)
    try:
     tokens={u:request('/api/manage/login',body={'username':u,'password':'Synthetic-Only-2026'})[1]['token'] for u in ('teacher','owner','other')}
     prefix='/api/world/rooms/'+RID
     code,own=request(prefix+'/review-export?view=enterprise',tokens['owner']);self.assertEqual(code,200,own)
     self.assertIn('forecast_evidence',json.dumps(own));self.assertNotIn('actual_celsius',json.dumps(own));self.assertNotIn('host_digest',json.dumps(own))
     code,foreign=request(prefix+'/review-export?view=enterprise',tokens['other']);self.assertEqual(code,200,foreign);self.assertNotIn('forecast_evidence',json.dumps(foreign))
     self.assertEqual(request('/api/manage/decision-export?room_id='+RID,tokens['owner'])[0],403)
     code,admin=request('/api/manage/decision-export?room_id='+RID,tokens['teacher']);self.assertEqual(code,200,admin);self.assertIn('forecast_evidence',json.dumps(admin['subject_analysis'])+json.dumps(admin.get('decisions',admin)))
     while not r.finished:r.advance_tick()
     server.save_room(RID,r)
     body={'start_day':str(START),'training_end_day':str(END),'seed':73,'clock':{'mode':'manual'},'physical_options':{'npc_enabled':False,'npc_forecast_evidence':{'protocol_version':2,'actor_id':OWNER}}}
     self.assertEqual(request('/api/manage/room',tokens['teacher'],body)[0],400)
     body['physical_options']['npc_forecast_evidence']['protocol_version']=1
     code,created=request('/api/manage/room',tokens['teacher'],body);self.assertEqual(code,201,created)
    finally:http.shutdown();http.server_close();thread.join()
