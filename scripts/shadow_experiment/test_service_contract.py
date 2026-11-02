"""Synthetic-only post-replay service contract for the offline shadow reader."""
from pathlib import Path
import json
from tempfile import TemporaryDirectory
from shutil import copy2
from unittest import TestCase, mock
from uuid import UUID
from arena import server
from arena.management import Management
from arena.decision_data import DecisionStore
from scripts.shadow_experiment import checkpoint, run

class ShadowServiceContractTests(TestCase):
    def test_active_prefix_can_continue_and_persist_like_normal_replay(self):
        """Compare an active synthetic room, not just the finished tail."""
        with TemporaryDirectory(prefix='shadow-active-contract-') as temp:
            root = Path(temp)
            prefix = root / 'prefix'
            prefix.mkdir()
            write = checkpoint.write

            def capture(room, archive, path):
                result = write(room, archive, path)
                copy2(archive, prefix / archive.name)
                copy2(path, prefix / 'shadow.json')
                copy2(archive.parent / 'management.json', prefix / 'management.json')
                return result

            with mock.patch.object(checkpoint, 'write', side_effect=capture):
                run.generate('cost_plus', root / 'source')

            restored = []
            initial_plans = []
            prefix_records = json.loads((prefix / (run.RID + '.json')).read_text())['pending_decisions']
            for label in ('normal', 'shadow'):
                dest = root / label
                dest.mkdir()
                copy2(prefix / (run.RID + '.json'), dest / (run.RID + '.json'))
                copy2(prefix / 'management.json', dest / 'management.json')
                archive = dest / (run.RID + '.json')
                if label == 'normal':
                    room = server.load_room(run.RID, directory=dest, management=Management(dest / 'management.json'))
                else:
                    room = checkpoint.read(archive, prefix / 'shadow.json', dest)
                self.assertTrue(room.started)
                self.assertFalse(room.finished)
                self.assertTrue(room.record_decisions)
                before = list(DecisionStore(dest / 'decisions.sqlite3').iter_decisions(run.RID))
                self.assertEqual(before, prefix_records)
                initial_plans.append(dict(room.physical.battery_plans))
                ids = iter(UUID(int=900000000 + n) for n in range(1, 10000))
                with mock.patch('arena.decision_data.uuid4', side_effect=lambda: next(ids)), \
                     mock.patch('arena.decision_data.utc_now', return_value='2026-11-02T00:00:00.000+00:00'):
                    room.set_battery_plan('vpp_001', -.02)
                    room.advance_tick()
                new_records = list(room.pending_decisions)
                server.save_room(run.RID, room, directory=dest)
                self.assertFalse(room.pending_decisions, 'new decision evidence must be indexed')
                reloaded = server.load_room(run.RID, directory=dest, management=Management(dest / 'management.json'))
                records = list(DecisionStore(dest / 'decisions.sqlite3').iter_decisions(run.RID))
                self.assertGreater(len(records), len(before))
                self.assertEqual(records, before + new_records)
                restored.append((run.fingerprint(room), run.fingerprint(reloaded), records))
            self.assertEqual(initial_plans[0], initial_plans[1])
            self.assertEqual(restored[0], restored[1])
            self.assertEqual(restored[0][0], restored[0][1])

    def test_practice_relationships_and_new_audit_match_normal_replay(self):
        with TemporaryDirectory(prefix='shadow-service-contract-') as temp:
            root = Path(temp)
            original_fixture = run.fixture
            def fixture(*args, **kwargs):
                room, manager, data = original_fixture(*args, **kwargs)
                room.practice = True
                room.parent_room_id = 'parent000001'
                room.practice_room_id = 'child0000001'
                return room, manager, data
            with mock.patch.object(run, 'fixture', side_effect=fixture):
                run.generate('cost_plus', root / 'source')
            source = root / 'source'; rid = run.RID
            originals = (source / (rid + '.json')).read_bytes()
            rooms = []; original_audits = []
            for label in ('normal', 'shadow'):
                dest = root / label; dest.mkdir()
                copy2(source / (rid + '.json'), dest / (rid + '.json'))
                copy2(source / 'management.json', dest / 'management.json')
                if label == 'normal':
                    room = server.load_room(rid, directory=dest, management=Management(dest / 'management.json'))
                else:
                    room = checkpoint.read(dest / (rid + '.json'), source / 'shadow.json', dest)
                self.assertEqual((room.practice, room.parent_room_id, room.practice_room_id),
                                 (True, 'parent000001', 'child0000001'))
                self.assertTrue(room.record_decisions)
                original_audits.append(list(DecisionStore(dest / 'decisions.sqlite3').iter_decisions(rid)))
                previous = len(room.pending_decisions)
                room.trace(None, 'organizer', 'synthetic_post_restore', {}, {'test': True}, {'accepted': True})
                self.assertEqual(len(room.pending_decisions), previous + 1)
                self.assertEqual(len(original_audits[-1]), 33)
                self.assertEqual((dest / (rid + '.json')).read_bytes(), originals)
                new_record = room.pending_decisions[-1]
                server.save_room(rid, room, directory=dest)
                reloaded = server.load_room(rid, directory=dest, management=Management(dest / 'management.json'))
                records = list(DecisionStore(dest / 'decisions.sqlite3').iter_decisions(rid))
                self.assertEqual(records, original_audits[-1] + [new_record])
                self.assertTrue(reloaded.record_decisions)
                self.assertEqual((reloaded.practice, reloaded.parent_room_id, reloaded.practice_room_id),
                                 (True, 'parent000001', 'child0000001'))
                rooms.append(room)
            self.assertEqual(original_audits[0], original_audits[1])
            self.assertEqual(run.fingerprint(rooms[0]), run.fingerprint(rooms[1]))
