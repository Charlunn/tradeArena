"""Exercise the extracted package entry, authenticated room views and restart.

Only throwaway accounts/data are created. Never prints bearer tokens.
This is HTTP lifecycle evidence, not a browser usability acceptance.
"""
import argparse
import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--root', type=Path, required=True)
    parser.add_argument('--launcher', action='store_true')
    parser.add_argument('--world-create', action='store_true')
    parser.add_argument('--legacy-first', action='store_true', help='Seed rc.3-style saved data before fixed-entry restart')
    args = parser.parse_args()
    root = args.root.resolve()
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with tempfile.TemporaryDirectory(prefix='arena 生命周期 ') as temp:
        work = Path(temp)
        env = dict(os.environ, LOCALAPPDATA=str(work / 'profile'))
        if args.launcher:
            port = 8765
            command = [sys.executable, str(root / 'release/windows_start.py'), '--no-browser']
        else:
            with socket.socket() as s:
                s.bind(('127.0.0.1', 0))
                port = s.getsockname()[1]
            command = [sys.executable, str(root / 'release/server_entry.py'), '--host', '127.0.0.1', '--port', str(port), '--home', 'room', '--data-dir', str(work / 'data')]
        base = 'http://127.0.0.1:' + str(port)
        token = None
        def request(path, body=None, expected=200):
            headers = {'Content-Type': 'application/json'}
            if token:
                headers['Authorization'] = 'Bearer ' + token
            req = urllib.request.Request(base+path, data=json.dumps(body).encode() if body is not None else None, headers=headers)
            try:
                response = opener.open(req, timeout=120)
            except urllib.error.HTTPError as error:
                response = error
            with response:
                content = response.read()
                if response.status != expected:
                    raise AssertionError(f'{path}: expected {expected}, got {response.status}')
                return json.loads(content) if 'application/json' in response.headers.get('Content-Type', '') else content
        password = secrets.token_urlsafe(24)
        room_id = None
        seat_id = None
        old_entry = work / 'rc3-entry.py'
        old_entry.write_text('import sys, runpy\nsys.path.insert(0, ' + repr(str(root)) + ')\nrunpy.run_module("arena.server", run_name="__main__")\n', encoding='utf-8')
        for cycle in range(2):
            log = work / f'server-{cycle}.log'
            with log.open('wb') as output:
                launch_command = list(command)
                if args.legacy_first and cycle == 0:
                    assert not args.launcher
                    launch_command[1] = str(old_entry)
                process = subprocess.Popen(launch_command, stdin=subprocess.PIPE, stdout=output, stderr=output, env=env, cwd=work)
                process.stdin.write(b'0\n'); process.stdin.flush()
                try:
                    for _ in range(120):
                        if process.poll() is not None:
                            raise AssertionError('Server exited: '+log.read_text(encoding='utf-8', errors='replace'))
                        try:
                            request('/login'); break
                        except (OSError, urllib.error.URLError):
                            time.sleep(.25)
                    else:
                        raise AssertionError('Server startup timeout')
                    if cycle == 0:
                        assert request('/api/manage/bootstrap')['required'] is True
                        token = request('/api/manage/bootstrap', {'username':'package_admin', 'password':password, 'name':'Package synthetic admin'}, 201)['token']
                        assert request('/api/manage/overview')['room'] is None
                        if args.world_create:
                            created = request('/api/world/rooms?view=organizer', {'delivery_day':'2026-10-14', 'training_end_day':'2026-10-14', 'seed':4201, 'scripted_opponent':False}, 201)
                            room_id = created['room']['id']
                        else:
                            room_id = request('/api/manage/room', {'start_day':'2026-10-12', 'training_end_day':'2026-10-14', 'seed':4201, 'physical_options':{'npc_enabled':False}}, 201)['room']['id']
                        if args.legacy_first:
                            print('PASS legacy rc.3 entry created saved room; switching to repaired entry', flush=True)
                            continue
                    else:
                        assert request('/api/manage/bootstrap')['required'] is False
                        token = request('/api/manage/login', {'username':'package_admin', 'password':password})['token']
                    # Lazy restore is a legitimate 202; never retry room creation.
                    for _ in range(120):
                        try:
                            overview = request('/api/manage/overview')
                            break
                        except AssertionError as error:
                            if 'got 202' not in str(error): raise
                            time.sleep(.25)
                    else:
                        raise AssertionError('Room restore timeout')
                    assert overview['room']['id'] == room_id
                    if not overview['room']['started']:
                        seat_id = next(s['id'] for s in overview['seats'] if s['available'] and s['kind']=='generator' and len(s.get('unit_ids', [s['id']])) == 1)
                        request('/api/manage/member', {'username':'package_member', 'password':password, 'name':'Package synthetic member'}, 201)
                        request('/api/manage/assign', {'username':'package_member', 'seat_id':seat_id})
                        request('/api/manage/start', {'room_id':room_id})
                        overview = request('/api/manage/overview')
                        assert overview['room']['clock']['mode'] == 'timed'
                        assert overview['room']['clock']['phase'] == 'preparation'
                        management_token = token
                        token = overview['room_session']['token']
                        try:
                            request(f'/api/rooms/{room_id}/clock-pause', {})
                        finally:
                            token = management_token
                        overview = request('/api/manage/overview')
                    assert overview['room']['started'] is True
                    assert overview['room']['current_point'] == 36
                    assert overview['room']['clock']['phase'] == 'preparation'
                    assert overview['room']['clock']['running'] is False
                    display=request('/api/display?room_id='+room_id)
                    assert display['committed_step']==36
                    assert sum(v is not None for d in display['days'] for v in d['realtime'])==36
                    # Current package-created rooms publish exactly today's DA.
                    assert sum(v is not None for d in display['days'] for v in d['day_ahead'])==96
                    assert not {'seed','actors','own','orders','organizer'}.intersection(display)
                    request('/display')
                    request('/static/display.js')
                    for view in ('organizer', 'public', 'trade'):
                        result = request(f'/api/world/rooms/{room_id}?view={view}')
                        assert result.get('room') is not None
                    for page in ('/manage','/manage/world','/world','/room','/static/world.js','/static/manage.js','/static/room.js'):
                        assert request(page)
                    token = request('/api/manage/login', {'username':'package_member', 'password':password})['token']
                    member = request('/api/manage/overview')
                    assert member['room']['id'] == room_id and member['seat']['id'] == seat_id
                    request(f'/api/world/rooms/{room_id}?view=enterprise')
                    request(f'/api/world/rooms/{room_id}?view=organizer', expected=403)
                    request('/api/manage/logout', {})
                    request('/api/manage/overview', expected=403)
                    token = None
                    print(f'PASS cycle={cycle}: authenticated room overview, world projections, pages, logout', flush=True)
                except Exception:
                    print(log.read_text(encoding='utf-8', errors='replace'), flush=True)
                    raise
                finally:
                    if process.poll() is None:
                        process.terminate()
                    process.wait(timeout=20)
                    process.stdin.close()
            errors = log.read_text(encoding='utf-8', errors='replace')
            if 'Traceback' in errors or 'Exception occurred' in errors:
                raise AssertionError('Server emitted an exception: '+errors)
        if args.launcher:
            backups=list((work/'profile/tradeArena/backups').glob('*.zip'))
            # Exercise the actual backup entry after all server handles close.
            backup=subprocess.run([sys.executable,str(root/'release/windows_start.py'),'--backup'],env=env,cwd=work,capture_output=True,timeout=60)
            assert backup.returncode == 0, backup.stderr.decode(errors='replace')
            assert len(list((work/'profile/tradeArena/backups').glob('*.zip'))) == len(backups)+1
            print('PASS stopped-data backup')
        print('PASS package lifecycle; all data synthetic and isolated')

if __name__ == '__main__': main()
