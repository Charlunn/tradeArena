"""One isolated 1350-subject day boundary, with phase RSS and complete replay.

Run once per pinned source checkout, sequentially, using fresh output directories.
No existing room/account/browser data is read. This is not UI or crash acceptance.
The sampler reads Linux RSS every 10 ms; ru_maxrss also captures process high water.
"""
import argparse
from collections import Counter
from contextlib import contextmanager
from dataclasses import asdict
from datetime import date
import hashlib
import json
import os
from pathlib import Path
import platform
import resource
import subprocess
import sys
from threading import Event, Thread
from time import perf_counter
from unittest.mock import patch


class MemorySample:
    def __init__(self):
        self.phase = "idle"
        self.started = perf_counter()
        self.rows = []
        self.stop = Event()
        self.thread = Thread(target=self.run, daemon=True)

    def record(self):
        values = {}
        for line in Path('/proc/self/status').read_text().splitlines():
            if line.startswith(('VmRSS:', 'VmHWM:')):
                key, number, _ = line.split()
                values[key[:-1]] = int(number) * 1024
        self.rows.append({'seconds': perf_counter()-self.started,
                          'phase': self.phase, **values})

    def run(self):
        while not self.stop.wait(.01):
            self.record()

    @contextmanager
    def during(self, name):
        previous = self.phase
        self.phase = name
        self.record()
        try:
            yield
        finally:
            self.record()
            self.phase = previous

    def summary(self):
        return {phase: {'sample_count': len(rows),
                        'entry_rss_bytes': rows[0]['VmRSS'],
                        'exit_rss_bytes': rows[-1]['VmRSS'],
                        'peak_rss_bytes': max(r['VmRSS'] for r in rows),
                        'span_seconds': rows[-1]['seconds']-rows[0]['seconds']}
                for phase in dict.fromkeys(row['phase'] for row in self.rows)
                if (rows := [r for r in self.rows if r['phase'] == phase])}


