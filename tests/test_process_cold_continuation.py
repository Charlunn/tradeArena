import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from scripts import check_process_cold_continuation as check


class ProcessColdComparisonTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        for index, mode in enumerate(('control', 'resume', 'replay')):
            base = self.root / mode
            (base / 'rooms').mkdir(parents=True)
            self.write(mode, 'state.json', {'components': {'orders': 'same', 'original_audit': 'same'}, 'sha256': 'same'})
            self.write(mode, 'metadata.json', {'pid': index+100, 'audit_counter': 42})
            self.write(mode, 'rooms/'+check.f.RID+'.json', {'commands': ['start', 'tick'], 'configuration': 'unchanged'})

    def write(self, mode, name, data):
        (self.root / mode / name).write_text(json.dumps(data))

    def test_equal_three_processes_pass(self):
        self.assertEqual(check.compare(self.root)['status'], 'passed')

    def test_same_process_rejected(self):
        self.write('resume', 'metadata.json', {'pid': 100, 'audit_counter': 42})
        with self.assertRaises(AssertionError): check.compare(self.root)

    def test_missing_audit_identity_rejected(self):
        self.write('resume', 'metadata.json', {'pid': 101, 'audit_counter': 41})
        with self.assertRaises(AssertionError): check.compare(self.root)

    def test_audit_component_mismatch_rejected(self):
        self.write('resume', 'state.json', {'components': {'orders': 'same', 'original_audit': 'different'}, 'sha256': 'same'})
        with self.assertRaises(AssertionError): check.compare(self.root)

    def test_archive_only_mismatch_rejected(self):
        self.write('replay', 'rooms/'+check.f.RID+'.json', {'commands': ['start'], 'configuration': 'unchanged'})
        with self.assertRaises(AssertionError): check.compare(self.root)

    def test_missing_worker_not_a_pass(self):
        (self.root / 'resume/state.json').unlink()
        with self.assertRaises(FileNotFoundError): check.compare(self.root)
