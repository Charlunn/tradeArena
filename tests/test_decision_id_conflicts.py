"""Synthetic evidence identities must be idempotent only for exact originals."""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from types import SimpleNamespace
from arena import server
from arena.decision_data import DecisionStore, DecisionEvidenceConflict, new_record


class DecisionIdConflictTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.store = DecisionStore(Path(self.temp.name) / 'evidence.sqlite3')
        self.one = new_record('testroom0001', 'retailer_001', 'human', 'orders',
            {'point': 40, 'nested': {'a': 1, 'b': 2}}, {'side': 'buy'}, {'accepted': True})
        self.store.append([self.one])

    def test_idempotent_reordered_json_retains_full_original(self):
        same = deepcopy(self.one); same['observation']['nested'] = {'b': 2, 'a': 1}
        self.store.append([same, self.one])
        self.assertEqual(list(self.store.iter_decisions('testroom0001')), [self.one])

    def test_conflicting_id_rolls_back_entire_batch_and_never_overwrites(self):
        for field, value in [('room_id', 'foreign00001'), ('seat_id', 'gen_thermal_001'),
                             ('outcome', {'accepted': False}), ('observation', {'point': 41})]:
            with self.subTest(field=field):
                bad = {**deepcopy(self.one), field: value}
                fresh = {**deepcopy(self.one), 'id': 'fresh-' + field}
                with self.assertRaisesRegex(DecisionEvidenceConflict, 'evidence.*conflict'):
                    self.store.append([fresh, bad])
                self.assertEqual(list(self.store.iter_decisions('testroom0001')), [self.one])

    def test_conflicting_pending_read_is_explicit_not_silently_wrong(self):
        bad = {**deepcopy(self.one), 'outcome': {'accepted': False}}
        for read in (self.store.member_decisions, self.store.member_review):
            with self.subTest(reader=read.__name__):
                with self.assertRaisesRegex(DecisionEvidenceConflict, 'evidence.*conflict'):
                    read('testroom0001', 'retailer_001', [bad])

    def test_index_conflict_keeps_outbox_and_teacher_export_fails_explicitly(self):
        store = DecisionStore(Path(self.temp.name) / 'decisions.sqlite3')
        store.append([self.one])
        bad = {**deepcopy(self.one), 'outcome': {'accepted': False}}
        room = SimpleNamespace(pending_decisions=[bad])
        self.assertFalse(server._index_room_decisions('testroom0001', room, Path(self.temp.name)))
        self.assertEqual(room.pending_decisions, [bad])
        self.assertEqual(list(store.iter_decisions('testroom0001')), [self.one])
        capture = server.TrainingExportSnapshot(None, store,
            {'room_id': 'testroom0001', 'decision_rowid': 1000}, (bad,))
        with self.assertRaisesRegex(DecisionEvidenceConflict, 'evidence.*conflict'):
            list(capture.decisions())
