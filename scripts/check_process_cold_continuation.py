"""Fresh-interpreter full-roster continuation against an uninterrupted control.

Synthetic inputs only. Does not change the default engine or claim disk-cold
performance, HTTP readiness, Windows acceptance or month-end finality.
"""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts import check_full_market as full
f = full.joint.fixture


def read(path):
    return json.loads(path.read_text())


def worker(mode, output, scenario):
    roomdir = output / mode / 'rooms'
    roomdir.mkdir(parents=True, exist_ok=False)
    initial_source = f.source_manifest(ROOT)
    with f.deterministic_audit() as ids:
        load_seconds = []
        if mode == 'control':
            room = full.build_full_case(days=3, scenario=scenario)
            room.start()
        else:
            stage = output / ('checkpoint' if mode == 'resume' else 'control')
            shutil.copytree(stage / 'rooms', roomdir, dirs_exist_ok=True)
            expected = read(stage / 'state.json')
            ids[0] = read(stage / 'metadata.json')['audit_counter']
            before_ids = ids[0]
            archive = roomdir / (f.RID + '.json')
            before_bytes = archive.read_bytes()
            # Each worker is a new interpreter. Second restore verifies repeat
            # idempotency, but only the first timing is process-cold.
            for iteration in range(2):
                began = time.perf_counter()
                room = f.server.load_room(f.RID, directory=roomdir,
                    management=f.Management(output / mode / 'management.json'))
                load_seconds.append(time.perf_counter() - began)
                f.assert_equal(f.full_snapshot(room, roomdir), expected, mode + ' restore')
                assert ids[0] == before_ids, 'restore generated new audit identities'
                assert archive.read_bytes() == before_bytes, 'restore rewrote source archive'
        before_trades = len(room.market.trades)
        while not room.finished:
            if mode == 'control' and room.physical.step == 52:
                f.server.save_room(f.RID, room, directory=roomdir)
                checkpoint = output / 'checkpoint'
                checkpoint.mkdir()
                shutil.copytree(roomdir, checkpoint / 'rooms')
                f.write(checkpoint / 'state.json', f.full_snapshot(room, roomdir))
                f.write(checkpoint / 'metadata.json', {'audit_counter': ids[0]})
            room.advance_tick()
        f.check_invariants(room)
        # A completed replay has no new tick and must retain the source save
        # cadence. An extra save would legitimately compact its persisted
        # already-indexed outbox, making archives different for that reason.
        if mode != 'replay':
            f.server.save_room(f.RID, room, directory=roomdir)
        state = f.full_snapshot(room, roomdir)
        f.write(output / mode / 'state.json', state)
        f.write(output / mode / 'metadata.json', {'audit_counter': ids[0], 'pid': os.getpid(),
            'load_seconds': load_seconds, 'new_trades_after_restore': len(room.market.trades)-before_trades})
        assert initial_source == f.source_manifest(ROOT)
        assert state['points'] == 288 and state['trades'] > 0
        if mode == 'resume':
            assert len(room.market.trades) > before_trades, 'no subsequent trading tested'


def compare(output):
    expected = read(output / 'control/state.json')
    rows = {}
    for mode in ('control', 'resume', 'replay'):
        f.assert_equal(read(output / mode / 'state.json'), expected, mode + ' final')
        rows[mode] = read(output / mode / 'metadata.json')
    assert len({r['pid'] for r in rows.values()}) == 3
    assert len({r['audit_counter'] for r in rows.values()}) == 1
    # Archive comparison excludes nothing: identities, command sequence and
    # stored configuration must agree, not just the economic digest.
    archives = [read(output / mode / 'rooms' / (f.RID+'.json')) for mode in rows]
    assert archives[0] == archives[1] == archives[2], 'full archives differ'
    return {'status': 'passed', 'roster': 1350, 'checkpoint_point': 52,
        'final': expected, 'workers': rows,
        'full_archive_equal': True, 'source': f.source_manifest(ROOT),
        'scope': 'Three days, fresh interpreters; first restore timings are observations, not a speedup benchmark. No OS cache purge, HTTP or month-end acceptance.'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--scenario', choices=('normal', 'cloudy', 'outage'), default='normal')
    parser.add_argument('--worker', choices=('control', 'resume', 'replay'))
    args = parser.parse_args()
    if args.worker:
        worker(args.worker, args.output, args.scenario)
        return
    args.output.mkdir(parents=True, exist_ok=False)
    for mode in ('control', 'resume', 'replay'):
        with (args.output / (mode+'.log')).open('w') as log:
            subprocess.run([sys.executable, str(Path(__file__).resolve()), '--output',
                str(args.output.resolve()), '--scenario', args.scenario, '--worker', mode],
                check=True, stdout=log, stderr=subprocess.STDOUT)
    result = compare(args.output)
    f.write(args.output / 'result.json', result)
    print(json.dumps(result))


if __name__ == '__main__':
    main()
