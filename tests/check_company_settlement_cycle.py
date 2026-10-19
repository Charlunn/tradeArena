"""Synthetic cross-month settlement/replay; complements rendered UI acceptance."""
from datetime import date
from tempfile import TemporaryDirectory
from pathlib import Path
import json
from arena.config import load_rules_for_date
from arena.room import TrainingRoom, token_hash
from arena import server
from arena.retail_contracts import statement
from arena.generation_portfolio import company_statement
start=date(2026,10,30)
r=TrainingRoom(load_rules_for_date(start),start,42,token_hash('host'),token_hash('invite'),training_end_day=date(2026,11,2),clock_options={'mode':'manual'},physical_options={'synthetic_mixed_generation':True,'npc_enabled':False})
p=next(iter(r.generation_portfolios.values()));r.assign_generation_portfolio(p.id,'测试企业',token_hash('member'))
r.start()
while not r.finished:r.advance_day()
retailer=next(p.id for p in r.roster if p.kind=='retailer')
def result(room):
 w=room.world_snapshot(retailer);a=statement(room,retailer,w['own_ledger']);assert abs(a['actual_meter_mwh']-w['own_totals']['meter_mwh'])<1e-5
 assert round(a['retail_revenue_yuan']-a['wholesale_energy_cost_yuan'],2)==a['energy_margin_yuan']
 w=room.world_snapshot(p.unit_ids[0]);c=company_statement(room,p.unit_ids,p.unit_ids[0],w['own_ledger'])
 assert abs(c['known_amount_yuan']-sum(x['known_amount_yuan'] for x in c['units']))<.001
 assert all(x['phase']=='provisional' for x in c['units']),c
 assert '2026-10' in room.finalized_months and '2026-11' not in room.finalized_months,room.finalized_months
 return {'retail':a,'company':c,'steps':room.physical.step,'months':sorted(room.finalized_months)}
before=result(r)
with TemporaryDirectory() as d:
 server.save_room('cycle0000001',r,directory=Path(d));restored=server.load_room('cycle0000001',directory=Path(d));after=result(restored)
 assert json.dumps(before,sort_keys=True)==json.dumps(after,sort_keys=True)
 for unit in p.unit_ids:assert restored.authenticate('member',unit)==(False,unit)
 # Actual finished-room practice must preserve all units, including access to
 # the original room after the member changes their password in the new room.
 from arena.management import Management
 from arena.enterprise_identity import record_assignment, rotate_units, owned_units
 from arena.world_api import practice, resolve, identity
 server.MANAGEMENT=Management(Path(d)/'management.json');server.ROOM_DATA=Path(d);server.ROOMS={'cycle0000001':restored}
 data=server.MANAGEMENT.read()
 admin=server.MANAGEMENT.create_account(data,'organizer','virtual-test-123','组织者','super_admin')
 member=server.MANAGEMENT.create_account(data,'member','virtual-test-123','学员','member')
 member.update(room_id='cycle0000001',seat_id=p.unit_ids[0],portfolio_id=p.id);record_assignment(member,'cycle0000001')
 old_token=Management.room_token(data,'cycle0000001','member');rotate_units(restored,p.unit_ids,old_token)
 server.MANAGEMENT.save(data);server.save_room('cycle0000001',restored)
 new_id,clone=practice(server,'cycle0000001',restored,data,admin)
 assert all(clone.seats[u].is_human for u in p.unit_ids)
 member=data['accounts']['member'];server.MANAGEMENT.reset_password(data,member,'rotated-virtual-123')
 for target_id in ['cycle0000001',new_id]:
  current=resolve(server,target_id,member,data)
  new_token=Management.room_token(data,target_id,'member')
  assert owned_units(current,target_id,member,new_token)==p.unit_ids
  for unit in p.unit_ids:assert current.authenticate(new_token,unit)==(False,unit)
 print('PASS original/practice full-company ownership and access after password reset')

print(json.dumps({'status':'passed','steps':before['steps'],'months':before['months'],'roster':len(r.roster),'retail_clients':len(before['retail']['clients']),'company_units':len(p.unit_ids),'identical_replay':True},ensure_ascii=False))
