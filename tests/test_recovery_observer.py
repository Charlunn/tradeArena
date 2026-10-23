"""Telemetry must preserve native inputs/results and distinguish problem changes."""
from copy import deepcopy
from pathlib import Path,PureWindowsPath
from tempfile import TemporaryDirectory
import hashlib
from scripts.diagnose_same_archive import relative_key,file_manifest
import unittest
import numpy as np
from scipy.sparse import csr_matrix
from scripts.recovery_observer import problem_hash,array_hash,sample_system


class RecoveryObserverTests(unittest.TestCase):
    def test_native_problem_fingerprint_preserves_exact_sparse_inputs(self):
        args=([1.,2.],);kwargs={'A_eq':csr_matrix([[1.,1.]]),'b_eq':[3.],'bounds':[(0.,None),(0.,4.)],'method':'highs'}
        before=(kwargs['A_eq'].data.copy(),kwargs['A_eq'].indices.copy(),kwargs['A_eq'].indptr.copy());clone=deepcopy(kwargs)
        self.assertEqual(problem_hash(args,kwargs),problem_hash(args,clone))
        for actual,expected in zip((kwargs['A_eq'].data,kwargs['A_eq'].indices,kwargs['A_eq'].indptr),before):np.testing.assert_array_equal(actual,expected)
        clone['b_eq']=[4.];self.assertNotEqual(problem_hash(args,kwargs),problem_hash(args,clone))
        clone=deepcopy(kwargs);clone['bounds'][1]=(0.,5.);self.assertNotEqual(problem_hash(args,kwargs),problem_hash(args,clone))

    def test_fingerprint_retains_structural_order_and_solution_bits(self):
        a=csr_matrix([[1.,2.]])
        b=csr_matrix((np.array([2.,1.]),np.array([1,0]),np.array([0,2])),shape=(1,2))
        self.assertNotEqual(problem_hash(([1.,2.],),{'A_eq':a}),problem_hash(([1.,2.],),{'A_eq':b}))
        self.assertNotEqual(array_hash([0.]),array_hash([-0.]))

    def test_archive_manifest_keys_are_portable_without_changing_file_bytes(self):
        self.assertEqual(relative_key(PureWindowsPath('C:/fixture/rooms/samearchive1.json'),PureWindowsPath('C:/fixture')),'rooms/samearchive1.json')
        with TemporaryDirectory() as td:
            root=Path(td);(root/'rooms').mkdir();path=root/'rooms/samearchive1.json';raw=b'{"virtual":true}';path.write_bytes(raw)
            self.assertEqual(file_manifest(root),{'rooms/samearchive1.json':hashlib.sha256(raw).hexdigest()})
            self.assertEqual(path.read_bytes(),raw)

    def test_memory_and_system_reads_are_nonnegative(self):
        first=sample_system();second=sample_system()
        self.assertGreaterEqual(second['at'],first['at']);self.assertGreaterEqual(second['process_cpu'],first['process_cpu'])
        self.assertGreater(first.get('rss',first.get('peak_rss',0)),0)


if __name__=='__main__':unittest.main()
