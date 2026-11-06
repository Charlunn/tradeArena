"""Process-local BLAS thread experiment; never changes service configuration."""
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
from scripts.shadow_experiment.prefix_cost.compare_history import optional_text
from scripts.shadow_experiment.prefix_cost.measure import validate_tail

ORDER = ('inherited', 'blas1', 'blas1', 'inherited',
         'blas1', 'inherited', 'inherited', 'blas1')


def child_environment(inherited, condition):
    result = dict(inherited)
    result['PYTHONHASHSEED'] = '0'
    if condition == 'blas1':
        result['OPENBLAS_NUM_THREADS'] = '1'
    elif condition != 'inherited':
        raise ValueError('unknown thread condition')
    return result


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run(args):
    args.output.mkdir(parents=True, exist_ok=False)
    originals = {}
    for mode in ('cost_plus', 'fixed_price'):
        source = args.fixtures / mode
        raw = json.loads((source / (RID + '.json')).read_text())
        wrapper = cp.read_document(source / 'shadow.json', cp.WRAPPER_BUDGET)
        body = cp.decode(cp.loads_document(wrapper['body'].encode(), cp.BODY_BUDGET))
        validate_tail(raw['commands'], body['prefix_count'])
        for name in (RID + '.json', 'management.json', 'shadow.json', 'expected.json'):
            path = source / name
            originals[str(path)] = sha(path)
    sources = {str(path): sha(path) for path in
               (Path(__file__), Path(__file__).with_name('measure.py'),
                Path(__file__).with_name('compare_history.py'), Path(cp.__file__),
                Path(cp.__file__).with_name('json_budget.py'),
                Path(cp.__file__).with_name('run.py'))}
    conditions = {
        'source_head': subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip(),
        'source_sha256': sources, 'original_sha256': originals,
        'python': sys.version, 'order_per_reader': ORDER,
        'thread_environment': {key: os.environ.get(key) for key in
            ('OPENBLAS_NUM_THREADS', 'OMP_NUM_THREADS', 'MKL_NUM_THREADS',
             'VECLIB_MAXIMUM_THREADS', 'NUMEXPR_NUM_THREADS')},
        'cpu_quota': optional_text('/sys/fs/cgroup/cpu.max'),
        'memory_limit': optional_text('/sys/fs/cgroup/memory.max'),
        'logical_cpus_visible': os.cpu_count(),
        'scope': '32 serial fresh processes. ABBA BAAB per reader and contract. Only child OPENBLAS_NUM_THREADS differs. No cache flush, no service/system settings, no concurrent own tests; shared host load not controlled. Thread pool inspection and exact oracle are after READY. This does not control HiGHS or all process threads.'}
    (args.output / 'conditions.json').write_text(json.dumps(conditions, indent=2))
    samples = []
    for mode in ('cost_plus', 'fixed_price'):
        for reader in ('full', 'shadow'):
            for number, condition in enumerate(ORDER, 1):
                source = args.fixtures / mode
                dest = args.output / f'{mode}-{reader}-{number}-{condition}'
                dest.mkdir()
                for name in (RID + '.json', 'management.json'):
                    shutil.copy2(source / name, dest / name)
                command = [sys.executable, str(Path(__file__).with_name('measure.py')),
                           '--worker', '--arm', reader, '--fixture', str(source), '--output', str(dest)]
                start = time.perf_counter()
                with (dest / 'stderr.log').open('w') as log:
                    process = subprocess.Popen(command, cwd=ROOT,
                        env=child_environment(os.environ, condition),
                        stdout=subprocess.PIPE, stderr=log, text=True)
                    ready = process.stdout.readline().strip()
                    ready_seconds = time.perf_counter() - start
                    remaining = process.stdout.read()
                    code = process.wait()
                (dest / 'stdout.log').write_text(ready + '\n' + remaining)
                if code or ready != 'READY' or 'VERIFIED' not in remaining:
                    raise RuntimeError(f'{dest.name} failed: exit {code}, {ready}')
                metrics = json.loads((dest / 'metrics.json').read_text())
                pools = metrics.get('thread_pools_after_ready')
                if not isinstance(pools, list) or not pools:
                    raise RuntimeError('actual library thread configuration unavailable')
                blas = [pool for pool in pools if pool['user_api'] == 'blas']
                if not blas or (condition == 'blas1' and any(pool['num_threads'] != 1 for pool in blas)):
                    raise RuntimeError('requested BLAS thread configuration was not established')
                metrics.update(contract=mode, condition=condition, sample=number,
                    parent_spawn_to_ready_seconds=ready_seconds)
                samples.append(metrics)
                (args.output / 'progress.json').write_text(json.dumps(samples, indent=2))
                print(dest.name, round(ready_seconds, 3), 'verified', flush=True)
    for name, expected in {**originals, **sources}.items():
        if sha(Path(name)) != expected:
            raise AssertionError(name + ' changed during comparison')
    (args.output / 'results.json').write_text(json.dumps({
        'status': 'passed', 'samples': samples, 'all_inputs_unchanged': True}, indent=2))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--fixtures', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    run(parser.parse_args())
