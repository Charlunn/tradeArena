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
    # Market policy and physical calibration changed in rc.6. Preserve archives,
    # but never silently replay older matches with different economic decisions.
    if payload.get('engine_fingerprint') != ENGINE_FINGERPRINT:
        raise ValueError('saved simulation uses a different engine; retain the archive and open it with its original code version')
