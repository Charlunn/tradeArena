"""All fallback is experiment-local. Never hooks service restore selection."""
import sys,json,shutil,hashlib
from pathlib import Path
from copy import deepcopy
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
from scripts.shadow_experiment import checkpoint as cp
from scripts.shadow_experiment.run import fingerprint,RID
from arena import server
from arena.management import Management
from arena.decision_data import DecisionStore

def run(source,out):
 out.mkdir(parents=True,exist_ok=False);expected=json.loads((source/'expected.json').read_text());original=(source/(RID+'.json')).read_bytes();wrapped=json.loads((source/'shadow.json').read_text());body=cp.decode(json.loads(wrapped['body']));results=[]
 changes={
 'wrong_engine':lambda x:x.update(engine='0'*64),
 'wrong_prefix':lambda x:x.update(prefix_hash='0'*64),
 'missing_inventory':lambda x:x['data']['physical'].pop('batteries'),
 'missing_npc_field':lambda x:x['data']['npc'][next(iter(x['data']['npc']))].pop('accepted_intents'),
 'missing_npc':lambda x:x['data']['npc'].pop(next(iter(x['data']['npc']))),
 'bad_queue_seen':lambda x:x['data']['queue']['seen'].update(forged_event='0'*64),
 'forged_permission_field':lambda x:x['data'].update(seats={'admin':'attacker'}),
 'unknown_state_field':lambda x:x['data']['room'].update(unreviewed_future_state=1),
 }
 for name,change in changes.items():
  data=out/name;data.mkdir();(data/(RID+'.json')).write_bytes(original);shutil.copy2(source/'management.json',data/'management.json');b=deepcopy(body);change(b);wire=json.dumps(cp.encode(b),separators=(',',':')).encode();(data/'bad.json').write_text(json.dumps({'body':wire.decode(),'sha256':hashlib.sha256(wire).hexdigest()}))
  try:cp.read(data/(RID+'.json'),data/'bad.json',data);raise AssertionError('invalid shadow accepted:'+name)
  except (ValueError,KeyError) as e:reason=str(e)
  assert not (data/'decisions.sqlite3').exists(),'rejected shadow wrote decision index'
  assert (data/(RID+'.json')).read_bytes()==original,'rejected shadow changed authority'
  restored=server.load_room(RID,directory=data,management=Management(data/'management.json'));assert fingerprint(restored)==expected['final_hash'];results.append({'case':name,'shadow_rejected':True,'full_replay_equal':True,'no_index_or_archive_write_on_reject':True,'reason':reason})
 for name,bytes_ in [('truncated',(source/'shadow.json').read_bytes()[:100]),('bad_checksum',b'{"body":"{}","sha256":"bad"}')]:
  data=out/name;data.mkdir();(data/(RID+'.json')).write_bytes(original);shutil.copy2(source/'management.json',data/'management.json');(data/'bad.json').write_bytes(bytes_)
  try:cp.read(data/(RID+'.json'),data/'bad.json',data);raise AssertionError('bad data accepted')
  except ValueError:pass
  assert not (data/'decisions.sqlite3').exists(),'rejected shadow wrote decision index'
  assert (data/(RID+'.json')).read_bytes()==original,'rejected shadow changed authority'
  r=server.load_room(RID,directory=data,management=Management(data/'management.json'));assert fingerprint(r)==expected['final_hash'];results.append({'case':name,'shadow_rejected':True,'full_replay_equal':True,'no_index_or_archive_write_on_reject':True})
 records=json.loads(original)['pending_decisions']
 for kind in ('partially_indexed','index_unavailable'):
  data=out/kind;data.mkdir();(data/(RID+'.json')).write_bytes(original);shutil.copy2(source/'management.json',data/'management.json')
  if kind=='partially_indexed':DecisionStore(data/'decisions.sqlite3').append(records[:2]);r=cp.read(data/(RID+'.json'),source/'shadow.json',data)
  else:
   with patch.object(DecisionStore,'append',side_effect=OSError('isolated index failure')):r=cp.read(data/(RID+'.json'),source/'shadow.json',data)
   assert r.pending_decisions==records
   assert server._index_room_decisions(RID,r,data)
  assert fingerprint(r)==expected['final_hash'];assert list(DecisionStore(data/'decisions.sqlite3').iter_decisions(RID))==records
  assert server._index_room_decisions(RID,r,data);assert list(DecisionStore(data/'decisions.sqlite3').iter_decisions(RID))==records
  results.append({'case':kind,'original_outbox_and_index_equal':True,'no_duplicate_originals':True})
 data=out/'disabled';data.mkdir();(data/(RID+'.json')).write_bytes(original);shutil.copy2(source/'management.json',data/'management.json')
 with patch.object(cp,'read',side_effect=AssertionError('disabled must not invoke shadow')):
  r=server.load_room(RID,directory=data,management=Management(data/'management.json'))
 assert fingerprint(r)==expected['final_hash'];results.append({'case':'disabled','existing_full_replay_equal':True})
 assert (source/(RID+'.json')).read_bytes()==original
 (out/'result.json').write_text(json.dumps({'status':'passed','checks':results,'scope':'experiment-owned copies only; no live loader switch implemented'},indent=2));print(len(results),'negative/outbox/disabled checks passed')
if __name__=='__main__':run(Path(sys.argv[1]),Path(sys.argv[2]))
