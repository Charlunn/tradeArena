"""Build an offline Windows x64 ZIP from committed source and hash-pinned vendors."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import urllib.request
import zipfile

ROOT = Path(__file__).resolve().parents[1]

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def extract(archive, destination):
    with zipfile.ZipFile(archive) as z:
        for name in z.namelist():
            p = Path(name)
            if p.is_absolute() or '..' in p.parts or ':' in name or '\\' in name:
                raise RuntimeError('Unsafe archive member: ' + name)
        z.extractall(destination)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--output', type=Path, required=True)
    ap.add_argument('--vendor-dir', type=Path, required=True)
    ap.add_argument('--version', default='0.1.0-rc.3')
    args = ap.parse_args()
    if args.output.exists():
        raise SystemExit('Retain existing output; choose a new path.')
    vendors = json.loads((ROOT / 'release/vendor-sources.json').read_text())
    args.vendor_dir.mkdir(parents=True, exist_ok=True)
    for v in vendors:
        dest = args.vendor_dir / v['file']
        if not dest.exists():
            print('Downloading official vendor:', v['file'], flush=True)
            with urllib.request.urlopen(v['source'], timeout=120) as response:
                dest.write_bytes(response.read())
        if dest.stat().st_size != v['bytes'] or sha(dest) != v['sha256']:
            raise SystemExit('Vendor digest mismatch: ' + v['file'])
    with tempfile.TemporaryDirectory(prefix='arena-portable-') as td:
        stage = Path(td)
        source_zip = stage / 'source.zip'
        subprocess.run([sys.executable, str(ROOT/'scripts/build_internal_release.py'), '--output', str(source_zip), '--version', args.version], check=True)
        extract(source_zip, stage)
        package = stage / 'tradeArena'
        runtime = package / 'runtime/python'
        for v in vendors:
            extract(args.vendor_dir/v['file'], runtime if v['file'].endswith('.zip') else runtime/'Lib/site-packages')
        (runtime/'python313._pth').write_text('python313.zip\n.\n../..\nLib/site-packages\nimport site\n', encoding='ascii')
        manifest_path = package/'RELEASE-MANIFEST.json'
        manifest = json.loads(manifest_path.read_text())
        manifest['platform'] = 'windows-x86_64-portable'
        manifest['runtime'] = {'python':'3.13.5','numpy':'2.2.4','scipy':'1.15.3'}
        manifest['vendor_sources'] = vendors
        manifest['files'] = {p.relative_to(package).as_posix(): sha(p) for p in sorted(package.rglob('*')) if p.is_file() and p!=manifest_path}
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(args.output, 'x', compression=zipfile.ZIP_DEFLATED) as z:
            for p in sorted(package.rglob('*')):
                if not p.is_file():continue
                entry=zipfile.ZipInfo('tradeArena/'+p.relative_to(package).as_posix(),date_time=(2026,1,1,0,0,0))
                entry.compress_type=zipfile.ZIP_DEFLATED
                entry.external_attr=0o100644<<16
                z.writestr(entry,p.read_bytes())
        digest=sha(args.output)
        args.output.with_suffix('.zip.sha256').write_text(digest+'  '+args.output.name+'\n',encoding='ascii')
        print(json.dumps({'archive':str(args.output),'bytes':args.output.stat().st_size,'sha256':digest,'commit':manifest['source_commit'],'files':len(manifest['files'])+1},indent=2))

if __name__=='__main__':main()
