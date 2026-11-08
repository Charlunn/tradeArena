"""Acceptance harness self-tests, independent of claims about market activity."""
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from scripts import check_multiday_market as harness

harness.configure(Path(__file__).resolve().parents[1])


class MultidayHarnessTests(unittest.TestCase):
    def args(self, policy='baseline', protocol='legacy'):
        return SimpleNamespace(start=date(2026,11,9), days=5, seed=42, scenario='normal',
                               policy=policy, protocol=protocol)

    def test_canonical_hash_preserves_values_not_mapping_order(self):
        self.assertEqual(harness.digest([{'a': 1, 'b': 2}]), harness.digest([{'b': 2, 'a': 1}]))
        self.assertNotEqual(harness.digest([{'a': 1}]), harness.digest([{'a': 1.00001}]))

    def test_snapshot_comparison_checks_all_components(self):
        original = {'components': {'physical_dispatch': 'same', 'ledger': 'old'}, 'orders': 1}
        changed = {'components': {'physical_dispatch': 'same', 'ledger': 'new'}, 'orders': 1}
        with self.assertRaisesRegex(AssertionError, 'ledger'):
            harness.assert_equal(changed, original, 'self-test')

    def test_source_manifest_detects_source_not_generated_cache(self):
        with TemporaryDirectory() as folder:
            root=Path(folder); (root/'arena').mkdir(); file=root/'arena'/'example.py'
            file.write_text('x=1'); first=harness.source_manifest(root)
            (root/'arena'/'cached.pyc').write_bytes(b'cache')
            self.assertEqual(first,harness.source_manifest(root))
            file.write_text('x=2'); self.assertNotEqual(first,harness.source_manifest(root))

    def test_fixture_marks_only_requested_policy_and_keeps_actual_coverage(self):
        for policy, key, value in [('baseline','npc_attention_protocol','staggered-baseline-v1'),
                                   ('enterprise','npc_execution_protocol','visible-book-v1')]:
            legacy=harness.make_room(self.args(policy)); candidate=harness.make_room(self.args(policy,'candidate'))
            self.assertNotIn(key,legacy.physical_options)
            self.assertEqual(candidate.physical_options[key],value)
            self.assertEqual(legacy.contract_book.records,candidate.contract_book.records)
            self.assertEqual(len(candidate.roster),7)
            self.assertFalse(candidate.physical_options['npc_production_plans'])

    def test_preexposure_samples_separate_confirmed_working_and_physical(self):
        room=harness.make_room(self.args()); room.start()
        sample=harness.sample(room,date(2026,11,12),'preexposure')
        self.assertEqual(sample['step'],40)
        self.assertTrue(all(len(r['own_planned_points_mwh'])==4 for r in sample['rows']))
        self.assertTrue(all(not r['working_orders'] for r in sample['rows']))
        self.assertTrue(all(r['belief']['notice_ids']==[] for r in sample['rows']))
        self.assertTrue(all(r['eligible_now'] for r in sample['rows']))
        harness.check_invariants(room)


if __name__=='__main__':
    unittest.main()
