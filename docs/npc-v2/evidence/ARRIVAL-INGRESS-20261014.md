# Opt-in server admission checkpoint — 2026-10-14

Runtime source: remote `150eacb2615b2ba320a95a5224804ee538872f3f`, local `4d1cf38`.
Engine fingerprint: `a7aca92bee58c340a27d342213617ff278328728acf1321527fcd4fea2e4d831`.

The new mode requires `npc_policy=enterprise-reconstruction-v1` and `npc_arrivals=true`. It is not enabled by default or accepted for release.

Implemented:
- bounded server-assigned admission sequence after complete body parsing, before waiting for economic locks
- per-room order, abandoned-request expiry, pinned in-flight commits and response cleanup before socket writes
- legacy and world request paths share the scheduler's admission barrier
- optional partial equal-time NPC frontier; human same-instant slot varies deterministically relative to NPC ranks, humans retain receipt order
- sub-point timed projection preserves interval anchors, with paused/manual clocks frozen
- command replay journals frontier boundaries; server arrival metadata enters decision observations
- frozen processing failures block further human and NPC economic work; deliberate pause still permits valid trading

Verification: 41 focused clock, room, world and admission checks passed in 144.280 seconds. Includes real small-roster room execution, first human before later NPCs, pending human protection against an overdue scheduler, one boundary advancement, pause, error freeze, exact market/queue replay, expiry/capacity and equal-time ordering. An initial test invocation referenced a nonexistent `test_room_clock` module; it failed and was corrected to the actual training-clock test modules. That failed invocation is not acceptance evidence.

Seven changed/new runtime and test files were fetched at the fixed remote commit above and their Git blob hashes matched the local tested bytes. Earlier full-month benchmarks remain tied to their earlier source fingerprints.

Pending: actual 1350-subject browser verification on this source, durable request-ID receipts for lost responses/retries, full-market behavioral calibration, full-month acceptance of this new arrival mode, and finished-cache queue-state coverage. This checkpoint does not establish those results.
