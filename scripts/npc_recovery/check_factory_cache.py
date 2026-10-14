"""Measure an isolated opt-in cache from the verified synthetic monthly archive.

Build replays the immutable source once, then writes a derived cache for a copy
whose only changed option enables completed-room caching. Cached mode requires
that exact cache and runs in a separate process. Neither mode alters the source.
"""
import argparse
import json
from pathlib import Path
import resource
import time
from hashlib import sha256
from arena.server import load_room
from arena.engine_version import ENGINE_FINGERPRINT
from arena import finished_checkpoint as cp
from check_factory_month import inventory

SOURCE = Path('output/npc-recovery/factory-plan-full-month')
TARGET = Path('output/npc-recovery/factory-plan-month-cache')
ROOM = 'factorymonth'


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('mode', choices=('build', 'cached'))
    parser.add_argument('--source',type=Path,default=SOURCE)
    parser.add_argument('--target',type=Path,default=TARGET)
    parser.add_argument('--room-id',default=ROOM)
    parser.add_argument('--expected',default='replay-result.json')
    args=parser.parse_args(); mode=args.mode
    source_dir,target_dir,room_id=args.source,args.target,args.room_id
    expected = json.loads((source_dir / args.expected).read_text())
    assert expected['engine_fingerprint'] == ENGINE_FINGERPRINT
    source = source_dir / (room_id + '.json')
    before = sha256(source.read_bytes()).hexdigest()
    assert before == expected['archive_sha256']
    target = target_dir / source.name
    started = time.monotonic()
    if mode == 'build':
        if target.exists():
            raise RuntimeError('existing cache experiment retained; inspect before retry')
        room = load_room(room_id, directory=source_dir)
        assert room.finished
        for key, value in inventory(room).items():
            assert value == expected[key], key
        replay_seconds = time.monotonic() - started
        target_dir.mkdir(parents=True, exist_ok=True)
        payload = json.loads(source.read_bytes())
        payload['physical_options']['finished_checkpoint'] = True
        target.write_text(json.dumps(payload, ensure_ascii=False))
        cache_started = time.monotonic()
        cp.write_finished(room, target)
        cache_seconds = time.monotonic() - cache_started
        result = {'status': 'cache_built_from_verified_replay',
                  'replay_seconds': replay_seconds, 'cache_build_seconds': cache_seconds}
    else:
        assert target.exists()
        cache = cp.cache_path(target_dir, room_id, cp.archive_digest(target))
        assert cache.exists(), 'cache not ready'
        # Record actual cache use; a silent fallback cannot be counted as a hit.
        original = cp.read_finished
        calls = []
        def observed(*args, **kwargs):
            restored = original(*args, **kwargs)
            calls.append(True)
            return restored
        cp.read_finished = observed
        room = load_room(room_id, directory=target_dir)
        load_seconds = time.monotonic() - started
        assert calls == [True], 'did not successfully use cache'
        assert room.finished
        for key, value in inventory(room).items():
            assert value == expected[key], key
        result = {'status': 'new_process_cached_inventory_passed',
                  'cache_load_seconds': load_seconds,
                  'load_and_inventory_seconds': time.monotonic() - started}
    assert sha256(source.read_bytes()).hexdigest() == before
    cache = cp.cache_path(target_dir, room_id, cp.archive_digest(target))
    result.update(engine_fingerprint=ENGINE_FINGERPRINT, source_archive_sha256=before,
                  cache_archive_sha256=cp.archive_digest(target), cache_bytes=cache.stat().st_size,
                  peak_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                  scope='synthetic completed room; no browser or concurrent-load acceptance')
    (target_dir / (mode + '-result.json')).write_text(json.dumps(result, indent=2)+'\n')
    print(json.dumps(result), flush=True)


if __name__ == '__main__':
    main()
