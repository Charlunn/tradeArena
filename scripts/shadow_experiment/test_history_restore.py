"""Restored committed histories must stay immutable without decode/repack."""
from pathlib import Path
from shutil import copy2
from tempfile import TemporaryDirectory
from unittest import TestCase, mock

from arena import server
from arena.compact_records import CompactSequence, ImmutableDict
from scripts.shadow_experiment import checkpoint, run


class HistoryRestoreTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = TemporaryDirectory(prefix='shadow-history-')
        cls.addClassCleanup(cls.temp.cleanup)
        cls.root = Path(cls.temp.name)
        cls.prefix = cls.root / 'prefix'
        cls.prefix.mkdir()
        write = checkpoint.write

        def capture(room, archive, path):
            result = write(room, archive, path)
            for source in (archive, path, archive.parent / 'management.json'):
                copy2(source, cls.prefix / source.name)
            return result

        with mock.patch.object(checkpoint, 'write', side_effect=capture):
            run.generate('cost_plus', cls.root / 'source')

    def test_prefix_prepare_preserves_packed_identity_and_immutable_rows(self):
        dest = self.root / 'active'
        dest.mkdir()
        room = checkpoint.read(self.prefix / (run.RID + '.json'),
                               self.prefix / 'shadow.json', dest)
        original = run.fingerprint(room)
        sequences = [room.physical.rows, *room.settlements.values(),
                     *room.settlement_adjustments.values()]
        self.assertTrue(all(isinstance(rows, CompactSequence) for rows in sequences))
        packed = [list(rows._items) for rows in sequences]
        with mock.patch.object(checkpoint.JsonCheckpointRecord, 'unpack',
                               side_effect=AssertionError('committed prefix unnecessarily decoded')):
            server._prepare_export_records(room)
            server._prepare_export_records(room)
        for rows, before in zip(sequences, packed):
            self.assertEqual(len(rows), len(before))
            self.assertTrue(all(a is b for a, b in zip(rows._items, before)))
        self.assertTrue(all(isinstance(row, ImmutableDict) for row in room.interval_ledger))
        self.assertTrue(all(isinstance(row, ImmutableDict) for row in room.monthly_adjustment_ledger))
        self.assertEqual(run.fingerprint(room), original)
        self.assertEqual(room._export_record_counts['physical'], len(room.physical.rows))

    def test_full_tail_keeps_prefix_packed_but_freezes_new_rows(self):
        dest = self.root / 'tail'
        dest.mkdir()
        prefix = []
        room = checkpoint.read(self.root / 'source' / (run.RID + '.json'),
                               self.prefix / 'shadow.json', dest,
                               prefix_check=lambda r: prefix.extend(r.physical.rows._items))
        self.assertTrue(room.finished)
        self.assertGreater(len(room.physical.rows), len(prefix))
        self.assertTrue(all(a is b for a, b in zip(prefix, room.physical.rows._items)))
        self.assertTrue(all(isinstance(row, ImmutableDict) for row in room.interval_ledger))
        self.assertEqual(room._export_record_counts['physical'], len(room.physical.rows))
        with self.assertRaises(TypeError):
            room.interval_ledger[-1]['day'] = 'not-a-day'
