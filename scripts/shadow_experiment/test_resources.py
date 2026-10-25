"""Resource guards are experimental and do not enable service takeover."""
import json,unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
class ResourceTests(unittest.TestCase):
 def api(self):
  from scripts.shadow_experiment.json_budget import Budget,loads_document,dumps_document,read_document
  return Budget,loads_document,dumps_document,read_document
 def test_depth_and_nodes_rejected_before_stdlib_object_parse(self):
  B,loads,_,_=self.api()
  for raw,b in [(b'[[[0]]]',B(max_depth=2)),(b'[0,0,0]',B(max_nodes=3))]:
   with self.subTest(raw=raw),patch('json.loads',side_effect=AssertionError('parser must not be reached')),self.assertRaises(ValueError):loads(raw,b)
 def test_string_key_number_and_container_limits_before_parse(self):
  B,loads,_,_=self.api()
  for raw,b in [(b'"12345"',B(max_string_bytes=4)),(b'{"abcde":0}',B(max_key_bytes=4)),(b'12345',B(max_number_bytes=4)),(b'[1,2,3]',B(max_items=2))]:
   with self.subTest(raw=raw),patch('json.loads',side_effect=AssertionError('late budget')),self.assertRaises(ValueError):loads(raw,b)
 def test_exact_limits_and_writer_reader_same_byte_limit(self):
  B,loads,dumps,read=self.api();b=B(max_bytes=5,max_nodes=3,max_items=2,max_depth=1)
  self.assertEqual(dumps([0,0],b),b'[0,0]');self.assertEqual(loads(b'[0,0]',b),[0,0])
  for fn in (lambda:dumps([0,0,0],b),lambda:loads(b'[0,0,0]',b)):
   with self.assertRaises(ValueError):fn()
  self.assertEqual(loads(b'"1234"',B(max_string_bytes=4)),'1234');self.assertEqual(loads(b'[[0]]',B(max_depth=2)),[[0]])
  with TemporaryDirectory() as td:
   p=Path(td)/'data';p.write_bytes(b'[0,0]');self.assertEqual(read(p,b),[0,0]);p.write_bytes(b'[0,0,0]')
   with patch('json.loads',side_effect=AssertionError('oversize parsed')),self.assertRaises(ValueError):read(p,b)
 def test_truncated_malformed_duplicate_and_nonfinite_fail(self):
  B,loads,_,_=self.api()
  for raw in (b'{',b'"abc',b'[0,]',b'{"x":1,"x":2}',b'NaN',b'1e999',b'{"a":1,"\\u0061":2}',b'"\\uZZZZ"',b'[true false]',b'0 0',b'"\xff"'):
   with self.subTest(raw=raw),self.assertRaises(ValueError):loads(raw,B())
 def test_escaped_quotes_count_and_unicode_lexical_bytes(self):
  B,loads,dumps,_=self.api()
  value='a"b\\c';raw=dumps(value,B());self.assertEqual(loads(raw,B()),value)
  with self.assertRaises(ValueError):loads(b'"\\u0041"',B(max_string_bytes=5))
  self.assertEqual(loads(b'"\\u0041"',B(max_string_bytes=6)),'A')

class AdditionalResourceTests(unittest.TestCase):
 def test_seeded_legal_roundtrips_and_reject_truncated_at_each_position(self):
  from scripts.shadow_experiment.json_budget import loads_document,dumps_document
  from random import Random
  rng=Random(73)
  def make(depth):
   kind=rng.randrange(7 if depth else 5)
   if kind==0:return None
   if kind==1:return bool(rng.randrange(2))
   if kind==2:return rng.randint(-10000,10000)
   if kind==3:return rng.uniform(-100.,100.)
   if kind==4:return rng.choice(['a"b','汉字','\\slash','line\nend',''])
   if kind==5:return [make(depth-1) for _ in range(rng.randrange(5))]
   return {str(i):make(depth-1) for i in range(rng.randrange(5))}
  for _ in range(500):
   value=make(4);self.assertEqual(loads_document(dumps_document(value)),value)
  raw=dumps_document({'x':[True,False,None,{'nested':'a"b'}]})
  for i in range(len(raw)):
   with self.subTest(prefix=i),self.assertRaises(ValueError):loads_document(raw[:i])
 def test_object_items_nodes_keys_and_numeric_exact_boundaries(self):
  from scripts.shadow_experiment.json_budget import Budget,loads_document
  self.assertEqual(loads_document(b'{"a":0}',Budget(max_items=1,max_nodes=3,max_key_bytes=1)),{'a':0})
  for raw,b in [(b'{"a":0,"b":0}',Budget(max_items=1)),(b'{"a":0}',Budget(max_nodes=2)),(b'123',Budget(max_number_bytes=2)),(b'1e999',Budget())]:
   with patch('json.loads',side_effect=AssertionError('resource rejected before parsing')),self.assertRaises(ValueError):loads_document(raw,b)
  self.assertEqual(loads_document(b'12',Budget(max_number_bytes=2)),12)
  self.assertFalse(loads_document(b'false',Budget(max_number_bytes=1)))
 def test_file_growth_cannot_turn_bounded_read_into_unbounded_allocation(self):
  from scripts.shadow_experiment import json_budget as jb
  from types import SimpleNamespace
  from unittest.mock import MagicMock
  import stat
  with TemporaryDirectory() as td:
   p=Path(td)/'data';p.write_bytes(b'0'*1000)
   with open(p,'rb') as source:
    spy=MagicMock(wraps=source);spy.__enter__.return_value=spy
    with patch('builtins.open',return_value=spy),patch.object(jb.os,'fstat',return_value=SimpleNamespace(st_mode=stat.S_IFREG,st_size=0)),patch('json.loads',side_effect=AssertionError('oversize parsed')),self.assertRaises(ValueError):jb.read_document(p,jb.Budget(max_bytes=5))
    spy.read.assert_called_once_with(6)

class WrapperResourceTests(unittest.TestCase):
 def test_malformed_wrapper_types_reject_without_candidate(self):
  import hashlib
  from scripts.shadow_experiment import checkpoint as cp
  examples=[[],{'body':0,'sha256':'0'*64},{'body':'0','sha256':hashlib.sha256(b'0').hexdigest()},{'body':'{}','sha256':'not-a-digest'}]
  with TemporaryDirectory() as td:
   root=Path(td);p=root/'checkpoint'
   for value in examples:
    p.write_text(json.dumps(value))
    with self.subTest(value=value),patch.object(cp.server,'_room_from_archive',side_effect=AssertionError('invalid type constructed candidate')),self.assertRaises(ValueError):cp.read(root/'missing-authority',p,root)

if __name__=='__main__':unittest.main()
