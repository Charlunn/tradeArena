# Completed-room cache experiment

Status: opt-in development experiment, not release acceptance. Source checkpoint: 36c7c4ccb859807d0879abc8c2b9773ab8227517 (2026-10-14 UTC).

## Purpose and boundary

The command archive remains authoritative. Completed rooms may build a derived data cache when physical_options.finished_checkpoint is explicitly true. Running rooms retain command replay. Default rooms do not enable this experiment. This is not an untrusted archive-import format.

The server hashes the exact JSON generation before publishing it; restore hashes the same bytes it parses. The cache path is bound to those bytes and the engine fingerprint. Cached seat data never grants access: join commands in the original archive reconstruct seat ownership and tokens. Original host grants and the paused operational clock also come from that archive.

Historical records use compressed, bounded JSON with fixed data tags, not persisted pickle or arbitrary class imports. Lazy bill/physical records are unpacked only when used. Ordinary gzip/stream-checksum damage, missing files, wrong versions and checked schema inconsistencies fall back to authoritative replay. Successfully replayed rejected caches are preserved for diagnosis and rebuilt asynchronously. Semantic consistency of a deliberately rewritten/rehashed lazy payload still depends on the trusted local producer; hashes are not proof that economic state follows from commands.

## Responsiveness and resource policy

Only one background cache build is admitted; busy cache work is skipped, not queued without bound. Mutable small metadata is detached under the save boundary; immutable historical record bytes and independent indexes are shared. The worker does not hold the room lock. The original successful JSON commit is never reported failed because an optional cache write fails. Crash/interruption before a complete cache leaves normal replay available.

Snapshot capture still has synchronous cost and background Python encoding can contend for CPU/GIL. Whole-month capture time, memory, browser responsiveness, file size and new-process startup need measurement before enabling the experiment generally.

## Measured preliminary checks

- Three-day 1,350-subject fixture with a synthetic assigned member: exact market events, NPC states, authentication, selected statements/evaluation, physical endpoints and ownership aliases passed. Synchronous prototype cached load 4.56s versus approximately39.6s replay; its52.5s blocking cache write was rejected as an acceptable request path.
- Corrected asynchronous one-day fixture: save returned1.26s; ready-cache load4.40s. Corrupt-cache fallback returned17.40s, preserved the archive and rejected cache, rebuilt in the background, then ready-cache load4.67s. Completed room refused further advancement. These are bounded development checks, not whole-month/browser acceptance.
- Earlier prior-engine full month remained exactly replayable but took671.64s to restore. A new full-month run on this cache-enabled source is in progress; do not substitute the earlier fingerprint's result.

Opening-arrival fairness, market regime calibration and production-flexibility integration remain separate open items. No merge or release.
