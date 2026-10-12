"""Bounded simulation checks for the public display release, synthetic data only."""
import json
from datetime import date
from pathlib import Path
import sys
import tempfile
from copy import deepcopy
import argparse
_parser=argparse.ArgumentParser()
_parser.add_argument('--root',type=Path,default=Path(__file__).resolve().parents[1])
_root=_parser.parse_args().root.resolve()
sys.path.insert(0,str(_root))
from arena.config import load_rules_for_date
from arena.room import TrainingRoom
from arena.display import snapshot
from arena.day_ahead import clear_day
from arena.server import save_room, load_room

def run():
    day=date(2026,10,31)
    room=TrainingRoom(load_rules_for_date(day),day,420,'h','i',horizon_days=1,physical_options={'npc_enabled':False})
    before=snapshot(room,'displaytest1')
    assert all(v is None for row in before['days'] for k in ('realtime','day_ahead') for v in row[k])
    pristine=(room.physical.step,deepcopy(room.physical.generator_state))
    first=clear_day(room,day)
    assert pristine==(room.physical.step,room.physical.generator_state)
    assert first['max_balance_residual_mw']<1e-6 and first['max_line_excess_mw']<1e-6
    for actor in room.roster:
        if actor.kind=='generator':room.generation_plans[(actor.id,day)]=0.
    reduced=clear_day(room,day)
    assert reduced['prices']!=first['prices'], 'Supply change must affect clearing'
    room.generation_plans.clear()
    room.start()
    frozen=json.dumps(room.published_day_ahead(),sort_keys=True)
    assert room.physical.step==40
    initial=snapshot(room,'displaytest1')
    assert sum(v is not None for row in initial['days'] for v in row['realtime'])==40
    assert sum(v is not None for row in initial['days'] for v in row['day_ahead'])==96
    while room.physical.step<95:room.advance_tick()
    assert frozen==json.dumps(room.published_day_ahead(),sort_keys=True)
    future=snapshot(room,'displaytest1','2026-11')
    assert all(v is None for row in future['days'] for k in ('realtime','day_ahead') for v in row[k])
    room.advance_tick()
    assert room.physical.step==136
    assert len(room.published_day_ahead())==2
    november=snapshot(room,'displaytest1','2026-11')
    assert sum(v is not None for row in november['days'] for v in row['day_ahead'])==96
    assert sum(v is not None for row in november['days'] for v in row['realtime'])==40
    assert json.dumps(room.published_day_ahead()[:1],sort_keys=True)==frozen
    assert all(v is None for row in november['days'][1:] for k in ('realtime','day_ahead') for v in row[k])
    forbidden={'seed','actors','own','orders','claims','ledger','organizer','generation_plans'}
    def check(value):
        if isinstance(value,dict):
            assert not forbidden.intersection(value)
            for child in value.values():check(child)
        elif isinstance(value,list):
            for child in value:check(child)
    check(november)
    with tempfile.TemporaryDirectory() as tmp:
        directory=Path(tmp)
        save_room('displaytest1',room,directory=directory)
        restored=load_room('displaytest1',directory=directory)
        assert restored.day_ahead_results==room.day_ahead_results
        assert snapshot(restored,'displaytest1')['days']==november['days']
        # Changed market policy must reject legacy replay and preserve its file.
        archive=directory/'displaytest1.json'; payload=json.loads(archive.read_text(encoding='utf-8'))
        payload['engine_fingerprint']='923a455d311cf14a111fbb2f03fea0dcc8a6318624712503ace07b27b09ec930'
        archive.write_text(json.dumps(payload),encoding='utf-8'); original=archive.read_bytes()
        try:
            load_room('displaytest1',directory=directory)
        except ValueError as error:
            assert 'different engine' in str(error)
        else:
            raise AssertionError('Legacy economic replay must not silently migrate')
        assert archive.read_bytes()==original
    print('PASS: no pre-start data, RT40/DA96, frozen same-day, cross-month95->136, future blanks, dispatch causality/balance, public allowlist, restart and legacy replay rejection without data loss')

if __name__=='__main__':run()
