"""Fail closed rather than silently replaying historical games with changed code."""
from hashlib import sha256
from pathlib import Path

ENGINE_VERSION = 'unified-room-physical-world-v1'


def _fingerprint():
    root = Path(__file__).resolve().parent
    digest = sha256()
    for path in sorted([*root.glob('*.py'), root.parent / 'worldpilot' / 'world.py']):
        digest.update(path.name.encode())
        # Cross-platform Git CRLF conversion must not change engine identity.
        digest.update('\n'.join(path.read_text(encoding='utf-8').splitlines()).encode())
    return digest.hexdigest()


ENGINE_FINGERPRINT = _fingerprint()


def require_compatible(payload):
    # rc.4 migration adds public DA vintages only; no physical/market rule changes.
    legacy_display_only = {'923a455d311cf14a111fbb2f03fea0dcc8a6318624712503ace07b27b09ec930'}
    if payload.get('engine_fingerprint') not in {ENGINE_FINGERPRINT, *legacy_display_only}:
        raise ValueError('saved simulation uses a different engine; retain the archive and open it with its original code version')
