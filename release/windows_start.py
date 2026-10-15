"""Interactive Windows entry point; only private application files are changed."""
import argparse
from datetime import datetime
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser
import zipfile

# Embedded Python ignores PYTHONIOENCODING; redirected Windows streams may
# otherwise use an ANSI code page that cannot encode Chinese diagnostics.
for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, 'reconfigure'):
        _stream.reconfigure(encoding='utf-8', errors='backslashreplace')

ROOT = Path(__file__).resolve().parents[1]
PINS = {'numpy': '2.2.4', 'scipy': '1.15.3'}


def verify_package():
    manifest = json.loads((ROOT / 'RELEASE-MANIFEST.json').read_text(encoding='utf-8'))
    for name, digest in manifest['files'].items():
        path = ROOT / name
        if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise RuntimeError('候选包校验失败：' + name)
    return manifest


def private_addresses():
    nets = [ipaddress.ip_network(n) for n in ('10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16')]
    values = socket.gethostbyname_ex(socket.gethostname())[2]
    return sorted({a for a in values if any(ipaddress.ip_address(a) in n for n in nets)})


def save_json(path, value):
    temp = path.with_suffix('.tmp')
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding='utf-8')
    temp.replace(path)


def backup(data, base):
    # Same OS-level lock as the real server. Refuse snapshots while it is running.
    from arena.state_lock import StateDirectoryLock
    with StateDirectoryLock(data):
        target = base / 'backups' / (datetime.now().strftime('%Y%m%d-%H%M%S-%f') + '.zip')
        target.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(target, 'x', zipfile.ZIP_DEFLATED) as z:
            for path in sorted(data.rglob('*')):
                if path.is_symlink():
                    raise RuntimeError('数据目录含符号链接，请先人工核查，未完成备份')
                if path.is_file() and path.name != 'server.lock':
                    z.write(path, 'data/' + path.relative_to(data).as_posix())
            z.write(ROOT / 'RELEASE-MANIFEST.json', 'requested-candidate-manifest.json')
            previous_manifest = base / 'last-manifest.json'
            if previous_manifest.exists():
                z.write(previous_manifest, 'last-running-manifest.json')
            runtime = base / 'last-runtime.json'
            if runtime.exists():
                z.write(runtime, 'last-runtime.json')
        with zipfile.ZipFile(target) as z:
            if z.testzip():
                raise RuntimeError('备份校验失败；原数据没有改动')
        print('私有备份已保存：', target)
        print('其中包含账号与训练数据，请勿上传公共仓库或群聊。')
        return target


def ensure_runtime(base):
    portable = ROOT / 'runtime' / 'python' / 'python.exe'
    if portable.exists() and Path(sys.executable).resolve() == portable.resolve():
        return None
    raise RuntimeError('请使用免安装包根目录的 Start.cmd 启动，不要使用系统 Python。')


