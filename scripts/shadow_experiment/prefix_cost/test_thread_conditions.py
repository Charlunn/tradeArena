from unittest import TestCase
from scripts.shadow_experiment.prefix_cost.compare_threads import ORDER, child_environment


class ThreadConditionTests(TestCase):
    def test_inherited_preserves_settings_without_mutating_parent(self):
        source = {'OPENBLAS_NUM_THREADS': '9', 'OMP_NUM_THREADS': '3', 'OTHER': 'retained'}
        result = child_environment(source, 'inherited')
        self.assertEqual(result, {**source, 'PYTHONHASHSEED': '0'})
        self.assertNotIn('PYTHONHASHSEED', source)

    def test_blas1_changes_only_requested_child_setting(self):
        source = {'OPENBLAS_NUM_THREADS': '9', 'OMP_NUM_THREADS': '3'}
        self.assertEqual(child_environment(source, 'blas1'), {
            'OPENBLAS_NUM_THREADS': '1', 'OMP_NUM_THREADS': '3', 'PYTHONHASHSEED': '0'})
        self.assertEqual(source['OPENBLAS_NUM_THREADS'], '9')
        self.assertNotIn('OPENBLAS_NUM_THREADS', child_environment({}, 'inherited'))

    def test_balanced_order_and_unknown_configuration_rejection(self):
        self.assertEqual(ORDER[:4], ('inherited', 'blas1', 'blas1', 'inherited'))
        self.assertEqual(ORDER[4:], ('blas1', 'inherited', 'inherited', 'blas1'))
        with self.assertRaises(ValueError):
            child_environment({}, 'unknown')
