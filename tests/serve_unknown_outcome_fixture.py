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

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from arena import server
from tests.test_retail_http_boundary import snapshot

parser = argparse.ArgumentParser()
parser.add_argument('--port', type=int, required=True)
parser.add_argument('--data-dir', type=Path, required=True)
parser.add_argument('--phase', choices=['normal', 'before', 'after'], required=True)
parser.add_argument('--trigger', choices=['orders', 'advance'], required=True)
args = parser.parse_args()
original_save = server.save_room


def save_at_boundary(rid, room, **kwargs):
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
sys.argv = ['arena.server', '--host', '127.0.0.1', '--port', str(args.port),
            '--home', 'room', '--data-dir', str(args.data_dir)]
server.main()
