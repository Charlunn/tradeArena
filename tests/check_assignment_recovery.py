import json,tempfile
from pathlib import Path
from copy import deepcopy
from unittest.mock import patch
from datetime import date
from arena import server as s
from arena.room import TrainingRoom,token_hash
from arena.management import Management
from arena.config import load_rules_for_date
from arena.assignment_commit import commit,recover
with tempfile.TemporaryDirectory() as d:
 s.MANAGEMENT=Management(Path(d)/'accounts.json');s.ROOM_DATA=Path(d)/'rooms';s.ROOMS={}
 data=s.MANAGEMENT.read();s.MANAGEMENT.create_account(data,'member','virtual-test-123','试用','member');rid='recover00001'
 r=TrainingRoom(load_rules_for_date(date(2026,10,19)),date(2026,10,19),42,token_hash('host'),token_hash('invite'),physical_options={'synthetic_mixed_generation':True,'npc_enabled':False})
 r.managed=True;s.save_room(rid,r);s.ROOMS[rid]=r
 p=next(iter(r.generation_portfolios.values()));candidate=deepcopy(r);accounts=deepcopy(data)
 member=accounts['accounts']['member'];token=Management.room_token(accounts,rid,'member');first=s.assign_company(candidate,member,p.id,token_hash(token));member.update(room_id=rid,seat_id=first)
 candidate.record_decisions=True;candidate.room_id=rid
 candidate.trace(first,'organizer','seat_assignment',{'trading_day':str(candidate.trading_day),'point':0,'market_event_index':0},{'action':'assign','seat_id':first},{'accepted':True})
 original=Path.replace
 def fail_accounts(path,target):
  if target == s.MANAGEMENT.path:raise OSError('injected second-file publication failure')
  return original(path,target)
 try:
  with patch.object(Path,'replace',fail_accounts):commit(s,rid,candidate,accounts)
 except OSError:pass
 else:raise AssertionError('injection did not fire')
 assert rid not in s.ROOMS
 assert (Path(d)/'.assignment-commit/pending.json').exists()
 recover(s)
 assert not (Path(d)/'.assignment-commit/pending.json').exists()
 assert s.MANAGEMENT.read()['accounts']['member']['portfolio_id']==p.id
 loaded=s.load_room(rid)
 for u in p.unit_ids:assert loaded.authenticate(token,u)==(False,u)
 assert all(loaded.seats[u].is_human for u in p.unit_ids)
 assert s.DecisionStore(s.ROOM_DATA/'decisions.sqlite3').summary(rid)['total']>=1
 print('PASS: second-file failure leaves journal, recovery completes both targets, replay preserves full-unit ownership')
