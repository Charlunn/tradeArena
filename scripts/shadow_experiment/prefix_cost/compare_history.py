"""Serial, same-fixture process-cold comparison; never clears OS page caches."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
from scripts.shadow_experiment import checkpoint as cp
from scripts.shadow_experiment.run import RID
from scripts.shadow_experiment.prefix_cost.measure import validate_tail


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def optional_text(path):
    try:
        return Path(path).read_text().strip()
    except OSError as error:
        return {'unavailable': type(error).__name__}


def run(args):
    args.output.mkdir(parents=True, exist_ok=False)
    originals = {}
    for mode in ('cost_plus', 'fixed_price'):
        fixture = args.fixtures / mode
        raw = json.loads((fixture / (RID + '.json')).read_text())
        wrapper = cp.read_document(fixture / 'shadow.json', cp.WRAPPER_BUDGET)
        body = cp.decode(cp.loads_document(wrapper['body'].encode(), cp.BODY_BUDGET))
        validate_tail(raw['commands'], body['prefix_count'])
        for name in (RID + '.json', 'management.json', 'shadow.json', 'expected.json'):
            path = fixture / name
            originals[str(path)] = sha(path)
    sources = {str(path): sha(path) for path in
               (args.retained_reader, Path(cp.__file__), Path(__file__),
                Path(__file__).with_name('measure.py'),
                Path(__file__).with_name('history_profile.py'))}
    order = [('P-full', 'full', True), ('P-old', 'old', True), ('P-new', 'new', True),
             ('U-full-1', 'full', False), ('U-old-1', 'old', False),
             ('U-new-1', 'new', False), ('U-new-2', 'new', False),
             ('U-old-2', 'old', False), ('U-full-2', 'full', False)]
    conditions = {'source_head': subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip(),
                  'source_sha256': sources, 'original_sha256': originals,
                  'python': sys.version, 'hashseed': '0', 'order': order,
                  'cpu_quota': optional_text('/sys/fs/cgroup/cpu.max'),
                  'memory_limit': optional_text('/sys/fs/cgroup/memory.max'),
                  'logical_cpus_visible': os.cpu_count(),
                  'scope': 'Serial fresh processes; fixtures copied before timer; page cache not cleared; exact oracle after READY; no concurrent test workload.'}
    (args.output / 'conditions.json').write_text(json.dumps(conditions, indent=2))
    samples = []
    for mode in ('cost_plus', 'fixed_price'):
        for sample, arm, profiled in order:
            fixture = args.fixtures / mode
            dest = args.output / (mode + '-' + sample)
            dest.mkdir()
            for name in (RID + '.json', 'management.json'):
                shutil.copy2(fixture / name, dest / name)
            command = [sys.executable, str(Path(__file__).with_name('measure.py')),
                       '--worker', '--arm', 'full' if arm == 'full' else 'shadow',
                       '--fixture', str(fixture), '--output', str(dest)]
            if arm == 'old':
                command += ['--reader-file', str(args.retained_reader)]
            if profiled:
                command += ['--profile', '--count']
            started = time.perf_counter()
            with (dest / 'stderr.log').open('w') as log:
                process = subprocess.Popen(command, cwd=ROOT, env={**os.environ, 'PYTHONHASHSEED': '0'},
                                           stdout=subprocess.PIPE, stderr=log, text=True)
                ready = process.stdout.readline().strip()
                ready_seconds = time.perf_counter() - started
                rest = process.stdout.read()
                code = process.wait()
            (dest / 'stdout.log').write_text(ready + '\n' + rest)
            if code or ready != 'READY' or 'VERIFIED' not in rest:
                raise RuntimeError(f'{mode}/{sample} failed: exit {code}, {ready}')
            metrics = json.loads((dest / 'metrics.json').read_text())
            metrics.update(contract=mode, sample=sample, reader=arm,
                           profiled=profiled, parent_spawn_to_ready_seconds=ready_seconds)
            samples.append(metrics)
            (args.output / 'progress.json').write_text(json.dumps(samples, indent=2))
            print(mode, sample, round(ready_seconds, 3), 'verified', flush=True)
    for path, expected in {**originals, **sources}.items():
        assert sha(Path(path)) == expected, path + ' changed during comparison'
    (args.output / 'results.json').write_text(json.dumps({'status': 'passed', 'samples': samples,
                                                        'all_inputs_unchanged': True}, indent=2))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--fixtures', type=Path, required=True)
    parser.add_argument('--retained-reader', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    run(parser.parse_args())
