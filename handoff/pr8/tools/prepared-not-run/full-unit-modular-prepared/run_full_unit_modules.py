"""PREPARED_NOT_RUN: complete inventory, sequential fresh-process unittest."""
import argparse
import ctypes
from ctypes import wintypes
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import re
import signal
import subprocess
import sys


def utc():
    return datetime.now(timezone.utc).isoformat()


def guard(repo, sha):
    def git(*args):
        return subprocess.check_output(['git', '-C', str(repo), *args]).decode('utf-8').strip()
    if git('rev-parse', 'HEAD') != sha or git('status', '--porcelain=v1', '--untracked-files=no'):
        raise RuntimeError('same expected HEAD and tracked-clean required')


def free_bytes():
    class Memory(ctypes.Structure):
        _fields_ = [('length', wintypes.DWORD), ('load', wintypes.DWORD)] + [
            (n, ctypes.c_ulonglong) for n in ['total', 'free', 'totalpage', 'freepage', 'totalvirtual', 'freevirtual', 'extended']]
    value = Memory(); value.length = ctypes.sizeof(value)
    api = ctypes.WinDLL('kernel32', use_last_error=True).GlobalMemoryStatusEx
    api.argtypes = [ctypes.POINTER(Memory)]
    if not api(ctypes.byref(value)):
        raise ctypes.WinError(ctypes.get_last_error())
    return int(value.free)


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--repo', required=True, type=Path)
    p.add_argument('--expected-sha', required=True)
    p.add_argument('--expected-identity', required=True)
    p.add_argument('--output', required=True, type=Path)
    p.add_argument('--startup-min-free-gib', required=True, type=float)
    a = p.parse_args()
    if sys.platform != 'win32' or sys.version_info[:2] != (3, 12) or not sys.flags.utf8_mode:
        p.error('normal Windows Python3.12 -B -X utf8 required')
    if not sys.dont_write_bytecode or not math.isfinite(a.startup_min_free_gib) or a.startup_min_free_gib < 1:
        p.error('-B and explicit root-approved startup budget >=1GiB required')
    root = Path(__file__).resolve().parent
    inventory = json.loads((root / 'inventory.json').read_text(encoding='utf-8'))
    modules = inventory['modules']; repo = a.repo.resolve(); out = a.output.resolve()
    if len({x['pattern'] for x in modules}) != len(modules):
        p.error('duplicate basename patterns forbidden')
    actual = sorted(x.relative_to(repo).as_posix() for x in (repo / 'tests').rglob('test_*.py'))
    if actual != sorted(x['file'] for x in modules):
        p.error('complete test inventory changed; static re-review required')
    for item in modules:
        if hashlib.sha256((repo / item['file']).read_bytes()).hexdigest() != item['sha256']:
            p.error('test file hash changed; static re-review required')
    guard(repo, a.expected_sha)
    if out.exists():
        p.error('unique absent output required; old evidence never overwritten')
    identity = subprocess.check_output(['whoami'], text=True, encoding='utf-8').strip()
    if identity.lower() != a.expected_identity.lower() or not identity.lower().endswith('\\lenovo'):
        p.error('exact normal Lenovo identity required; no elevation')
    out.mkdir(parents=True)
    state = {'start': utc(), 'expected_sha': a.expected_sha, 'identity': identity,
             'expected_total_tests': inventory['expected_total_tests'], 'observed_tests': 0,
             'startup_min_free_gib': a.startup_min_free_gib, 'modules': [dict(x, status='NOT_RUN') for x in modules],
             'complete': False, 'boundary': 'Full inventory in isolated sequential processes; not affected-only. Resource peaks are discrete lower bounds.'}
    def save():
        (out / 'summary.json').write_text(json.dumps(state, indent=2), encoding='utf-8')
    save()
    try:
        for index, item in enumerate(state['modules']):
            guard(repo, a.expected_sha)
            item['startup_free_bytes'] = free_bytes()
            if item['startup_free_bytes'] < a.startup_min_free_gib * 2**30:
                raise RuntimeError('startup resource guard before module: ' + item['file'])
            folder = out / ('%02d-' % index + Path(item['file']).stem)
            command = [sys.executable, '-B', '-X', 'utf8', str(root / 'resource_run.py'),
                       '--cwd', str(repo), '--source-repo', str(repo), '--expected-sha', a.expected_sha,
                       '--expected-identity', a.expected_identity, '--output', str(folder), '--',
                       sys.executable, '-B', '-X', 'utf8', '-m', 'unittest', 'discover', '-s', 'tests',
                       '-p', item['pattern'], '-v']
            item.update(status='RUNNING', command=command, start=utc()); save()
            with (out / (folder.name + '.wrapper-stdout.txt')).open('x', encoding='utf-8') as stdout, \
                 (out / (folder.name + '.wrapper-stderr.txt')).open('x', encoding='utf-8') as stderr:
                process = subprocess.Popen(command, cwd=repo, stdin=subprocess.DEVNULL, stdout=stdout, stderr=stderr,
                                           creationflags=subprocess.CREATE_NEW_PROCESS_GROUP)
                item['resource_runner_pid'] = process.pid; save()
                try:
                    wrapper_exit = process.wait()
                except BaseException:
                    # Signal only our captured wrapper; its own cleanup owns its child tree.
                    if process.poll() is None:
                        process.send_signal(signal.CTRL_BREAK_EVENT)
                        try:
                            process.wait(timeout=60)
                        except subprocess.TimeoutExpired:
                            item['status'] = 'OWN_RUNNER_CLOSE_UNCONFIRMED'; save()
                    raise
            item['resource_wrapper_exit'] = wrapper_exit; item['end'] = utc()
            evidence = json.loads((folder / 'status.json').read_text(encoding='utf-8'))
            item['child_exit'] = evidence['subprocess_exit_code']
            item['sampling_complete'] = evidence['complete']
            for field in ['own_tree_max_sum_working_set_bytes_sampled', 'own_tree_max_sum_private_bytes_sampled', 'system_min_free_physical_bytes_sampled']:
                item[field] = evidence[field]
            text = (folder / 'stderr.txt').read_text(encoding='utf-8')
            counts = re.findall(r'^Ran (\d+) tests? in ', text, re.MULTILINE)
            item['observed_tests'] = int(counts[-1]) if len(counts) == 1 else None
            item['unittest_ok'] = bool(re.search(r'^OK\s*$', text, re.MULTILINE))
            item['skipped'] = bool(re.search(r'^OK \(.*skipped=|^test_.* \.\.\. skipped ', text, re.MULTILINE))
            guard(repo, a.expected_sha)
            if item['child_exit'] != 0 or not item['unittest_ok'] or item['skipped'] or item['observed_tests'] != item['static_test_methods']:
                item['status'] = 'UNIT_FAILED_OR_COVERAGE_MISMATCH'; save()
                raise RuntimeError('module unit outcome/count/skip failed: ' + item['file'])
            state['observed_tests'] += item['observed_tests']
            item['status'] = 'UNIT_OK' if wrapper_exit == 0 and evidence['complete'] else 'UNIT_OK_RESOURCE_INCOMPLETE'
            save()
            if item['status'] != 'UNIT_OK':
                # A denied telemetry query must remain UNKNOWN, but does not
                # invalidate an actually completed unit module or block all
                # remaining safe modules. Execution/source errors still stop.
                telemetry_only = (evidence.get('source_unchanged') is True and
                                  evidence.get('runner_errors') and
                                  all(row.get('kind') == 'sampling-coverage'
                                      for row in evidence['runner_errors']))
                if not telemetry_only:
                    raise RuntimeError('non-telemetry runner error; remaining NOT_RUN')
        if state['observed_tests'] != inventory['expected_total_tests']:
            raise RuntimeError('full196 total mismatch')
        state['complete'] = True
        state['resource_sampling_complete'] = all(x.get('sampling_complete') is True for x in state['modules'])
        state['end'] = utc(); save()
        return 0
    except BaseException as error:
        state['first_error'] = repr(error); state['end'] = utc(); save()
        (out / 'first-error.txt').write_text(repr(error), encoding='utf-8')
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
