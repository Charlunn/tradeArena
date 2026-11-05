"""Synthetic-only fault and concurrency checks for checkpoint publication."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier
from unittest import TestCase, mock

from arena import server
from scripts.shadow_experiment import checkpoint, run


class PublicationTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fixtures = TemporaryDirectory(prefix='shadow-publish-fixtures-')
        cls.addClassCleanup(cls.fixtures.cleanup)
        cls.sources = []
        for number, power in enumerate((.02, -.02)):
            root = Path(cls.fixtures.name) / str(number)
            root.mkdir()
            room, _, _ = run.fixture('cost_plus', root)
            room.start()
            room.set_battery_plan('vpp_001', power)
            server.save_room(run.RID, room, directory=root, index_decisions=False)
            archive = root / (run.RID + '.json')
            golden = root / 'golden.json'
            checkpoint.write(room, archive, golden)
            cls.sources.append((room, archive, golden.read_bytes()))

    def setUp(self):
        self.temp = TemporaryDirectory(prefix='shadow-publish-test-')
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.authority = [path.read_bytes() for _, path, _ in self.sources]

    def tearDown(self):
        self.assertEqual([path.read_bytes() for _, path, _ in self.sources], self.authority)

    def publish(self, target, source=0):
        room, archive, _ = self.sources[source]
        return checkpoint.write(room, archive, target)

    def test_tmp_destination_survives_fsync_failure(self):
        target = self.root / 'shadow.tmp'
        target.write_bytes(self.sources[1][2])
        before = {p.name: p.read_bytes() for p in self.root.iterdir()}
        with mock.patch.object(checkpoint.os, 'fsync', side_effect=OSError('injected fsync')):
            with self.assertRaisesRegex(OSError, 'injected fsync'):
                self.publish(target)
        self.assertEqual({p.name: p.read_bytes() for p in self.root.iterdir()}, before)

    def test_existing_legacy_tmp_is_never_overwritten(self):
        legacy = self.root / 'shadow.tmp'
        legacy.write_bytes(b'unrelated retained artifact')
        target = self.root / 'shadow.json'
        self.publish(target)
        self.assertTrue(legacy.exists(), 'writer consumed another artifact')
        self.assertEqual(legacy.read_bytes(), b'unrelated retained artifact')
        self.assertEqual(target.read_bytes(), self.sources[0][2])
        self.assertEqual(set(p.name for p in self.root.iterdir()), {'shadow.tmp', 'shadow.json'})

    def test_authoritative_archive_alias_is_rejected_before_write(self):
        room, source, _ = self.sources[0]
        for kind in ('same', 'symlink', 'hardlink'):
            with self.subTest(kind=kind), TemporaryDirectory(dir=self.root) as directory:
                archive = Path(directory) / 'archive.json'
                archive.write_bytes(source.read_bytes())
                target = archive
                if kind == 'symlink':
                    target = Path(directory) / 'alias.json'
                    target.symlink_to(archive)
                elif kind == 'hardlink':
                    target = Path(directory) / 'alias.json'
                    target.hardlink_to(archive)
                with self.assertRaisesRegex(ValueError, 'archive'):
                    checkpoint.write(room, archive, target)
                self.assertEqual(archive.read_bytes(), source.read_bytes())

    def concurrent_publish(self, same_target):
        targets = [self.root / 'shadow.json',
                   self.root / ('shadow.json' if same_target else 'shadow.backup')]
        rendezvous = Barrier(2)
        replace = Path.replace
        seen = []

        def interleave(temporary, destination):
            seen.append((temporary, Path(destination), temporary.read_bytes()))
            rendezvous.wait(timeout=10)
            return replace(temporary, destination)

        with mock.patch.object(Path, 'replace', interleave), ThreadPoolExecutor(2) as pool:
            jobs = [pool.submit(self.publish, target, number)
                    for number, target in enumerate(targets)]
            errors = [job.exception(timeout=30) for job in jobs]
        self.assertEqual(errors, [None, None])
        self.assertEqual(len({temporary for temporary, _, _ in seen}), 2)
        self.assertTrue(all(temporary.parent == destination.parent
                            and temporary != destination for temporary, destination, _ in seen))
        if same_target:
            self.assertIn(targets[0].read_bytes(), [source[2] for source in self.sources])
        else:
            for target, source in zip(targets, self.sources):
                self.assertEqual(target.read_bytes(), source[2])
        self.assertEqual(set(self.root.iterdir()), set(targets))

    def test_same_stem_destinations_publish_independently(self):
        self.concurrent_publish(same_target=False)

    def test_same_destination_concurrent_writers_publish_complete_document(self):
        self.concurrent_publish(same_target=True)

    def test_replace_failure_preserves_destination_and_cleans_only_own_temp(self):
        target = self.root / 'shadow.json'
        target.write_bytes(self.sources[1][2])
        with mock.patch.object(Path, 'replace', side_effect=OSError('injected replace')):
            with self.assertRaisesRegex(OSError, 'injected replace'):
                self.publish(target)
        self.assertEqual(target.read_bytes(), self.sources[1][2])
        self.assertEqual(list(self.root.iterdir()), [target])

    def test_partial_write_flush_close_and_interrupt_preserve_old_document(self):
        factory = checkpoint.NamedTemporaryFile
        for stage in ('write', 'flush', 'close', 'interrupt'):
            with self.subTest(stage=stage), TemporaryDirectory(dir=self.root) as directory:
                target = Path(directory) / 'shadow.json'
                target.write_bytes(self.sources[1][2])

                class FaultyFile:
                    def __init__(self, *args, **kwargs):
                        self.stream = factory(*args, **kwargs)
                        self.name = self.stream.name

                    def __enter__(self):
                        return self

                    def __exit__(self, *args):
                        self.stream.__exit__(*args)
                        if stage == 'close':
                            raise OSError('injected close')

                    def write(self, data):
                        if stage in ('write', 'interrupt'):
                            self.stream.write(data[:11])
                            if stage == 'interrupt':
                                raise KeyboardInterrupt('injected interrupt')
                            raise OSError('injected write')
                        return self.stream.write(data)

                    def flush(self):
                        if stage == 'flush':
                            raise OSError('injected flush')
                        return self.stream.flush()

                    def fileno(self):
                        return self.stream.fileno()

                error = KeyboardInterrupt if stage == 'interrupt' else OSError
                with mock.patch.object(checkpoint, 'NamedTemporaryFile', FaultyFile):
                    with self.assertRaisesRegex(error, 'injected'):
                        self.publish(target)
                self.assertEqual(target.read_bytes(), self.sources[1][2])
                self.assertEqual(list(Path(directory).iterdir()), [target])

    def test_success_does_not_expose_partial_destination(self):
        target = self.root / 'shadow.json'
        target.write_bytes(self.sources[1][2])
        replace = Path.replace
        seen = []

        def inspect(temporary, destination):
            self.assertEqual(target.read_bytes(), self.sources[1][2])
            self.assertEqual(temporary.read_bytes(), self.sources[0][2])
            seen.append(temporary)
            return replace(temporary, destination)

        with mock.patch.object(Path, 'replace', inspect):
            self.publish(target)
        self.assertEqual(len(seen), 1)
        self.assertEqual(target.read_bytes(), self.sources[0][2])
        self.assertEqual(list(self.root.iterdir()), [target])
