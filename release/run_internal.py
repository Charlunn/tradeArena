"""Explicit, foreground launcher. Never installs packages or changes firewall settings."""
import argparse
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--check', action='store_true', help='Verify package/runtime without starting a service')
    parser.add_argument('--host', default='127.0.0.1')
    parser.add_argument('--port', type=int, default=8765)
    parser.add_argument('--data-dir', type=Path)
    args = parser.parse_args()
    manifest_path = ROOT / 'RELEASE-MANIFEST.json'
    if not manifest_path.is_file():
        raise SystemExit('Run this from the extracted candidate, which must include RELEASE-MANIFEST.json.')
    manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
    for name, expected in manifest['files'].items():
        path = ROOT / name
        if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != expected:
            raise SystemExit('Candidate integrity check failed: ' + name)
    if sys.version_info[:2] != (3, 13):
        raise SystemExit('This candidate requires Python 3.13. Use the same exact runtime when restoring an existing room.')
    versions = {}
    for package in ('numpy', 'scipy'):
        try:
            versions[package] = importlib.metadata.version(package)
        except importlib.metadata.PackageNotFoundError:
            raise SystemExit('Missing ' + package + '. Install release/requirements.lock.txt in an isolated venv.')
    expected_versions = dict(line.split('==') for line in (ROOT / 'release' / 'requirements.lock.txt').read_text().splitlines() if line and not line.startswith('#'))
    if versions != expected_versions:
        raise SystemExit('Runtime versions do not match the candidate: ' + json.dumps(versions))
    sys.path.insert(0, str(ROOT))
    from arena.engine_version import ENGINE_FINGERPRINT
    from scipy.optimize import linprog
    result = linprog([1.0], bounds=[(1.0, 2.0)], method='highs')
    if not result.success or abs(result.fun - 1) > 1e-9:
        raise SystemExit('Physical solver preflight failed.')
    print(json.dumps({'version': manifest['version'], 'commit': manifest['source_commit'], 'python': sys.version.split()[0], 'dependencies': versions, 'engine': ENGINE_FINGERPRINT, 'integrity': 'verified', 'solver': 'ready'}, indent=2), flush=True)
    if args.check:
        return
    if args.data_dir is None:
        raise SystemExit('Choose an explicit --data-dir outside the extracted release directory.')
    data = args.data_dir.expanduser().resolve()
    if data == ROOT or ROOT in data.parents:
        raise SystemExit('Keep mutable training data outside the release directory.')
    if not 1 <= args.port <= 65535:
        raise SystemExit('Invalid port.')
    os.chdir(ROOT)
    os.execv(sys.executable, [sys.executable, str(ROOT / 'release/server_entry.py'), '--host', args.host, '--port', str(args.port), '--home', 'room', '--data-dir', str(data)])

if __name__ == '__main__':
    main()