def digest_room(room):
    """Include every physical/ledger/bill point and economic event, not samples."""
    digest = hashlib.sha256()
    def add(record):
        digest.update(json.dumps(record, sort_keys=True, ensure_ascii=False,
                                 default=str, separators=(',', ':')).encode())
    add(room.commands)
    add(room.market.events)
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
    parser.add_argument('--source-root', type=Path, required=True)
    parser.add_argument('--output-dir', type=Path, required=True)
    args = parser.parse_args()
    source, output = args.source_root.resolve(), args.output_dir.resolve()
    output.mkdir(parents=True, exist_ok=False)
    sys.path.insert(0, str(source))
    from arena.config import load_rules_for_date
    from arena.management import Management
    from arena.room import TrainingRoom, token_hash
    from arena.engine_version import ENGINE_FINGERPRINT
    import arena.server as server

    day, rid = date(2026, 10, 12), 'boundary0001'
    fixture_started = perf_counter()
    room = TrainingRoom(load_rules_for_date(day), day, 73,
        token_hash('synthetic-host'), token_hash('synthetic-invite'), horizon_days=1,
        physical_options={'scenario': 'normal', 'npc_enabled': True},
        clock_options={'mode': 'manual'})
    assert len(room.roster) == 1350
    room.room_id, room.record_decisions = rid, True
    identities = [('gen_hydro_001', 'Synthetic generator'),
                  ('load_electrolytic_aluminum_003', 'Synthetic consumer'),
                  ('retailer_001', 'Synthetic retailer')]
    for seat, name in identities:
        room.assign_seat(seat, name, token_hash('synthetic-'+seat), 'delayed')
    room.start()
    delivery = room.earliest_delivery
    room.submit(identities[0][0], 'sell', delivery, 12, .18, .003)
    room.submit(identities[1][0], 'buy', delivery, 12, .2, .001)
    room.submit(identities[2][0], 'buy', delivery, 12, .2, .001)
    for _ in range(20):
        room.advance_tick()
    server.save_room(rid, room, directory=output)
    assert room.current_point == 60 and room.clock.phase == 'delivery'
    fixture_seconds = perf_counter()-fixture_started
    cursor_before = room.clock_cursor()
    # Preserve exact references to the immutable pre-request records.
    original_rows = tuple(room.physical.rows)
    original_ledger = tuple(room.interval_ledger)
    original_digest = hashlib.sha256(json.dumps([original_rows, original_ledger],
        sort_keys=True, default=str, separators=(',', ':')).encode()).hexdigest()

    sample = MemorySample()
    sample.thread.start()
    timers, payload_check = {}, {}

    def wrap(original, phase):
        def run(*values, **options):
            begin = perf_counter()
            with sample.during(phase):
                try:
                    return original(*values, **options)
                finally:
                    timers[phase] = timers.get(phase, 0.) + perf_counter()-begin
        return run

    original_dumps, original_dump, original_write = json.dumps, json.dump, Path.write_text
    original_open_day, original_settle = TrainingRoom._open_day, TrainingRoom._settle

    def settles(current, *values, **options):
        with sample.during('settle_raw_daily_bills'):
            before = perf_counter()
            result = original_settle(current, *values, **options)
            timers['settle_raw_daily_bills'] = perf_counter()-before
            payload_check['bill_count_before_pack'] = sum(len(v) for v in current.settlements.values())
            payload_check['point_rows_before_pack'] = sum(len(bill.point_rows)
                for values in current.settlements.values() for bill in values)
            return result

    def serializes(payload, *values, **options):
        # Store only the original payload reference for post-measurement checks.
        if not isinstance(payload, dict) or 'engine_fingerprint' not in payload:
            return original_dumps(payload, *values, **options)
        payload_check['payload'] = payload
        payload_check['pending_evidence'] = tuple(payload['pending_decisions'])
        return wrap(original_dumps, 'json_dumps')(payload, *values, **options)

    def streams(payload, *values, **options):
        payload_check['payload'] = payload
        payload_check['pending_evidence'] = tuple(payload['pending_decisions'])
        return wrap(original_dump, 'json_dump_stream')(payload, *values, **options)

    begin = perf_counter()
    try:
        with patch.object(server, 'ROOM_DATA', output), \
             patch.object(server, 'deepcopy', wrap(server.deepcopy, 'clone')), \
             patch.object(server, '_prepare_export_records', wrap(server._prepare_export_records, 'prepare_records')), \
             patch.object(server, 'roster_snapshot', wrap(server.roster_snapshot, 'roster_payload_copy')), \
             patch.object(TrainingRoom, '_settle', settles), \
             patch.object(TrainingRoom, '_open_day', wrap(original_open_day, 'open_next_day_40_points')), \
             patch.object(json, 'dumps', serializes), \
             patch.object(json, 'dump', streams), \
             patch.object(Path, 'write_text', wrap(original_write, 'utf8_write')), \
             patch.object(Path, 'replace', wrap(Path.replace, 'atomic_replace')), \
             patch.object(server.DecisionStore, 'append', wrap(server.DecisionStore.append, 'decision_index')):
            def advance(candidate):
                with sample.during('remaining_36_points_then_boundary'):
                    candidate.advance_day()
                    candidate.clock.reset_interval()
            with sample.during('request'):
                server._clock_candidate(room, rid, advance)
    finally:
        advance_seconds = perf_counter()-begin
        sample.stop.set()
        sample.thread.join()
    measured_high_water = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * 1024

    target = output / f'{rid}.json'
    disk_bytes = target.read_bytes()
    captured_payload = payload_check.pop('payload')
    # The index clears the original list only after archive commit. Keep a tuple
    # of its original record references, not a copy of nested evidence during RSS.
    captured_payload['pending_decisions'] = list(payload_check.pop('pending_evidence'))
    expected_bytes = json.dumps(captured_payload, ensure_ascii=False).encode()
    disk = json.loads(disk_bytes)
    assert expected_bytes == disk_bytes
    assert hashlib.sha256(json.dumps([original_rows, original_ledger],
        sort_keys=True, default=str, separators=(',', ':')).encode()).hexdigest() == original_digest
    assert list(room.physical.rows[:60]) == list(original_rows)
    assert list(room.interval_ledger[:60]) == list(original_ledger)
    live_digest = digest_room(room)
    bills = Counter(len(b.point_rows) for values in room.settlements.values() for b in values)
    assert bills == {96: 1040}
    cursor_after, trade_count = room.clock_cursor(), len(room.market.trades)
    command_count = len(room.commands)
    del room, original_rows, original_ledger, expected_bytes, disk_bytes, captured_payload
    replay_started = perf_counter()
    restored = server.load_room(rid, directory=output,
        management=Management(output / 'synthetic-management.json'))
    replay_seconds = perf_counter()-replay_started
    replay_digest = digest_room(restored)
    assert live_digest == replay_digest
    indexed = server.DecisionStore(output / 'decisions.sqlite3').decisions(rid, limit=100000)
    assert {r['id'] for r in disk['pending_decisions']} <= {r['id'] for r in indexed}
    report = {'source_commit': subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=source, text=True).strip(),
        'source_dirty': bool(subprocess.check_output(['git', 'status', '--porcelain'], cwd=source, text=True).strip()),
        'engine_fingerprint': ENGINE_FINGERPRINT, 'python': sys.version,
        'platform': platform.platform(), 'cgroup_memory_max_bytes': Path('/sys/fs/cgroup/memory.max').read_text().strip(),
        'sample_interval_seconds': .01, 'fixture': {'subjects': 1350, 'seed': 73,
            'scenario': 'normal', 'npc_enabled': True, 'start_day': str(day),
            'training_end_day': '2026-10-14', 'horizon_days': 1, 'clock_mode': 'manual',
            'identities': [seat for seat, _ in identities], 'telemetry': 'delayed',
            'delivery_day': str(delivery), 'period': 12,
            'sell': {'price_yuan_per_kwh': .18, 'quantity_mwh': .003},
            'buys_each': {'price_yuan_per_kwh': .2, 'quantity_mwh': .001}},
        'cursor_before': cursor_before, 'cursor_after': cursor_after,
        'fixture_seconds': fixture_seconds, 'advance_seconds': advance_seconds,
        'advance_sampled_peak_rss_bytes': max(r['VmRSS'] for r in sample.rows),
        'process_high_water_through_advance_bytes': measured_high_water,
        'phases': sample.summary(), 'phase_call_seconds': timers,
        'raw_bill_counts': payload_check, 'archive_bytes': target.stat().st_size,
        'archive_matches_legacy_json_encoding': True,
        'old_records_unchanged': True, 'bills_by_point_count': dict(bills),
        'commands': command_count, 'trades': trade_count,
        'economic_digest': live_digest, 'replay_digest': replay_digest,
        'replay_seconds': replay_seconds, 'equal_to_live': True,
        'archive_pending_decisions': len(disk['pending_decisions']),
        'archived_pending_evidence_indexed': True, 'ui_acceptance': False,
        'native_error9_reproduction': False, 'new_month_run': False}
    (output / 'memory-samples.json').write_text(json.dumps(sample.rows), encoding='utf-8')
    (output / 'result.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
    print(json.dumps(report), flush=True)


if __name__ == '__main__':
    main()
