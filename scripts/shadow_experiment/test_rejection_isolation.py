"""Real-fixture rejection/index failure isolation; never mutate source fixtures.

Run explicitly after serial benchmarks:
    python -m unittest scripts.shadow_experiment.test_rejection_isolation -v
Set SHADOW_ISOLATION_FIXTURES to a directory containing cost_plus/fixed_price
fixtures when the adjacent offline fixture directory is unavailable.
"""
from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
from shutil import copy2
import sqlite3
from tempfile import TemporaryDirectory
from unittest import TestCase, mock

from arena.decision_data import DecisionStore
from arena.finished_checkpoint import decode
from scripts.shadow_experiment import checkpoint


FIXTURES = Path(os.environ.get(
    'SHADOW_ISOLATION_FIXTURES',
    str(Path(__file__).resolve().parents[3] / 'history-cost-20261103' / 'fixtures')))
CONTRACTS = ('cost_plus', 'fixed_price')
RID = 'cooltrain001'


def file_hashes(root):
    return {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in root.rglob('*') if p.is_file()}


def index_rows(path):
    # Read without the store's CREATE TABLE/INDEX setup, so this check is read-only.
    with sqlite3.connect(f'{path.as_uri()}?mode=ro', uri=True) as connection:
        return {table: connection.execute(f'SELECT * FROM {table} ORDER BY rowid').fetchall()
                for table in ('decisions', 'annotations')}


