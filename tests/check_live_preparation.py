import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from datetime import date
from unittest.mock import patch
from tempfile import TemporaryDirectory
from pathlib import Path
from arena.room import TrainingRoom,token_hash
from arena.config import load_rules_for_date
from tests.unified_fixture import WorldAPITestCase
from arena import server
from arena.training_clock import TrainingClock
r=TrainingRoom(load_rules_for_date(date(2026,10,1)),date(2026,10,1),73,token_hash('h'),token_hash('i'),roster_saved=WorldAPITestCase.small_roster(),clock_options={'mode':'timed','preparation_seconds':5,'trading_seconds':60,'auto_continue':True},physical_options={'npc_enabled':False})
r.start();assert r.current_point==36 and r.clock.phase=='preparation' and r.clock.running
assert len(r.public_spot['2026-10-01'])==36
try:r._require_open()
except ValueError:pass
else:raise AssertionError('early order accepted')
with patch.object(server,'save_room'):
 server._advance_clock_once(r,'livetest0001')
assert r.current_point==40 and r.clock.phase=='trading' and r.clock.running
r._require_open();assert len(r.public_spot['2026-10-01'])==40
for _ in range(20):r.advance_tick()
assert r.clock.phase=='delivery' and r.clock.running
while r.trading_day==date(2026,10,1):r.advance_tick()
assert r.current_point==36 and r.clock.phase=='preparation' and r.clock.running
saved=r.clock.export();restored=TrainingClock.restore(saved);assert not restored.running and restored.phase=='preparation'
print('PASS daily preparation, no premature opening, automatic phase transitions, paused restore')

with TemporaryDirectory() as td:
 server.save_room('livetest0001',r,directory=Path(td))
 restored=server.load_room('livetest0001',directory=Path(td))
 assert restored.clock_cursor()==r.clock_cursor()
 assert restored.public_spot==r.public_spot
 assert restored.day_ahead_results==r.day_ahead_results
 assert restored.clock.phase=='preparation' and not restored.clock.running
 print('PASS preparation archive replay and released clock cursor')
