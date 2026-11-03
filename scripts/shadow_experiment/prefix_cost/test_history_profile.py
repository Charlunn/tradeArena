"""The observer calls original functions and releases patches on failures."""
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase

from scripts.shadow_experiment.prefix_cost.history_profile import HistoryProfile
from scripts.shadow_experiment.prefix_cost.compare_history import optional_text


class HistoryProfileTests(TestCase):
    def test_wrapper_preserves_result_and_restores_original(self):
        fn = lambda value: value + 1
        owner = SimpleNamespace(call=fn)
        profile = HistoryProfile(None)
        with profile.patches:
            profile._wrap(owner, 'call', 'sample')
            self.assertEqual(owner.call(4), 5)
        self.assertIs(owner.call, fn)
        self.assertEqual(profile.calls, {'sample': 1})
        self.assertEqual(profile.stack, [])

    def test_exception_is_not_hidden_and_patch_is_released(self):
        def fail():
            raise ValueError('expected isolated failure')
        owner = SimpleNamespace(call=fail)
        profile = HistoryProfile(None)
        with self.assertRaisesRegex(ValueError, 'expected isolated failure'):
            with profile.patches:
                profile._wrap(owner, 'call', 'sample')
                owner.call()
        self.assertIs(owner.call, fail)
        self.assertEqual(profile.stack, [])
        self.assertEqual(profile.calls, {'sample': 1})

    def test_missing_optional_system_metadata_is_explicit(self):
        with TemporaryDirectory() as temp:
            path = Path(temp) / 'not-present'
            self.assertEqual(optional_text(path), {'unavailable': 'FileNotFoundError'})
            path.write_text('test quota\n')
            self.assertEqual(optional_text(path), 'test quota')
