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

def request(path,body=None,token=None):
 data=json.dumps(body).encode() if body is not None else None
 req=Request(f'http://127.0.0.1:{PORT}'+path,data=data,headers={'Content-Type':'application/json',**({'Authorization':'Bearer '+token} if token else {})})
 try:
  with urlopen(req,timeout=60) as r:return r.status,json.load(r)
 except HTTPError as e:return e.code,json.load(e)

with tempfile.TemporaryFile(mode='w+b') as log:
 process=subprocess.Popen([sys.executable,str(ROOT/'tests/serve_preseason_fixture.py'),'--port',str(PORT)],cwd=ROOT,stdout=log,stderr=log)
 try:
  for _ in range(60):
   try:
    if request('/api/manage/bootstrap')[0]==200:break
   except URLError:pass
   if process.poll() is not None:raise RuntimeError('fixture exited')
   time.sleep(.1)
  tokens={u:request('/api/manage/login',{'username':u,'password':'fixture-password-123'})[1]['token'] for u in ['organizer','buyer','seller']}
  for _ in range(50):
   status,state=request('/api/manage/preseason?room_id=fixture00001',token=tokens['organizer'])
   if status==200:break
   time.sleep(.1)
  assert status==200,state
  post=lambda action,body,user='organizer':request('/api/manage/'+action,{'room_id':'fixture00001',**body},tokens[user])
  assert post('preseason-open',{})[0]==200
  observer=urlopen(Request(f'http://127.0.0.1:{PORT}/api/manage/events?room_id=fixture00001',headers={'Authorization':'Bearer '+tokens['seller']}),timeout=12)
  while observer.readline()!=b'\n':pass
  row={'product_id':'2026-10:12','quantity_mwh':3,'price_yuan_per_mwh':200}
  for u,p in [('buyer',200),('seller',100)]:
   assert post('preseason-submit',{'rows':[{**row,'price_yuan_per_mwh':p}],'request_id':'first-'+u,'expected_revision':0},u)[0]==200
  # No room-wide revision signal may reveal another sealed bid's activity.
  frame=[]
  while True:
   line=observer.readline()
   if line==b'\n':break
   frame.append(line)
  assert b'event: changed\n' not in frame,frame
  assert any(line.startswith(b': heartbeat') for line in frame),frame
  observer.close()
  assert post('preseason-submit',{'rows':[{**row,'quantity_mwh':99999999}],'request_id':'invalid-buyer','expected_revision':1},'buyer')[0]==400
  status,state=request('/api/manage/preseason?room_id=fixture00001&actor_id=gen_hydro_001&organizer=true',token=tokens['buyer'])
  assert state['organizer'] is False and state['own_bids']['2026-10:12']['price_ticks']==200000
  for path in ['/api/manage/decision-export?room_id=fixture00001','/api/manage/decision-archive?room_id=fixture00001']:
   assert request(path,token=tokens['organizer'])[0]==403
  with ThreadPoolExecutor(2) as pool:
   a=pool.submit(post,'preseason-submit',{'rows':[{**row,'quantity_mwh':2}],'request_id':'racing-buyer','expected_revision':1},'buyer')
   b=pool.submit(post,'preseason-clear',{})
   replacement=a.result();closed=b.result()
  assert closed[0]==200 and replacement[0] in [200,400]
  again=post('preseason-clear',{});assert again[0]==200 and again[1]['results']==closed[1]['results']
  expected=2 if replacement[0]==200 else 3
  result=next(x for x in closed[1]['results'] if x['product_id']=='2026-10:12')
  assert result['market_quantity_mwh']==expected,result
  print(json.dumps({'passed':True,'replacement_status':replacement[0],'matched_mwh':expected,'privacy_exports_blocked':True,'duplicate_close_unchanged':True}))
 finally:
  process.terminate();process.wait(timeout=10)
