"""PREPARED_NOT_RUN: own subprocess exit/source/1s Windows resource evidence.
Derived from run_check_outer.py; standard library only, no credential/heap reads.
"""
from __future__ import annotations
import argparse
import ctypes as C
from ctypes import wintypes as W
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import threading
import time
import traceback


def utc():
    return datetime.now(timezone.utc).isoformat()


def source_snapshot(repo):
    def git(*args):
        return subprocess.check_output(['git', '-C', str(repo), *args])
    patch = git('diff', '--binary', 'HEAD', '--')
    untracked = {}
    for raw in git('ls-files', '--others', '--exclude-standard', '-z', '--', 'arena', 'static', 'tests', 'worldpilot').split(b'\0'):
        if not raw:
            continue
        name = raw.decode('utf-8')
        if Path(name).suffix.lower() not in {'.py', '.js', '.cjs', '.mjs', '.css', '.html', '.svg'}:
            continue  # Never hash auth/session/management JSON or non-code data stores.
        file = (repo / name).resolve()
        if not file.is_relative_to(repo) or not file.is_file():
            raise RuntimeError('Untracked source path escapes repository or is not a file')
        digest = hashlib.sha256()
        with file.open('rb') as stream:
            for chunk in iter(lambda: stream.read(65536), b''):
                digest.update(chunk)
        untracked[name] = digest.hexdigest()
    return {'head': git('rev-parse', 'HEAD').decode('utf-8').strip(),
            'tracked_diff_sha256': hashlib.sha256(patch).hexdigest(),
            'tracked_diff_bytes': len(patch),
            'tracked_status': git('status', '--porcelain=v1', '--untracked-files=no').decode('utf-8'),
            'tracked_clean': not patch, 'untracked_source_sha256': untracked}


def redact(text):
    return re.sub(r'(?i)\bBearer\s+[^\s\"\x27\\]+', 'Bearer [REDACTED]', text)


