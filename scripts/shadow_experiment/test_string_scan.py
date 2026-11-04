"""Exact lexical byte limits and malformed strings for the bounded scanner."""
import json
import unittest
from unittest.mock import patch
from scripts.shadow_experiment.json_budget import Budget, loads_document, preflight


class StringScanTests(unittest.TestCase):
    def test_every_byte_matches_json_string_validation(self):
        for byte in range(256):
            raw = b'"prefix' + bytes([byte]) + b'suffix"'
            with self.subTest(byte=byte):
                try:
                    expected = json.loads(raw)
                except (ValueError, UnicodeError):
                    with self.assertRaises(ValueError):
                        loads_document(raw)
                else:
                    self.assertEqual(loads_document(raw), expected)

    def test_lexical_limits_around_each_escape_and_long_span(self):
        for value in ('', 'a' * 8192, '汉字', 'x"y', '\\' * 40,
                      '\n\r\t\b\f', 'a' * 511 + '\n' + 'b' * 513):
            raw = json.dumps(value, ensure_ascii=True).encode()
            size = len(raw) - 2
            for limit in sorted({max(1, size - 1), max(1, size), size + 1}):
                with self.subTest(size=size, limit=limit):
                    budget = Budget(max_string_bytes=limit)
                    if size > limit:
                        with patch('json.loads', side_effect=AssertionError('late rejection')):
                            with self.assertRaises(ValueError):
                                loads_document(raw, budget)
                    else:
                        self.assertEqual(loads_document(raw, budget), value)

    def test_invalid_escape_or_control_after_long_span_rejected_before_parse(self):
        for tail in (b'\\q"', b'\\uZZZZ"', b'\\u123"', b'\\', b'\x00"', b'\x1f"'):
            raw = b'"' + b'x' * 4096 + tail
            with self.subTest(tail=tail), patch('json.loads', side_effect=AssertionError('late rejection')):
                with self.assertRaises(ValueError):
                    loads_document(raw)

    def test_budget_stops_unterminated_large_string(self):
        for raw in (b'"' + b'a' * 10000, b'"' + b'a' * 10000 + b'"'):
            with self.assertRaisesRegex(ValueError, 'field byte budget'):
                preflight(raw, Budget(max_string_bytes=8))

    def test_exact_key_limit_including_encoded_escape(self):
        raw = b'{"aa\\u0041":0}'
        self.assertEqual(loads_document(raw, Budget(max_key_bytes=8)), {'aaA': 0})
        with patch('json.loads', side_effect=AssertionError('late rejection')):
            with self.assertRaises(ValueError):
                loads_document(raw, Budget(max_key_bytes=7))


if __name__ == '__main__':
    unittest.main()
