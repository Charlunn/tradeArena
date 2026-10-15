"""Build an allowlisted, data-free candidate from a clean committed checkout."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

ROOT = Path(__file__).resolve().parents[1]

def git(*args):
    return subprocess.check_output(['git', '-C', str(ROOT), *args])

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--version', default='0.1.0-rc.1')
    args = parser.parse_args()
    if git('status', '--porcelain').strip():
        raise SystemExit('Checkout must be clean and committed before packaging.')
    if args.output.exists():
        raise SystemExit('Output already exists; retain the previous candidate.')
    allowed_roots = {'arena', 'worldpilot', 'config', 'static', 'release'}
    allowed_files = {'README.md', 'WORLD_PILOT.md', 'requirements-world.txt', 'Start.cmd', 'Configure.cmd', 'Backup.cmd'}
    files = {}
    for raw in git('ls-files', '-z').split(b'\0'):
        if not raw:
            continue
        name = raw.decode('utf-8')
        path = Path(name)
        if path.parts[0] not in allowed_roots and name not in allowed_files:
            continue
        if path.suffix.lower() not in {'.py', '.json', '.js', '.css', '.html', '.svg', '.png', '.ico', '.txt', '.md', '.cmd'}:
            raise SystemExit('Unexpected release file type: ' + name)
        if (ROOT / path).is_symlink():
            raise SystemExit('Symlinks are not accepted in the candidate: ' + name)
        files[name] = git('show', 'HEAD:' + name)
    manifest = {
        'format': 1, 'version': args.version, 'channel': 'internal-candidate',
        'source_commit': git('rev-parse', 'HEAD').decode().strip(),
        'files': {name: hashlib.sha256(data).hexdigest() for name, data in sorted(files.items())},
        'excludes': ['accounts', 'sessions', 'training data', 'private reference originals', 'test evidence'],
    }
    files['RELEASE-MANIFEST.json'] = (json.dumps(manifest, ensure_ascii=False, indent=2) + '\n').encode()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(args.output, 'x', compression=ZIP_DEFLATED) as archive:
        for name, data in sorted(files.items()):
            info = ZipInfo('tradeArena/' + name, date_time=(2026, 1, 1, 0, 0, 0))
            info.compress_type = ZIP_DEFLATED
            info.external_attr = 0o100644 << 16
            archive.writestr(info, data)
    digest = hashlib.sha256(args.output.read_bytes()).hexdigest()
    args.output.with_suffix(args.output.suffix + '.sha256').write_text(digest + '  ' + args.output.name + '\n')
    print(json.dumps({'archive': str(args.output), 'sha256': digest, 'commit': manifest['source_commit'], 'files': len(files)}, indent=2))

if __name__ == '__main__':
    main()
