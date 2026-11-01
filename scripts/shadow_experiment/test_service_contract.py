"""Synthetic-only post-replay service contract for the offline shadow reader."""
from pathlib import Path
from tempfile import TemporaryDirectory
from shutil import copy2
from unittest import TestCase, mock
from arena import server
from arena.management import Management
from arena.decision_data import DecisionStore
from scripts.shadow_experiment import checkpoint, run

class ShadowServiceContractTests(TestCase):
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