class WindowsCounters:
    """Only PID/PPID/birth and memory counters. Handles prevent PID-reuse cleanup."""
    STILL_ACTIVE = 259
    QUERY = 0x1000  # PROCESS_QUERY_LIMITED_INFORMATION; no VM_READ
    TERMINATE = 0x0001
    TH32CS_SNAPPROCESS = 2

    class ENTRY(C.Structure):
        _fields_ = [('dwSize', W.DWORD), ('cntUsage', W.DWORD),
                    ('th32ProcessID', W.DWORD), ('th32DefaultHeapID', C.c_size_t),
                    ('th32ModuleID', W.DWORD), ('cntThreads', W.DWORD),
                    ('th32ParentProcessID', W.DWORD), ('pcPriClassBase', W.LONG),
                    ('dwFlags', W.DWORD), ('szExeFile', W.WCHAR * 260)]

    class MEMORY(C.Structure):
        _fields_ = [('cb', W.DWORD), ('PageFaultCount', W.DWORD),
                    ('PeakWorkingSetSize', C.c_size_t), ('WorkingSetSize', C.c_size_t),
                    ('QuotaPeakPagedPoolUsage', C.c_size_t), ('QuotaPagedPoolUsage', C.c_size_t),
                    ('QuotaPeakNonPagedPoolUsage', C.c_size_t), ('QuotaNonPagedPoolUsage', C.c_size_t),
                    ('PagefileUsage', C.c_size_t), ('PeakPagefileUsage', C.c_size_t),
                    ('PrivateUsage', C.c_size_t)]

    class SYSTEM(C.Structure):
        _fields_ = [('dwLength', W.DWORD), ('dwMemoryLoad', W.DWORD),
                    ('ullTotalPhys', C.c_ulonglong), ('ullAvailPhys', C.c_ulonglong),
                    ('ullTotalPageFile', C.c_ulonglong), ('ullAvailPageFile', C.c_ulonglong),
                    ('ullTotalVirtual', C.c_ulonglong), ('ullAvailVirtual', C.c_ulonglong),
                    ('ullAvailExtendedVirtual', C.c_ulonglong)]

    def __init__(self):
        self.k = C.WinDLL('kernel32', use_last_error=True)
        self.p = C.WinDLL('psapi', use_last_error=True)
        self.k.CreateToolhelp32Snapshot.argtypes = [W.DWORD, W.DWORD]
        self.k.CreateToolhelp32Snapshot.restype = W.HANDLE
        self.k.Process32FirstW.argtypes = [W.HANDLE, C.POINTER(self.ENTRY)]
        self.k.Process32NextW.argtypes = [W.HANDLE, C.POINTER(self.ENTRY)]
        self.k.OpenProcess.argtypes = [W.DWORD, W.BOOL, W.DWORD]
        self.k.OpenProcess.restype = W.HANDLE
        self.k.CloseHandle.argtypes = [W.HANDLE]
        self.k.GetProcessTimes.argtypes = [W.HANDLE] + [C.POINTER(W.FILETIME)] * 4
        self.k.GetExitCodeProcess.argtypes = [W.HANDLE, C.POINTER(W.DWORD)]
        self.k.TerminateProcess.argtypes = [W.HANDLE, W.UINT]
        self.k.GlobalMemoryStatusEx.argtypes = [C.POINTER(self.SYSTEM)]
        self.p.GetProcessMemoryInfo.argtypes = [W.HANDLE, C.POINTER(self.MEMORY), W.DWORD]
        self.owned = {}
        self.root_birth = None
        self.failures = []
        self.rejected_pids = {}
        self.memory_denied_pids = set()

    def process_table(self):
        snap = self.k.CreateToolhelp32Snapshot(self.TH32CS_SNAPPROCESS, 0)
        if snap == C.c_void_p(-1).value:
            raise C.WinError(C.get_last_error())
        rows = {}
        try:
            e = self.ENTRY(); e.dwSize = C.sizeof(e)
            good = self.k.Process32FirstW(snap, C.byref(e))
            while good:
                rows[int(e.th32ProcessID)] = int(e.th32ParentProcessID)
                good = self.k.Process32NextW(snap, C.byref(e))
            return rows
        finally:
            self.k.CloseHandle(snap)

    def birth(self, handle):
        times = [W.FILETIME() for _ in range(4)]
        if not self.k.GetProcessTimes(handle, *(C.byref(t) for t in times)):
            raise C.WinError(C.get_last_error())
        return int(times[0].dwHighDateTime) * 2**32 + int(times[0].dwLowDateTime)

    def active(self, item):
        code = W.DWORD()
        return bool(self.k.GetExitCodeProcess(item['handle'], C.byref(code))) and code.value == self.STILL_ACTIVE

    def admit(self, pid, parent, root=False):
        if pid in self.owned or pid in self.rejected_pids:
            return
        handle = self.k.OpenProcess(self.QUERY, False, pid)
        if not handle:
            row = {'time': utc(), 'pid': pid, 'parent_pid': parent,
                   'operation': 'candidate-child-open', 'winerror': C.get_last_error(),
                   'identity': 'UNKNOWN_NOT_COUNTED', 'retry': 'NEVER_THIS_RUN'}
            self.rejected_pids[pid] = row
            self.failures.append(row)
            return
        try:
            born = self.birth(handle)
            if not root and (born < self.root_birth or
                             born < self.owned[parent]['creation_filetime']):
                self.k.CloseHandle(handle)
                return
            if root:
                self.root_birth = born
            self.owned[pid] = {'pid': pid, 'parent_pid': parent, 'creation_filetime': born,
                               'handle': handle, 'max_working_set_bytes': 0,
                               'max_private_bytes': 0, 'samples': 0}
        except BaseException:
            self.k.CloseHandle(handle)
            raise

    def sample(self):
        system = self.SYSTEM(); system.dwLength = C.sizeof(system)
        if not self.k.GlobalMemoryStatusEx(C.byref(system)):
            raise C.WinError(C.get_last_error())
        table = self.process_table()
        # Only descendants of a still-active, handle-identified owned parent.
        changed = True
        while changed:
            changed = False
            for pid, parent in table.items():
                if pid not in self.owned and pid not in self.rejected_pids and parent in self.owned and self.active(self.owned[parent]):
                    before = len(self.owned)
                    self.admit(pid, parent)
                    changed |= len(self.owned) != before
        rows = []
        for pid, item in self.owned.items():
            if not self.active(item) or pid in self.memory_denied_pids:
                continue
            mem = self.MEMORY(); mem.cb = C.sizeof(mem)
            if not self.p.GetProcessMemoryInfo(item['handle'], C.byref(mem), mem.cb):
                self.failures.append({'time': utc(), 'pid': pid, 'operation': 'own-memory-counters',
                                      'winerror': C.get_last_error(), 'retry': 'NEVER_THIS_RUN'})
                self.memory_denied_pids.add(pid)
                continue
            ws, private = int(mem.WorkingSetSize), int(mem.PrivateUsage)
            item['max_working_set_bytes'] = max(item['max_working_set_bytes'], ws)
            item['max_private_bytes'] = max(item['max_private_bytes'], private)
            item['samples'] += 1
            rows.append({'pid': pid, 'parent_pid': item['parent_pid'],
                         'creation_filetime': item['creation_filetime'],
                         'working_set_bytes': ws, 'private_bytes': private})
        return {'time': utc(), 'free_physical_bytes': int(system.ullAvailPhys),
                'own_processes': rows, 'own_sum_working_set_bytes': sum(r['working_set_bytes'] for r in rows),
                'own_sum_private_bytes': sum(r['private_bytes'] for r in rows)}

    def terminate_observed_children(self):
        # Cleanup access is requested only on exceptional own-child cleanup.
        # A separate handle must identify the exact already admitted PID+birth.
        for item in reversed(list(self.owned.values())):
            if not self.active(item) or item.get('cleanup_attempted'):
                continue
            item['cleanup_attempted'] = True
            cleanup = self.k.OpenProcess(self.QUERY | self.TERMINATE, False, item['pid'])
            if not cleanup:
                self.failures.append({'time': utc(), 'pid': item['pid'],
                    'operation': 'own-cleanup-access-unavailable', 'winerror': C.get_last_error()})
                continue
            try:
                if self.birth(cleanup) != item['creation_filetime']:
                    self.failures.append({'time': utc(), 'pid': item['pid'],
                        'operation': 'own-cleanup-birth-mismatch-not-terminated'})
                    continue
                if not self.k.TerminateProcess(cleanup, 1):
                    self.failures.append({'time': utc(), 'pid': item['pid'],
                        'operation': 'own-cleanup-terminate-failed', 'winerror': C.get_last_error()})
            finally:
                self.k.CloseHandle(cleanup)

    def summary(self):
        return [{k: v for k, v in item.items() if k != 'handle'} for item in self.owned.values()]

    def close(self):
        for item in self.owned.values():
            self.k.CloseHandle(item['handle'])


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--cwd', required=True, type=Path)
    parser.add_argument('--source-repo', required=True, type=Path)
    parser.add_argument('--expected-sha', required=True)
    parser.add_argument('--expected-identity', required=True)
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('command', nargs=argparse.REMAINDER)
    args = parser.parse_args()
    command = args.command[1:] if args.command[:1] == ['--'] else args.command
    if not command:
        parser.error('explicit command required')
    if os.name != 'nt' or sys.version_info[:2] != (3, 12) or sys.flags.utf8_mode != 1:
        parser.error('normal Windows/Python3.12/-X utf8 required')
    if any(re.match(r'(?i)(?:--?|/)(?:password|token|secret|authorization|cookie)(?:=|:|$)', arg)
           or re.search(r'(?i)\bBearer\s+|(?:authorization|cookie)\s*:', arg) for arg in command):
        parser.error('credential-bearing command arguments forbidden; values never recorded')
    identity = subprocess.check_output(['whoami'], text=True, encoding='utf-8').strip()
    if identity.lower() != args.expected_identity.lower() or not identity.lower().endswith('\\lenovo'):
        parser.error('exact normal Lenovo identity mismatch; no elevation or alternative identity')
    repo, cwd, out = args.source_repo.resolve(), args.cwd.resolve(), args.output.resolve()
    if out.exists():
        parser.error('output must be absent; preserve old/partial evidence')
    before = source_snapshot(repo)
    if before['head'] != args.expected_sha:
        parser.error('source HEAD mismatch before process creation')
    out.mkdir(parents=True, exist_ok=False)
    start = utc(); process = None; monitor = None; errors = []; reader_errors = []
    samples = 0; min_free = None; max_sum_ws = 0; max_sum_private = 0
    threads = []; code = None; interrupted = False
    def fail(kind, error):
        row = {'time': utc(), 'kind': kind, 'error': redact(str(error))}
        errors.append(row)
        first = out / 'first-error.json'
        if not first.exists():
            first.write_text(json.dumps(row, indent=2), encoding='utf-8')
    def reader(pipe, name):
        try:
            with (out / name).open('x', encoding='utf-8', newline='') as stream:
                for line in pipe:
                    stream.write(redact(line)); stream.flush()
        except BaseException as error:
            reader_errors.append({'name': name, 'error': str(error)})
        finally:
            pipe.close()
    try:
        monitor = WindowsCounters()
        initial_sample = monitor.sample()
        min_free = initial_sample['free_physical_bytes']; samples = 1
        environment = os.environ.copy()
        environment['PYTHONUTF8'] = '1'; environment['PYTHONIOENCODING'] = 'utf-8'
        process = subprocess.Popen(command, cwd=cwd, stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding='utf-8', errors='replace',
            env=environment, creationflags=subprocess.CREATE_NEW_PROCESS_GROUP)
        for pipe, name in [(process.stdout, 'stdout.txt'), (process.stderr, 'stderr.txt')]:
            thread = threading.Thread(target=reader, args=(pipe, name), daemon=True)
            thread.start(); threads.append(thread)
        monitor.admit(process.pid, os.getpid(), root=True)
        if monitor.root_birth is None:
            raise RuntimeError('could not identify own root process; sampling not verified')
        next_sample = time.monotonic()
        with (out / 'resource-samples.jsonl').open('x', encoding='utf-8') as stream:
            stream.write(json.dumps({**initial_sample, 'phase': 'before-command'}) + '\n'); stream.flush()
            while True:
                sample = monitor.sample(); samples += 1
                value = sample['free_physical_bytes']
                min_free = value if min_free is None else min(min_free, value)
                max_sum_ws = max(max_sum_ws, sample['own_sum_working_set_bytes'])
                max_sum_private = max(max_sum_private, sample['own_sum_private_bytes'])
                stream.write(json.dumps(sample) + '\n'); stream.flush()
                if process.poll() is not None:
                    break
                next_sample += 1.0
                time.sleep(max(0.0, next_sample - time.monotonic()))
        code = process.wait()
    except BaseException as error:
        interrupted = True; fail('runner-exception', traceback.format_exc())
        if process is not None and process.poll() is None:
            try:
                process.send_signal(signal.CTRL_BREAK_EVENT)
                process.wait(timeout=10)
            except BaseException:
                # Only captured owned handles; root Popen terminate is own process too.
                if monitor:
                    monitor.terminate_observed_children()
                if process.poll() is None:
                    process.terminate()
                try:
                    process.wait(timeout=10)
                except BaseException as cleanup_error:
                    fail('own-process-cleanup', cleanup_error)
        if process is not None:
            code = process.poll()
        if monitor:
            monitor.terminate_observed_children()
    finally:
        for thread in threads:
            thread.join(timeout=10)
        if any(t.is_alive() for t in threads):
            fail('stdout-stderr-drain', 'reader still open; an owned child may retain a pipe')
            if monitor:
                monitor.terminate_observed_children()
            for thread in threads:
                thread.join(timeout=2)
        for row in reader_errors:
            fail('UTF8-log-reader', row)
        if monitor and monitor.failures:
            fail('sampling-coverage', 'Some own memory counters could not be read; see resource-query-errors.json')
            (out / 'resource-query-errors.json').write_text(json.dumps(monitor.failures, indent=2), encoding='utf-8')
        try:
            after = source_snapshot(repo)
        except BaseException as error:
            after = None; fail('end-source-snapshot', error)
        same_source = bool(after and after['head'] == before['head'] and after['tracked_diff_sha256'] == before['tracked_diff_sha256'] and after['untracked_source_sha256'] == before['untracked_source_sha256'])
        if not same_source:
            fail('source-changed-during-run', 'Source HEAD/diff/untracked-code hash changed; preserve actual child exit separately')
        wrapper_code = code if code not in (None, 0) else 1 if errors or interrupted else 0
        result = {'start_utc': start, 'end_utc': utc(), 'command': command,
            'cwd': str(cwd), 'source_repo': str(repo), 'identity': identity,
            'python_version': sys.version.split()[0], 'root_pid': process.pid if process else None,
            'source_before': before, 'source_after': after,
            'source_unchanged': bool(after and after['head'] == before['head'] and
                after['tracked_diff_sha256'] == before['tracked_diff_sha256'] and
                after['untracked_source_sha256'] == before['untracked_source_sha256']),
            'subprocess_exit_code': code, 'wrapper_exit_code': wrapper_code, 'runner_errors': errors,
            'log_encoding': 'UTF8; invalid child bytes replaced; Bearer values redacted',
            'sample_interval_seconds': 1.0, 'sample_count': samples,
            'system_min_free_physical_bytes_sampled': min_free,
            'own_tree_max_sum_working_set_bytes_sampled': max_sum_ws,
            'own_tree_max_sum_private_bytes_sampled': max_sum_private,
            'own_process_peaks_sampled': monitor.summary() if monitor else [],
            'unidentified_candidate_pids': list(monitor.rejected_pids.values()) if monitor else [],
            'complete': code is not None and not interrupted and not errors,
            'peak_boundary': 'Discrete1s samples, NOT continuous peaks. Short-lived/unobserved processes may be missed. No heap/credentials read. Memory sums are simultaneous samples, not sums of independent per-process maxima.'}
        if monitor:
            monitor.close()
        (out / 'status.json').write_text(json.dumps(result, indent=2), encoding='utf-8')
        print(json.dumps({'subprocess_exit_code': code, 'complete': result['complete'], 'output': str(out)}), flush=True)
    # Child status is never hidden by cleanup/status shell commands. Wrapper failure is separate.
    return code if code not in (None, 0) else 1 if errors or interrupted else 0


if __name__ == '__main__':
    raise SystemExit(main())
