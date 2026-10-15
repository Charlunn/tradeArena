"""Scalar freeze fast path must preserve complete immutable record semantics."""
from copy import deepcopy
from dataclasses import dataclass
from datetime import date
import pickle
import unittest

from arena.compact_records import immutable_record, PackedValue


@dataclass(frozen=True)
class SyntheticBill:
    day: date
    point_rows: tuple


class CompactLeafTests(unittest.TestCase):
    def test_nested_bill_roundtrip_detaches_and_freezes_every_container(self):
        source = {'meters': {'a': 1.125}, 'rows': [{'price': 180., 'pending': False,
                  'reference': None, 'id': 'synthetic', 'bytes': b'v1'}]}
        bill = SyntheticBill(date(2026, 10, 1), (source,))
        frozen = immutable_record(bill)
        self.assertEqual(frozen, bill)
        self.assertIs(deepcopy(frozen.point_rows), frozen.point_rows)
        source['meters']['a'] = 999
        source['rows'].append({'price': 0})
        self.assertEqual(frozen.point_rows[0]['meters']['a'], 1.125)
        self.assertEqual(len(frozen.point_rows[0]['rows']), 1)
        for restored in (frozen, pickle.loads(pickle.dumps(frozen)), PackedValue(frozen).unpack()):
            self.assertEqual(restored, frozen)
            with self.assertRaises(TypeError):
                restored.point_rows[0]['meters']['a'] = 123
            with self.assertRaises(TypeError):
                restored.point_rows[0]['rows'].append({})

    def test_scalar_subclasses_keep_the_recursive_dataclass_path(self):
        @dataclass
        class ScalarWithMetadata(float):
            metadata: dict
            def __new__(cls, metadata):
                return float.__new__(cls, 1.)
        value = ScalarWithMetadata({'rows': [1, 2]})
        frozen = immutable_record(value)
        self.assertEqual(frozen.metadata, {'rows': [1, 2]})
        with self.assertRaises(TypeError):
            frozen.metadata['rows'].append(3)


if __name__ == '__main__':
    unittest.main()
