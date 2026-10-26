# Shadow writer memory experiment — 2026-10-26

This is an isolated, optional script experiment; normal arena save/load and all business code remain unchanged. Baseline 2561dbaf208211e706a199930bdf01589ab940e2; tested candidate d2bfda0736dd9ff94b7e5ec2314bd79d40fc34e5. Existing mainline efc627c41199db7dc51a5e791a02eb7cb4b9f906 and its 30 local commits are preserved.

## Change and rejected alternatives

The writer first builds its data graph, then formerly materialized a second full tagged graph before JSON encoding. On the cost-plus fixture, this tagged graph added about 25.9 MB of traced allocations. Sharing immutable bill snapshots saved only 469 bytes at peak; that candidate was reverted and retained as rejected evidence. The selected change emits the exact existing tagged JSON into a bounded BytesIO, retaining standard JSON scalar encoding, whitelist/type/depth checks and existing final lexical/schema validation. It introduces no new wire format or service hook. Buffer closure on success and rejection prevents retained intermediate memory.

## Controlled observations

Linux, Python 3.12.14, cgroup four CPU quota /16 GiB memory, PYTHONHASHSEED=0. Same original eight-subject/eight-day fixtures; day-start prefix November 2. Each sample is a fresh process; room preparation occurs before tracemalloc. These are write-attributable Python allocations, not total process peak or recovery timings.

| Contract | baseline traced peak bytes | candidate | reduction | exact output |
|---|---:|---:|---:|---|
| cost-plus | 66,633,376 | 59,348,148 | 10.93% | same SHA256 and 8,264,386 bytes |
| fixed-price | 66,510,236 | 59,197,081 | 11.00% | same SHA256 and 8,234,108 bytes |

Cost-plus untraced ABBA write wall seconds: A1 2.6092, B1 3.0163, B2 3.2659, A2 2.6546. Candidate mean is 19.35% slower (CPU follows wall). This is a memory/CPU tradeoff, retained only in the experimental writer for the requested intermediate-memory goal; it is not a speed improvement. One traced pair per contract and two untraced writes per version do not establish broad performance statistics. Earlier exploratory samples and the buffer-retention defect are preserved, not selected away.

## Boundaries

Full state/history construction and outer framing still allocate complete representations; this is not a globally bounded-memory or streaming checkpoint architecture. Internal hashes establish consistency, not trusted provenance. No normal recovery takeover, automatic migration, relaxed engine fingerprint, audit truncation, retention deletion or real data. Windows, actual browser, office LAN, 1350-subject/month writer memory, physical power-loss durability and overall recovery performance were not tested this round. Historical slow recovery remains unexplained.

## Evidence

Workspace evidence roots: `/workspace/tradeArena/tmp/shadow-writer-memory-20261026` (all profiles, rejected candidate, exact-input comparison) and `/workspace/tradeArena/tmp/shadow-writer-full-20261026` (current-source regression and tail checks). Original checkpoints and archives remain unchanged. Final manifest and cumulative Git bundle are stored with the latter. No push, Actions, PR body modification, paid resource, merge, release, security or credential changes were performed.

## Final validation (candidate d2bfda0736dd9ff94b7e5ec2314bd79d40fc34e5)

- Full Python: 442 passed, 1047.272 seconds, zero failures/errors.
- Full JavaScript: 65 passed in 11 files, zero failures.
- Explicit experimental suite: 13 passed (4 encoder +9 existing resource tests).
- Real writer/reader exact-cap and one-byte-under rejection: both contracts passed; existing target preserved on rejected write; rejected read constructs no candidate; full original tail state matches.
- Negative/outbox/disabled checks: 13 passed, original audit records retained and indexed once.
- Syntax: 238 tracked Python files and17 static JavaScript files passed; `git diff --check 2561dba HEAD` passed.
- Original two checkpoint hashes match the prior representation-review manifest. Normal `arena`, `static`, and `tests` have no changes relative to preserved mainline efc627c.

No failing final checks or environment blocker. Earlier rejected and intermediate experiments remain in the memory evidence directory and are not counted as final passes. Next review gate is the observed CPU tradeoff and remaining whole-history/outer-frame allocations; do not automatically enable this prototype in normal recovery or infer overall recovery improvement.
