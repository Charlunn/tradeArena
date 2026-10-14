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
- Frozen source36c7c4c, fingerprint ee8658230db588435daeef11f7c9ea4367502c6c44bb9aafdf7f2da03db2a87b: fresh1350-subject October1–31 run completed2976points,344361orders and239503trades in703.02s including daily saves. Final save returned2.32s. The background cache completed about470.61s later and occupies780,151,494bytes.
- Ready-cache restoration plus event/NPC-state/two selected actor-statement verification passed in75.37s in the existing process, then80.76s in a genuinely new process (peak2,419,740KiB). An independent new process with only an exact copy of the authoritative archive and no cache completed full command replay in691.10s (peak1,805,380KiB); the same hashes/statements matched and the source archive stayed unchanged. These are kernel checks, not whole-month browser acceptance.
- The same frozen source was used through the own-cloud Chrome interface in a one-day1350-subject fixture: start/timed progress/end, teacher review, service stop/restart, teacher ZIP download, member-owned statement and denied teacher view passed. ZIP contained16entries with no CRC failures. This does not cover narrow layout or a full-month browser flow.
- Fixed-commit source audit matched all34 arena Python files and6 worldpilot Python files between local tested code and GitHub blob hashes. It did not audit third-party dependencies, configuration data or all static assets. Later code changes require their own applicable verification; the results above stay pinned to this fingerprint.

Opening-arrival fairness, market regime calibration and production-flexibility integration remain separate open items. No merge or release.

## Current factory-planning and amendment candidate (2026-10-14 08:32 UTC)

Fingerprint `8e2016b0bceb20ce1a17dda39d76cc74760951206a622bc0ce2252e09570f2c4` now has its own completed-month cache check. The source 1,350-subject October archive was retained byte-for-byte; a separate copy enabled the opt-in cache only. A fresh authoritative restore matched market events, actor-local state, production plans and two selected statements before cache construction. The original monthly simulation was not repeated.

- Authoritative restore and comparison: 709.47 seconds
- Derived cache construction: 442.65 seconds; 808,669,977 bytes
- Separate-process cache load: 75.51 seconds; load plus exact inventory comparison: 77.04 seconds
- Peak cached-load RSS: 2,474,156 KiB (about 2.36 GiB); successful cache use was explicitly observed, not inferred from elapsed time
- Source archive SHA256 remained `96f6506ed8f19e88e4574158d3bc633e048cdcab54af2164a3add6ee4b27a79a`

See `scripts/npc_recovery/check_factory_cache.py` and `evidence/current-factory-cache-20261014.json`. No runtime implementation changed for this measurement. This is completed-room kernel verification only; it does not cover browser/service restart, cache build contention, live-room recovery, or concurrent load. A roughly 76-second cache load is an improvement over full replay, not instant startup or final performance acceptance. The option remains disabled by default.

## Public-belief runtime measurement (2026-10-14 23:36 UTC)

Pinned runtime849565, before the later cross-month projection-boundary correction:
independent authoritative restore and inventory comparison697.77s; derived cache
build491.56s; cache805401430bytes. Separate-process successful cache hit took72.34s
and73.71s including exact inventory checks, peak2460936KiB (about2.35GiB). Source
archive remained unchanged. See evidence/public-belief-cache-20261014.json.

This closes that measured experiment, not general performance acceptance. It is a
completed-room, trusted local derived cache, disabled by default, not an instant
startup guarantee or live/concurrent browser measurement. The new a44985 runtime
will reject this older fingerprint cache as designed; no compatibility bypass is
made. Its authoritative month run/replay is being independently verified.
