"""Read-only, allowlisted room metadata diagnostics; never replay or print secrets."""
import argparse
import json
import os
from pathlib import Path
import sys

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from arena.engine_version import ENGINE_FINGERPRINT


def inspect_room(directory, room_id=None):
    directory = Path(directory)
    result = {'read_only': True, 'current_engine_fingerprint': ENGINE_FINGERPRINT}
    if room_id is None:
        try:
            management = json.loads((directory / 'management.json').read_text(encoding='utf-8'))
            room_id = management.get('room_id')
        except (OSError, ValueError, AttributeError):
            return {**result, 'category': 'management_unreadable'}
    if not room_id:
        return {**result, 'category': 'no_current_room'}
    if not isinstance(room_id, str) or len(room_id) != 12 or not room_id.isascii() or not room_id.isalnum():
        return {**result, 'category': 'invalid_room_id'}
    result['room_id'] = room_id
    path = directory / 'rooms' / (room_id + '.json')
    try:
        payload = json.loads(path.read_text(encoding='utf-8'))
    except FileNotFoundError:
        return {**result, 'category': 'room_file_missing'}
    except (OSError, ValueError):
        return {**result, 'category': 'room_file_unreadable'}
    if not isinstance(payload, dict):
        return {**result, 'category': 'invalid_room_document'}
    fingerprint = payload.get('engine_fingerprint')
    result['engine_matches'] = fingerprint == ENGINE_FINGERPRINT
    # Print only validated hash-shaped strings, never arbitrary saved text.
    if isinstance(fingerprint, str) and len(fingerprint) == 64 and all(c in '0123456789abcdef' for c in fingerprint):
        result['saved_engine_fingerprint'] = fingerprint
    schema = payload.get('schema_version')
    result['schema_version'] = schema if type(schema) is int else None
    commands = payload.get('commands')
    result['command_count'] = len(commands) if isinstance(commands, list) else None
    if schema == 1 and not commands:
        result['category'] = 'legacy_empty_room_requires_review'
    elif not result['engine_matches']:
        result['category'] = 'engine_mismatch'
    elif schema != 2:
        result['category'] = 'unsupported_schema'
    else:
        result['category'] = 'metadata_compatible_replay_not_checked'
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data-dir', type=Path)
    parser.add_argument('--room-id')
    args = parser.parse_args()
    directory = args.data_dir
    if directory is None:
        local = os.environ.get('LOCALAPPDATA')
        if not local:
            parser.error('--data-dir is required outside Windows')
        directory = Path(local) / 'tradeArena' / 'data'
    print(json.dumps(inspect_room(directory, args.room_id), ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
