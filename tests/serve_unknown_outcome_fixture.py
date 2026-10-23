"""Test-only child: exit at a selected save boundary, before HTTP publication.

Never imported by the production service. Only its own process exits. Archive
hashes and a candidate business digest support independent post-exit inspection.
This simulates process loss, not power loss or storage-device durability.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import sys
from copy import deepcopy
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from arena import server
from arena.decision_data import DecisionStore
from scripts.check_retail_adjustments import verify_projection
from tests.test_retail_http_boundary import snapshot

parser = argparse.ArgumentParser()
parser.add_argument('--port', type=int, required=True)
parser.add_argument('--data-dir', type=Path, required=True)
parser.add_argument('--phase', choices=['normal', 'before', 'after', 'index-fail',
    'index-partial', 'index-hold', 'index-read-hold'], required=True)
parser.add_argument('--trigger', choices=['orders', 'advance'], required=True)
args = parser.parse_args()
original_save = server.save_room
original_index = server._index_room_decisions
original_append = DecisionStore.append


def index_boundary(rid, room, directory):
    records = deepcopy(room.pending_decisions)
    hit = ('retailer_001', 'unknown-outcome-request-0001') in room.request_receipts
    if args.phase == 'index-read-hold' or not hit:
        with patch.object(DecisionStore, 'append', side_effect=OSError('test index unavailable')):
            return original_index(rid, room, directory)
    assert len(records) >= 2, 'partial-index fixture requires real pending batch'
    store = DecisionStore(directory / 'decisions.sqlite3')
    before = list(store.iter_decisions(rid))
    if args.phase == 'index-partial':
        original_append(store, records[:1])
    with patch.object(DecisionStore, 'append', side_effect=OSError('test index failure after archive replace')):
        assert original_index(rid, room, directory) is False
    archive = directory / (rid + '.json')
    payload = json.loads(archive.read_text(encoding='utf-8'))
    assert payload['pending_decisions'] == records
    marker = {'phase': args.phase, 'pid': os.getpid(),
        'archive_sha256': hashlib.sha256(archive.read_bytes()).hexdigest(),
        'outbox_originals': records, 'index_before': before,
        'index_after': list(store.iter_decisions(rid)),
        'receipt': room.request_receipts[('retailer_001', 'unknown-outcome-request-0001')]['receipt'],
        'retail': verify_projection(room)}
    with (args.data_dir / 'index-marker.json').open('w', encoding='utf-8') as stream:
        json.dump(marker, stream, ensure_ascii=False, indent=2)
        stream.flush(); os.fsync(stream.fileno())
    print('TEST_INDEX_BOUNDARY ' + json.dumps({'phase': args.phase, 'pid': os.getpid(),
        'archive_sha256': marker['archive_sha256']}), flush=True)
    if args.phase == 'index-hold': return False
    os._exit(74)


def save_at_boundary(rid, room, **kwargs):
    if args.phase.startswith('index-'):
        return original_save(rid, room, **kwargs)
    hit = (any(c.get('type') == 'request_receipt' and
               c.get('request_id') == 'unknown-outcome-request-0001' for c in room.commands)
           if args.trigger == 'orders' else room.trading_day.isoformat() == '2026-11-01')
    if args.phase == 'normal' or not hit:
        return original_save(rid, room, **kwargs)
    directory = kwargs.get('directory') or server.ROOM_DATA
    archive = directory / (rid + '.json')
    old_hash = hashlib.sha256(archive.read_bytes()).hexdigest()
    if args.phase == 'after':
        original_save(rid, room, **kwargs)
    data = archive.read_bytes()
    marker = {'phase': args.phase, 'trigger': args.trigger, 'pid': os.getpid(),
        'old_archive_sha256': old_hash, 'archive_sha256': hashlib.sha256(data).hexdigest(),
        'archive_bytes': len(data), 'candidate_cursor': room.clock_cursor(),
        'candidate_receipt': room.request_receipts.get(('retailer_001', 'unknown-outcome-request-0001')),
        'candidate_business': snapshot(room, directory) if args.phase == 'after' else None}
    with (args.data_dir / 'boundary-marker.json').open('w', encoding='utf-8') as stream:
        json.dump(marker, stream, ensure_ascii=False, indent=2)
        stream.flush(); os.fsync(stream.fileno())
    print('TEST_BOUNDARY ' + json.dumps({k: marker[k] for k in ('phase', 'trigger', 'pid', 'archive_sha256')}), flush=True)
    # This is the private subprocess created by the parent test, not a PID
    # supplied by a user, and no normal HTTP response has been emitted.
    os._exit(73)


server.save_room = save_at_boundary
if args.phase.startswith('index-'):
    server._index_room_decisions = index_boundary
sys.argv = ['arena.server', '--host', '127.0.0.1', '--port', str(args.port),
            '--home', 'room', '--data-dir', str(args.data_dir)]
server.main()
