# Live market readiness — 2026-10-15

User observation: manual and timed advancement feel discontinuous; daily opening has no preparation/race experience; remote orderbooks lag. This work is separate from sealed preseason auction acceptance. Same-price fusion orders use price/time priority; sealed auction ties retain proportional allocation.

## Verified causes

- `TrainingRoom._open_day` calculates day-ahead and40 physical intervals synchronously before exposing10:00. No daily preparation state exists.
- `TrainingClock` publishes discrete15-minute economic steps; the frontend must not invent realized prices between them.
- `static/room.js` polls full snapshots every3seconds. No live stream exists.
- Global `ROOM_LOCK` covers expensive copy/execute/save and some response encoding/socket writes.
- Durable private-copy commit protects correctness, but whole-room cost grows. Push alone cannot fix it.

## Intended delivery order

1. Add authenticated long-lived committed-revision notifications, bounded/coalesced per room. No bearer tokens in URLs, no sealed/private payloads in public events, no network writes under room locks. Reconnect must force authoritative resynchronization and disable trading while state is stale.
2. Move response network work outside economic locks. Measure commit-to-other-client-book visibility, while preserving drafts/focus and selected delivery hour.
3. Add explicit daily preparation and server-owned opening barrier. Display preparation time honestly, allow draft construction and public analysis before opening, reject early orders without consuming queue priority. Do not reveal precomputed future realized information.
4. Preserve server admission sequencing and extend consistently where needed; human/NPC priority governed by shared authoritative opening and existing sequence rules, never client clocks. Measure concurrent284 bids against limited supply and cancellation races.
5. Profile clone/economic/persistence separately. Only optimize persistence with an independently tested crash/recovery protocol; never broadcast before durable commit.

## Acceptance

- Independent organizer/buyer/seller browser sessions; see another client's order/cancel/fill without refresh; actual visible book assertions and timing, not only stream connectivity.
- Preparation: draft before10:00, no premature accepted trade, countdown/server boundary agreement, no future spot leakage, manual and timed transitions.
- Same-price ordering across concurrent clients, idempotent retries, disconnect/reconnect/expired credentials, slow subscriber isolation.
- Preserve existing auction proportional allocation and commit/replay correctness.

Implementation in progress, not yet accepted. New rooms default to timed automatic progression; users set real1second to virtualseconds directly. Daily preparation has an independent real-time duration. Existing model-level manual defaults remain for explicit legacy/test construction. Prior feature's full-month authoritative replay remains active in its unchanged worktree.