def choose_host(config, configured, data):
    accounts = json.loads((data / 'management.json').read_text(encoding='utf-8')).get('accounts') if (data / 'management.json').exists() else {}
    if not accounts:
        print('首次使用：仅本机开放，请在打开的页面创建管理员。完成后按 Ctrl+C 停止，再双击启动即可设置局域网。')
        return '127.0.0.1'
    addresses = private_addresses()
    if configured and config.get('host') in ['127.0.0.1', *addresses]:
        return config['host']
    print('选择访问范围：\n  0：仅本机')
    for i, address in enumerate(addresses, 1):
        print(f'  {i}：局域网 {address}（也可能是虚拟网卡，请选择同事可达的地址）')
    print('局域网模式使用 HTTP，仅适用于你信任的内网；不会自动修改防火墙。')
    answer = input('输入序号（直接回车为仅本机）：').strip() or '0'
    if not answer.isdigit() or not 0 <= int(answer) <= len(addresses):
        raise RuntimeError('选择无效，请重新启动')
    return ['127.0.0.1', *addresses][int(answer)]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--configure', action='store_true')
    parser.add_argument('--backup', action='store_true')
    parser.add_argument('--diagnose', action='store_true', help='Read-only current-room compatibility diagnosis')
    parser.add_argument('--no-browser', action='store_true', help='Start normally without opening a browser')
    args = parser.parse_args()
    if os.name != 'nt' or sys.version_info[:2] != (3, 13):
        raise RuntimeError('此双击入口需要 Windows 64位 Python 3.13；Linux请用 run_internal.py')
    if sys.maxsize <= 2**32:
        raise RuntimeError('需要64位 Python 3.13')
    manifest = verify_package()
    sys.path.insert(0, str(ROOT))
    base = Path(os.environ['LOCALAPPDATA']) / 'tradeArena'
    if args.diagnose:
        from release.diagnose_room import inspect_room
        print(json.dumps(inspect_room(base / 'data'), ensure_ascii=False, indent=2))
        return
    base.mkdir(parents=True, exist_ok=True)
    data = base / 'data'
    from arena.state_lock import StateDirectoryLock
    # Release the lock before exec: Windows keeps the parent alive during exec.
    if not args.backup:
        with StateDirectoryLock(base / 'launcher-lock'):
            runtime = ensure_runtime(base)
        if runtime is not None:
            os.execv(str(runtime), [str(runtime), str(Path(__file__).resolve()), *sys.argv[1:]])
    # Serializes launchers separately from the server's data lock.
    with StateDirectoryLock(base / 'launcher-lock'):
        if args.backup:
            backup(data, base)
            return
        subprocess.run([sys.executable, str(ROOT / 'release/run_internal.py'), '--check'], check=True)
        prior_path = base / 'last-runtime.json'
        prior = json.loads(prior_path.read_text(encoding='utf-8')) if prior_path.exists() else None
        version = sys.version.split()[0]
        if prior and prior.get('python') != version and (data / 'management.json').exists():
            raise RuntimeError('已有训练数据的 Python 版本为 ' + prior['python'] + '，请保留该运行时，勿直接跨版本重放。')
        # Inspect metadata before touching launcher receipts or restoring a room.
        # This does not import server.py, replay commands, or migrate account data.
        if (data / 'management.json').exists():
            from release.diagnose_room import inspect_room
            diagnostic = inspect_room(data)
            category = diagnostic['category']
            if category == 'engine_mismatch':
                raise RuntimeError(
                    '已有房间与当前引擎版本不兼容，旧账号和房间保存在 ' + str(data) +
                    '，不随安装包删除。原数据未修改。请用原版本打开旧房间；如只需重新试用，'
                    '停止服务后将 data 文件夹改名留存，再重新启动并创建管理员。'
                    '可运行 Start.cmd --diagnose 查看不含账号凭据的兼容性诊断。')
            if category not in {'no_current_room', 'metadata_compatible_replay_not_checked',
                                'legacy_empty_room_requires_review'}:
                raise RuntimeError('已有房间元数据检查失败（' + category +
                    '），原数据未修改。请先保留 ' + str(data) +
                    '，运行 Start.cmd --diagnose 检查；不要删除或改写存档。')
        config_path = base / 'launcher.json'
        config = json.loads(config_path.read_text(encoding='utf-8')) if config_path.exists() else {}
        host = choose_host(config, config_path.exists() and not args.configure, data)
        port = 8765
        with socket.socket() as probe:
            try:
                probe.bind((host, port))
            except OSError as error:
                raise RuntimeError('8765端口已占用或该IP不可用。请检查已有服务；不会杀掉其他程序。') from error
        with StateDirectoryLock(data):
            pass
        if prior and prior.get('commit') != manifest['source_commit']:
            backup(data, base)
        if (data / 'management.json').exists():
            save_json(config_path, {'host': host})
        save_json(prior_path, {'python': version, 'dependencies': PINS, 'commit': manifest['source_commit']})
        save_json(base / 'last-manifest.json', manifest)
        url = f'http://{host}:{port}/login'
        print('\n访问地址：' + url + '\n数据目录：' + str(data), flush=True)
        print('保持这个窗口运行；停止时按 Ctrl+C。电脑休眠或关机后，其他人将无法访问。', flush=True)
        def open_when_ready():
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            for _ in range(60):
                try:
                    with opener.open(url, timeout=1) as response:
                        if response.status == 200:
                            webbrowser.open(url)
                            return
                except OSError:
                    time.sleep(.5)
        if not args.no_browser:
            threading.Thread(target=open_when_ready, daemon=True).start()
        sys.argv = ['arena.server', '--host', host, '--port', str(port), '--home', 'room', '--data-dir', str(data)]
        from arena.server import main as server_main
        server_main()


if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        print('\n已停止。')
    except Exception as error:
        print('\n启动未完成：' + str(error), file=sys.stderr)
        sys.exit(1)
