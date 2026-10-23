"""Repeat a fixed synthetic cold replay in fresh processes; never production data.

Use --source-root for a pinned checkout. Every source builds its own compatible
archive. Run this script alternately against each source on the same machine.
This controls workload/process lifetime, not OS disk caches or office networks.
"""
import argparse
from contextlib import ExitStack
from datetime import date
import gc
import hashlib
import json
from pathlib import Path
import platform
import shutil
import subprocess
import sys
from time import perf_counter, process_time
from unittest.mock import patch
from uuid import UUID


def peak_memory_bytes():
    if sys.platform == 'win32':
        import ctypes
        from ctypes import wintypes
        class Counters(ctypes.Structure):
            _fields_ = [('cb', wintypes.DWORD), ('faults', wintypes.DWORD)] + [
                (name, ctypes.c_size_t) for name in
                ('peak_working_set', 'working_set', 'peak_paged', 'paged',
                 'peak_nonpaged', 'nonpaged', 'pagefile', 'peak_pagefile')]
        counters = Counters()
        counters.cb = ctypes.sizeof(counters)
        ctypes.windll.kernel32.GetCurrentProcess.restype = wintypes.HANDLE
        query = ctypes.windll.psapi.GetProcessMemoryInfo
        query.argtypes = [wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD]
        if not query(ctypes.windll.kernel32.GetCurrentProcess(), ctypes.byref(counters), counters.cb):
            raise ctypes.WinError()
        return counters.peak_working_set
    import resource
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return peak if sys.platform == 'darwin' else peak * 1024


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source-root', type=Path, required=True)
    parser.add_argument('--output-dir', type=Path, required=True)
    parser.add_argument('--repeats', type=int, default=4)
    parser.add_argument('--worker', type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args()
    source = args.source_root.resolve()
    sys.path.insert(0, str(source))
    from arena import server as api
    from arena.config import load_rules_for_date
    from arena.decision_data import DecisionStore
    from arena.engine_version import ENGINE_FINGERPRINT
    from arena.management import Management
    from arena.room import TrainingRoom, token_hash
    from scripts.benchmark_room_restore import record_digest
    assert Path(api.__file__).resolve() == source / 'arena/server.py'
    room_id = 'coldprobe001'
    if args.worker:
        directory = args.worker
        if (directory / 'result.json').exists():
            raise ValueError('refuse to overwrite worker evidence')
        stages = {}
        def measured(name, function):
            def call(*a, **kw):
                wall, cpu = perf_counter(), process_time()
                try:
                    return function(*a, **kw)
                finally:
                    row = stages.setdefault(name, {'calls': 0, 'wall_seconds': 0., 'cpu_seconds': 0.})
                    row['calls'] += 1
                    row['wall_seconds'] += perf_counter() - wall
                    row['cpu_seconds'] += process_time() - cpu
            return call
        collections = []
        gc_started = {}
        def gc_event(phase, info):
            generation = info['generation']
            if phase == 'start':
                gc_started[generation] = perf_counter()
            else:
                collections.append({'generation': generation,
                                    'seconds': perf_counter() - gc_started.pop(generation),
                                    'collected': info['collected']})
        archive = directory / (room_id + '.json')
        before = hashlib.sha256(archive.read_bytes()).hexdigest()
        with ExitStack() as stack:
            for owner, attribute, name in (
                    (api, '_room_from_archive', 'construct'),
                    (api, '_prepare_export_records', 'freeze_export'),
                    (api.json, 'loads', 'json_decode'),
                    (DecisionStore, 'append', 'index'),
                    (TrainingRoom, 'start', 'start'),
                    (TrainingRoom, 'advance_day', 'advance_day'),
                    (TrainingRoom, 'submit', 'submit'),
                    (TrainingRoom, 'assign_seat', 'assign_seat')):
                stack.enter_context(patch.object(owner, attribute, measured(name, getattr(owner, attribute))))
            gc.callbacks.append(gc_event)
            wall, cpu = perf_counter(), process_time()
            try:
                restored = api.load_room(room_id, directory=directory,
                                         management=Management(directory / 'management.json'))
            finally:
                seconds, cpu_seconds = perf_counter() - wall, process_time() - cpu
                gc.callbacks.remove(gc_event)
        peak_bytes = peak_memory_bytes()
        expected = json.loads((directory.parent / 'expected.json').read_text())
        actual = record_digest(restored)
        assert actual == expected['digest'], 'complete live/replay mismatch'
        assert hashlib.sha256(archive.read_bytes()).hexdigest() == before, 'archive changed'
        indexed = DecisionStore(directory / 'decisions.sqlite3').decisions(room_id)
        assert {r['id'] for r in indexed} == set(expected['evidence_ids'])
        assert indexed == expected['pending_records'], 'indexed original content changed'
        report = {'seconds': seconds, 'cpu_seconds': cpu_seconds, 'stages': stages,
                  'peak_process_memory_bytes': peak_bytes,
                  'gc': collections, 'digest': actual, 'archive_sha256': before,
                  'exact_replay': True, 'evidence_ids_equal': True, 'archive_unchanged': True}
        (directory / 'result.json').write_text(json.dumps(report, indent=2))
        print(json.dumps({'seconds': seconds, 'cpu_seconds': cpu_seconds}), flush=True)
        return
    if args.repeats < 1:
        parser.error('--repeats must be positive')
    output = args.output_dir.resolve()
    output.mkdir(parents=True, exist_ok=False)
    template = output / 'template'
    template.mkdir()
    day = date(2026, 10, 28)
    room = TrainingRoom(load_rules_for_date(day), day, 73,
                        token_hash('synthetic-host'), token_hash('synthetic-invite'),
                        training_end_day=date(2026, 10, 31), clock_options={'mode': 'manual'},
                        roster_settings={'physical_quantity_multiplier': 30},
                        physical_options={'npc_enabled': True, 'npc_policy': 'enterprise-reconstruction-v1',
                                          'npc_arrivals': True, 'synthetic_mixed_generation': True})
    room.room_id = room_id
    actors = [r.id for r in room.roster if r.kind == 'industrial' and r.claimable][:6]
    for index, actor in enumerate(actors):
        room.assign_seat(actor, 'Synthetic member ' + str(index), token_hash('synthetic-member-' + str(index)))
    room.start()
    room.advance_day()
    for period in range(4):
        for actor in actors:
            room.submit(actor, 'buy', date(2026, 10, 31), period, .08, .001)
    # Keep one genuine pending original without changing replay economics.
    room.record_decisions = True
    # Fix only this synthetic original's creation inputs. Different archives
    # must retain the same ID/content for cross-source equivalence; production
    # UUID/time generation and durable acknowledgement are unchanged.
    with patch('arena.decision_data.uuid4',return_value=UUID('00000000-0000-4000-8000-000000007325')), \
         patch('arena.decision_data.utc_now',return_value='2026-10-28T00:00:00.000+00:00'):
        room.trace(actors[0], 'human', 'cold_probe', {}, {}, {'accepted': True})
    api.save_room(room_id, room, directory=template, index_decisions=False)
    expected = {'digest': record_digest(room), 'evidence_ids': [r['id'] for r in room.pending_decisions],
                'pending_records': room.pending_decisions}
    assert len(expected['evidence_ids']) == 1, 'probe must exercise a real pending original'
    (output / 'expected.json').write_text(json.dumps(expected, indent=2))
    commands_digest = hashlib.sha256(json.dumps(room.commands, sort_keys=True).encode()).hexdigest()
    metadata = {'source_commit': subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=source, text=True).strip(),
                'engine_fingerprint': ENGINE_FINGERPRINT, 'platform': platform.platform(),
                'python': sys.version, 'subjects': len(room.roster), 'physical_steps': room.physical.step,
                'commands': len(room.commands), 'commands_sha256': commands_digest,
                'method': 'fresh process per replay; same archive bytes within each block; no held room; no OS cache purge',
                'http_concurrency': False, 'office_network_acceptance': False}
    del room
    gc.collect()
    results = []
    for index in range(args.repeats):
        run = output / ('run-' + str(index + 1))
        shutil.copytree(template, run)
        subprocess.run([sys.executable, str(Path(__file__).resolve()), '--source-root', str(source),
                        '--output-dir', str(output), '--worker', str(run)], check=True)
        results.append(json.loads((run / 'result.json').read_text()))
    (output / 'report.json').write_text(json.dumps({**metadata, 'runs': results}, indent=2))


if __name__ == '__main__':
    main()
