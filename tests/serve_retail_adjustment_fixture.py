"""Actual synthetic managed room at October close; no injected UI responses."""
import argparse,sys
from pathlib import Path
from tempfile import TemporaryDirectory
from datetime import date
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from arena import server
from arena.management import Management
from arena.room import token_hash
from scripts.retail_adjustment_fixture import RETAILER,retail_room,sample
p=argparse.ArgumentParser();p.add_argument('--port',type=int,required=True);p.add_argument('--mode',choices=['cost_plus','fixed_price'],required=True);a=p.parse_args()
with TemporaryDirectory(prefix='retail-ui-') as td:
 root=Path(td);manager=Management(root/'management.json');data=manager.read();rid='retailui0001';data['room_id']=rid
 for user,role in [('organizer','super_admin'),('buyer','member')]:manager.create_account(data,user,'fixture-password-123',user,role,'assigned')
 room=retail_room(a.mode,end=date(2026,11,5));room.room_id=rid;room.managed=True;room.record_decisions=True
 room.host_digest=token_hash(manager.room_token(data,rid,'organizer'))
 data['accounts']['buyer'].update(room_id=rid,seat_id=RETAILER)
 room.assign_seat(RETAILER,'buyer',token_hash(manager.room_token(data,rid,'buyer')))
 room.start();sample(room)
 while room.trading_day<date(2026,11,1):room.advance_day()
 assert any(abs(x['adjustment_yuan'])>.001 for x in room.settlement_adjustments[RETAILER])
 manager.save(data);server.save_room(rid,room,directory=root/'rooms')
 sys.argv=['arena.server','--host','127.0.0.1','--port',str(a.port),'--home','room','--data-dir',str(root)];server.main()
