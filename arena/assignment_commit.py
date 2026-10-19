"""Recoverable two-file assignment publication, under room/account locks.

A small manifest is the commit decision. Staged room and account snapshots are
rolled forward before any subsequent HTTP request observes assignment state.
No success is returned until both targets match the committed hashes.
"""
from hashlib import sha256
import json
from pathlib import Path


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def recover(server):
    root = server.MANAGEMENT.path.parent / '.assignment-commit'
    marker = root / 'pending.json'
    if not marker.exists():
        return
    record = json.loads(marker.read_text(encoding='utf-8'))
    rid = record['room_id']
    if not isinstance(rid, str) or len(rid) != 12 or not rid.isalnum():
        raise OSError('invalid assignment commit manifest')
    server.ROOMS.pop(rid, None)
    targets = [(root / 'room.json', server.ROOM_DATA / (rid + '.json'), record['room_sha']),
               (root / 'accounts.json', server.MANAGEMENT.path, record['accounts_sha'])]
    for staged, target, expected in targets:
        if staged.exists():
            if digest(staged) != expected:
                raise OSError('assignment staged snapshot checksum mismatch')
            target.parent.mkdir(parents=True, exist_ok=True)
            publication = target.with_suffix('.assignment-publish')
            publication.write_bytes(staged.read_bytes())
            publication.replace(target)
        elif not target.exists() or digest(target) != expected:
            raise OSError('assignment snapshot missing; preserve manifest for recovery')
    marker.unlink()
    for staged, _, _ in targets:
        staged.unlink(missing_ok=True)
    server.ROOMS.pop(rid, None)


def commit(server, rid, candidate, accounts):
    recover(server)
    root = server.MANAGEMENT.path.parent / '.assignment-commit'
    root.mkdir(parents=True, exist_ok=True)
    server.save_room(rid, candidate, directory=root, index_decisions=False)
    (root / (rid + '.json')).replace(root / 'room.json')
    from .management import Management
    Management(root / 'accounts.json').save(accounts)
    record = {'room_id': rid, 'room_sha': digest(root / 'room.json'),
              'accounts_sha': digest(root / 'accounts.json')}
    pending = root / 'pending.tmp'
    pending.write_text(json.dumps(record), encoding='utf-8')
    pending.replace(root / 'pending.json')
    recover(server)
    # Pending evidence remains in the committed JSON if index insertion fails.
    if candidate.pending_decisions:
        try:
            server.DecisionStore(server.ROOM_DATA / 'decisions.sqlite3').append(candidate.pending_decisions)
        except Exception:
            pass
        else:
            candidate.pending_decisions.clear()
    server.ROOMS[rid] = candidate
    server.LIVE_EVENTS.publish(rid)