class RejectionIsolationTests(TestCase):
    @classmethod
    def setUpClass(cls):
        missing = [str(FIXTURES / c / name) for c in CONTRACTS
                   for name in (RID + '.json', 'shadow.json', 'management.json')
                   if not (FIXTURES / c / name).is_file()]
        if missing:
            raise FileNotFoundError('Real synthetic fixtures required: ' + ', '.join(missing))

    def exercise(self, contract, case):
        source = FIXTURES / contract
        source_before = file_hashes(source)
        with TemporaryDirectory(prefix='shadow-rejection-isolation-') as temporary:
            root = Path(temporary)
            for name in (RID + '.json', 'shadow.json', 'management.json'):
                copy2(source / name, root / name)
            archive = root / (RID + '.json')
            shadow = root / 'shadow.json'
            raw = json.loads(archive.read_text())
            wrapper = json.loads(shadow.read_text())
            body = decode(json.loads(wrapper['body']))
            expected_tail = deepcopy(raw['commands'][body['prefix_count']:])
            self.assertGreater(len(expected_tail), 1)
            original_pending = deepcopy(raw['pending_decisions'])
            self.assertGreater(len(original_pending), 2)
            database = root / 'decisions.sqlite3'
            store = DecisionStore(database)
            sentinel = deepcopy(original_pending[0])
            sentinel['id'] = 'isolation-sentinel-unrelated'
            sentinel['room_id'] = 'otherroom001'
            store.append([sentinel])
            store.annotate(sentinel['room_id'], sentinel['id'], 'anomaly', 'no',
                           'synthetic-reviewer', 'Retain existing annotation on failure.')

            if case == 'checksum':
                wrapper['sha256'] = '0' * 64
                shadow.write_text(json.dumps(wrapper))
                expected_error = 'checkpoint checksum'
            elif case == 'tail_cursor':
                # clock_cursor is excluded from config binding, so this must
                # reach the post-tail equality check, not fail at the header.
                raw['clock_cursor']['current_point'] += 1
                expected_error = 'tail differs'
            elif case == 'clock_remainder':
                self.assertEqual(raw['clock']['phase'], 'review')
                raw['clock']['remaining_seconds'] = 1
                expected_error = 'inactive clock has a deadline'
            elif case == 'clock_phase':
                raw['clock'].update(phase='waiting', trade_step=0,
                                    remaining_seconds=None)
                expected_error = 'clock mismatch'
            elif case == 'index_conflict':
                # The first record is new. Conflict on the last record occurs
                # after INSERT OR IGNORE has tentatively inserted earlier rows.
                conflicting = deepcopy(original_pending[-1])
                conflicting['outcome']['synthetic_isolation_conflict'] = True
                store.append([conflicting])
            elif case == 'index_sql_failure':
                # Use a real SQLite failure after the first successful INSERT,
                # not a mock that throws before any transaction has started.
                rejected_id = original_pending[1]['id']
                literal = "'" + rejected_id.replace("'", "''") + "'"
                with sqlite3.connect(database) as connection:
                    connection.execute(
                        'CREATE TRIGGER isolation_fail_second BEFORE INSERT ON decisions '
                        f'WHEN NEW.id = {literal} BEGIN '
                        "SELECT RAISE(ABORT, 'synthetic index append failure'); END")
            else:
                self.fail('unknown case: ' + case)
            if case in ('tail_cursor', 'clock_remainder', 'clock_phase'):
                archive.write_text(json.dumps(raw, ensure_ascii=False, allow_nan=False))
            rows_before = index_rows(database)
            before = file_hashes(root)
            completed_tail = []
            rooms = []
            real_tail = checkpoint.tail

            def traced_tail(room, command):
                result = real_tail(room, command)
                completed_tail.append(deepcopy(command))
                return result

            with mock.patch.object(checkpoint, 'tail', side_effect=traced_tail), \
                 mock.patch.object(checkpoint.server, '_index_room_decisions',
                                   wraps=checkpoint.server._index_room_decisions) as index_call:
                if case.startswith('index_'):
                    room = checkpoint.read(archive, shadow, root,
                                           prefix_check=rooms.append)
                    self.assertEqual(room.pending_decisions, original_pending)
                    self.assertTrue(room.record_decisions)
                    index_call.assert_called_once()
                    self.assertEqual(index_call.call_args.args[0], RID)
                else:
                    with self.assertRaisesRegex(ValueError, '^' + expected_error + '$'):
                        checkpoint.read(archive, shadow, root,
                                        prefix_check=rooms.append)
                    index_call.assert_not_called()
            if case == 'checksum':
                self.assertEqual(completed_tail, [])
                self.assertEqual(rooms, [])
            else:
                # Spy wraps real tail and records only calls which returned:
                # this proves every original tail operation actually completed.
                self.assertEqual(completed_tail, expected_tail)
                self.assertEqual(len(rooms), 1)
                self.assertEqual(rooms[0].commands, raw['commands'])
                if case != 'tail_cursor':
                    self.assertEqual(rooms[0].clock_cursor(), raw['clock_cursor'])
            self.assertEqual(index_rows(database), rows_before)
            self.assertEqual(file_hashes(root), before,
                             'Recovery changed existing bytes or left a sidecar file')
            self.assertEqual(json.loads(archive.read_text())['pending_decisions'],
                             original_pending)
        self.assertEqual(file_hashes(source), source_before, 'Source fixture mutated')

    def test_early_checksum_rejection_preserves_existing_files(self):
        for contract in CONTRACTS:
            with self.subTest(contract=contract):
                self.exercise(contract, 'checksum')

    def test_complete_tail_rejection_preserves_existing_files(self):
        for contract in CONTRACTS:
            with self.subTest(contract=contract):
                self.exercise(contract, 'tail_cursor')

    def test_final_clock_validation_preserves_existing_files(self):
        for contract in CONTRACTS:
            for case in ('clock_remainder', 'clock_phase'):
                with self.subTest(contract=contract, case=case):
                    self.exercise(contract, case)

    def test_index_conflict_rolls_back_and_retains_original_outbox(self):
        for contract in CONTRACTS:
            with self.subTest(contract=contract):
                self.exercise(contract, 'index_conflict')

    def test_index_sql_failure_rolls_back_and_retains_original_outbox(self):
        for contract in CONTRACTS:
            with self.subTest(contract=contract):
                self.exercise(contract, 'index_sql_failure')
