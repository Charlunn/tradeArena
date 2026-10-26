"""Harness-only guards; no loader or archive mutation."""
import unittest
from scripts.shadow_experiment.prefix_cost.measure import validate_tail
class TailPreflightTests(unittest.TestCase):
 def test_supported_tail_is_accepted(self):
  validate_tail([{'type':'join'},{'type':'tick'},{'type':'request_receipt'}],1)
 def test_unknown_or_missing_tail_is_rejected(self):
  for command in ({'type':'cancel'},{'type':'future_command'},{}):
   with self.subTest(command=command),self.assertRaises(ValueError):validate_tail([command],0)
 def test_unsupported_type_is_never_silently_skipped(self):
  with self.assertRaises(ValueError):validate_tail([{'type':'tick'},{'type':'auction_clear'},{'type':'advance'}],0)
if __name__=='__main__':unittest.main()
