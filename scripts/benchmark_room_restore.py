"""Measure one isolated NPC-on room's cold replay; this is not UI acceptance.

Run this same script with --source-root pointing at each pinned checkout. Each
output directory must be new. No existing archive, credential or result is read
or modified; each version creates and replays its own synthetic archive.
"""
import argparse
from dataclasses import asdict
from datetime import date
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from time import perf_counter


def record_digest(room):
    """Compare complete rows/bills, not only rounded totals or sampled actors."""
    digest = hashlib.sha256()
    def add(record):
        digest.update(json.dumps(record, ensure_ascii=False, sort_keys=True,
                                 default=str, separators=(',', ':')).encode())
    add(room.commands)
    add(room.market.events)
    add(room.physical.resources('gen_hydro_001'))
    add(room.physical.generator_state)
    add(room.physical.production_state)
    add(room.physical.batteries)
    for row in room.physical.rows:
        add(row)
    for row in room.interval_ledger:
        add(row)
    for actor in sorted(room.settlements):
        for bill in room.settlements[actor]:
            add([actor, asdict(bill)])
    for actor in sorted(room.settlement_adjustments):
        for adjustment in room.settlement_adjustments[actor]:
            add([actor, adjustment])
    for row in room.monthly_adjustment_ledger:
        add(row)
    add(room.clock_cursor())
    add(room.finalized_months)
    return digest.hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source-root', type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument('--output-dir', type=Path, required=True)
    parser.add_argument('--physical-days', type=int, choices=range(3, 32), default=5)
    args = parser.parse_args()
    source = args.source_root.resolve()
    args.output_dir.mkdir(parents=True, exist_ok=False)
    sys.path.insert(0, str(source))
    from arena.config import load_rules_for_date
    from arena.management import Management
    from arena.room import TrainingRoom, token_hash
    from arena.server import load_room, save_room
    from arena.engine_version import ENGINE_FINGERPRINT

    started = perf_counter()
    day = date(2026, 10, 1)
    room = TrainingRoom(load_rules_for_date(day), day, 73,
                        token_hash('synthetic-host'), token_hash('synthetic-invite'),
                        horizon_days=args.physical_days - 2,
                        physical_options={'npc_enabled': True})
    room.assign_seat('gen_hydro_001', 'Synthetic seller', token_hash('synthetic-seller'), 'delayed')
    room.assign_seat('load_cement_002', 'Synthetic consumer', token_hash('synthetic-consumer'), 'delayed')
    room.start()
    room.submit('gen_hydro_001', 'sell', date(2026, 10, 3), 12, .18, .001)
    room.submit('load_cement_002', 'buy', date(2026, 10, 3), 12, .2, .001)
    while not room.finished:
        room.advance_day()
        save_room('benchmark001', room, directory=args.output_dir)
    build_seconds = perf_counter() - started
    expected = record_digest(room)
    del room
    started = perf_counter()
    restored = load_room('benchmark001', directory=args.output_dir,
                         management=Management(args.output_dir / 'management.json'))
    replay_seconds = perf_counter() - started
    actual = record_digest(restored)
    if actual != expected:
        raise AssertionError('cold replay differs from the complete live records')
    report = {'source_commit': subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=source, text=True).strip(),
              'engine_fingerprint': ENGINE_FINGERPRINT,
              'physical_days': restored.physical.step // 96, 'subjects': len(restored.roster),
              'npc': restored.npc_enabled, 'commands': len(restored.commands),
              'trades': len(restored.market.trades), 'build_seconds': build_seconds,
              'replay_seconds': replay_seconds, 'digest': actual,
              'equal_to_live': True, 'clock_paused': not restored.clock.running,
              'ui_acceptance': False}
    (args.output_dir / 'result.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
    print(json.dumps(report), flush=True)


if __name__ == '__main__':
    main()
