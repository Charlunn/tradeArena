from datetime import date
from random import Random
from unittest.mock import patch
from dataclasses import replace
import unittest
from arena.finished_checkpoint import encode
from scripts.shadow_experiment.json_budget import Budget,dumps_document
class EncodedDocumentTests(unittest.TestCase):
 def api(self):
  from scripts.shadow_experiment.encoded_document import encode_document
  return encode_document
 def test_same_exact_wire_for_tagged_values_and_seeded_mixed_graphs(self):
  fn=self.api();rng=Random(73)
  def make(depth):
   if not depth:return rng.choice([None,True,-0.0,1.,'汉字','a"\\\n',date(2026,10,26)])
   choice=rng.randrange(4)
   if choice==0:return [make(depth-1) for _ in range(3)]
   if choice==1:return tuple(make(depth-1) for _ in range(3))
   if choice==2:return {('key',i):make(depth-1) for i in range(3)}
   return {'synthetic','other',str(depth)}
  for _ in range(200):
   value=make(3);self.assertEqual(fn(value),dumps_document(encode(value)))
 def test_existing_depth_type_finite_and_resource_rejections_remain(self):
  fn=self.api()
  for value in (float('nan'),float('inf'),object(),b'not-a-supported-type'):
   with self.subTest(value=type(value)),self.assertRaises(ValueError):fn(value)
  value=0
  for _ in range(42):value=[value]
  with self.assertRaises(ValueError):fn(value)
  for value,b in [([0,0,0],Budget(max_nodes=3)),('a'*10,Budget(max_string_bytes=9)),([0,0,0],Budget(max_items=2))]:
   with self.subTest(value=value),self.assertRaises(ValueError):fn(value,b)
 def test_incremental_byte_cap_stops_before_accepting_large_output(self):
  fn=self.api();b=Budget(max_bytes=5)
  self.assertEqual(fn([0,0],b),b'[0,0]')
  with self.assertRaises(ValueError):fn([0,0,0],b)
 def test_temporary_buffer_closes_after_success_or_rejection(self):
  from io import BytesIO
  from scripts.shadow_experiment import encoded_document as module
  held=[]
  def factory():
   value=BytesIO();held.append(value);return value
  with patch.object(module,'BytesIO',side_effect=factory):
   wire=module.encode_document({'a':[1,2]});self.assertTrue(held[-1].closed)
   with self.assertRaises(ValueError):module.encode_document([0,0,0],Budget(max_bytes=5))
   self.assertTrue(held[-1].closed)
  self.assertEqual(wire,dumps_document(encode({'a':[1,2]})))

if __name__=='__main__':unittest.main()
