"""Actual HTTP atomicity/privacy regression against disposable fixture accounts."""
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from urllib.error import HTTPError,URLError
from urllib.request import Request,urlopen
ROOT=Path(__file__).resolve().parents[1]
PORT=18785
FULL="--full" in sys.argv
TIMINGS=[]

def request(path,body=None,token=None):
 data=json.dumps(body).encode() if body is not None else None
 req=Request(f'http://127.0.0.1:{PORT}'+path,data=data,headers={'Content-Type':'application/json',**({'Authorization':'Bearer '+token} if token else {})})
 before=time.monotonic()
 try:
  with urlopen(req,timeout=120) as r:
   value=json.load(r)
   if body is not None and '/api/rooms/' in path:TIMINGS.append({'action':path.rsplit('/',1)[-1],'seconds':round(time.monotonic()-before,4)})
   return r.status,value
 except HTTPError as e:return e.code,json.load(e)

with tempfile.TemporaryFile(mode='w+b') as log:
 process=subprocess.Popen([sys.executable,str(ROOT/'tests/serve_live_fixture.py'),'--port',str(PORT)]+(['--full'] if FULL else []),cwd=ROOT,stdout=log,stderr=log)
 try:
  for _ in range(100):
   try:
    if request('/api/manage/bootstrap')[0]==200:break
   except URLError:pass
   if process.poll() is not None:raise RuntimeError('fixture exited')
   time.sleep(.1)
  tokens={u:request('/api/manage/login',{'username':u,'password':'fixture-password-123'})[1]['token'] for u in ['organizer','buyer','seller','buyer2']}
  sessions={}
  for u in tokens:
   for _ in range(80):
    status,overview=request('/api/manage/overview',token=tokens[u])
    if status==200 and overview.get('room_session'):break
    time.sleep(.1)
   assert status==200,overview
   sessions[u]=overview['room_session']['token']
  rid='fixture00001';base='/api/rooms/'+rid
  post=lambda action,body,u='organizer':request(base+'/'+action,body,sessions[u])
  assert post('start',{})[0]==200
  order={'side':'buy','delivery_day':'2026-10-03','period':12,'price':.284,'quantity_mwh':.1}
  early=post('orders',{**order,'request_id':'early-request-0001'},'buyer');assert early[0]==400,early
  status,state=request(base,token=sessions['buyer']);assert state['own']['actions_used']==0
  # Hold a real authenticated stream while another client advances the barrier.
  stream=urlopen(Request('http://127.0.0.1:'+str(PORT)+base+'/events',headers={'Authorization':'Bearer '+sessions['seller']}),timeout=15)
  assert stream.status==200
  lines=[]
  while True:
   line=stream.readline().decode();lines.append(line)
   if line=='\n':break
  assert any('resync' in line for line in lines)
  assert post('clock-pause',{})[0]==200
  state=request(base,token=sessions['organizer'])[1]
  cursor={k:state[k] for k in ['trading_day','is_trading_day','current_point','started','finished']}
  assert post('clock-step',{'expected_cursor':cursor})[0]==200
  # Paused clock still has an open legal trading window.
  def buy(u):return post('orders',{**order,'request_id':'simultaneous-'+u+'-0001'},u)
  with ThreadPoolExecutor(2) as pool:
   a=pool.submit(buy,'buyer');b=pool.submit(buy,'buyer2');responses={'buyer':a.result(),'buyer2':b.result()}
  for u,(status,value) in responses.items():assert status==200,(u,status,value)
  receipts={u:v[1]['request_receipt'] for u,v in responses.items()}
  first=min(receipts,key=lambda u:receipts[u]['arrival']['server_sequence'])
  assert post('orders',{**order,'side':'sell','request_id':'seller-match-0001'},'seller')[0]==200
  snapshot=request(base,token=sessions[first])[1]
  trades=snapshot['query_data']['trades'];assert len(trades)==1 and trades[0]['buyer_id']==snapshot['own']['seat_id'],trades
  result={'passed':True,'early_order_rejected':True,'first_valid_server_sequence_filled':True,'receipts':{u:{'sequence':v['arrival']['server_sequence'],'order_ids':v['order_ids']} for u,v in receipts.items()}}
  result.update(full_roster=FULL,request_timings=TIMINGS);print(json.dumps(result));stream.close()
 finally:
  process.terminate();process.wait(timeout=20)
