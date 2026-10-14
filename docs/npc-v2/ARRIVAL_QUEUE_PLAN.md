# Enterprise arrival fairness: proposed next increment

Status: read-only design review, not implemented or accepted. Existing source is frozen for full-month recovery verification. This document does not claim release readiness.

## Confirmed defect and required invariants

`TrainingRoom._open_day` currently runs enterprise declarations synchronously before the start request returns. Humans cannot compete for opening queue position. Matching already respects configured price/sequence rules; the correction belongs before matching, not in retrospective queue-position changes.

Keep 96 physical intervals and existing market settlement. Add a deterministic, integer, sub-interval arrival cursor and one per-room event heap. Do not add a thread or language-model invocation per actor. Queue work must use the existing single scheduler and transactional candidate publication.

## Smallest implementation sequence

1. Correct clock publication first: ordinary human/NPC mutations must preserve consumed elapsed time and remaining interval. `TrainingClock.published` currently reanchors without consuming elapsed remainder. Only a physical tick or phase boundary starts a full interval. Preserve the existing late-deadline no-burst behavior.
2. Extract single-actor planning/execution from `run_enterprise_round`, preserving quota, exposure, observations, and bounded revision semantics. Add a versioned deterministic actor-local attendance calendar. Opening creates events with positive heterogeneous response offsets, not orders.
3. Drain ready arrivals using one simulated-time order. Distinguish attendance/observation from later declaration arrival: separate delivery-day batches receive separate small preparation/transmission offsets. One 1–24-period delivery-day batch remains atomic and charges one opportunity. Revalidate quota/exposure at arrival without silently updating the originally observed quote.
4. Route human order/cancel admission in both legacy arena and `world_api.act` through the same short ingress gate. Capture server-side arrival time and ingress sequence before expensive economic processing; waiting for a global lock must not manufacture late arrival. Stable tie ordering cannot unconditionally favor humans or NPCs.
5. Persist top-level arrival drains, human arrival metadata and idempotent receipts. Derive internal NPC events during replay. Do not journal both nested events and a parent tick that re-executes them.

## Clock behavior

- Timed mode maps active monotonic elapsed time through the configured acceleration into simulated sub-point time. Acceleration does not change actors' simulated schedules.
- Paused/manual time freezes arrivals. Human commands use the frozen cursor; HTTP polling cannot advance firms.
- A manual physical step drains the current interval then commits exactly one physical tick. End-day follows the same primitive.
- Drain arrivals strictly before 15:00; closing-time and later declarations cannot trade.
- Restore paused, without wall-time catch-up. Enterprise `ai_round` cannot duplicate or bypass scheduled attendance.

## Journal, receipts and information boundaries

Journal scheduling policy/version, server-assigned human arrival cursor/order, authenticated actor-scoped request ID, canonical payload digest, receipt, top-level drain boundaries, and economic arrival cursor. Derive profiles/calendars/heap/intents and market sequence from these under the pinned engine.

Receipt lookup must precede stale cursor/revision checks. Same ID and payload returns the original result across lost responses/restarts; same ID with different payload is rejected. Identical payload with a new ID is an intentional new request. A failed save publishes no orders, quota charges, consumed events, receipts or cursor advancement.

`world_api.revision` currently depends on global command/event counts. Autonomous orders would continuously stale valid human requests. Ordinary trading admissions need current own-position/quota checks and an observation-version audit field; organizer progression retains expected-cursor protection.

Plans consume only actor-owned state and already-published information at attendance. No counterpart private forecasts, future physical outcomes or unreleased settlement references. Existing attention proportions are synthetic assumptions, not measured market distributions.

## Bounded acceptance

- Start returns before enterprise declarations; human between two arrivals receives correct equal-price FIFO position, while configured price priority remains intact.
- Same journal produces the same events, trades, quota, queue and physical cursor under replay. GET/poll frequency has no economic effect.
- Human commits do not reset clock intervals. Pause/resume/manual/accelerated progression neither skips nor duplicates attendance or physical points.
- Lost-response and restart retry charges once. Invalid batch charges zero. Cancellation charging stays unchanged.
- Save failure publishes nothing, and no declaration executes after close.
- Existing archives remain preserved with their compatible source revision; changing the source changes engine fingerprint and does not authorize silently replaying old archives under new logic.

Touchpoints: `arena/room.py`, `npc_schedule.py`, `npc_controller.py`, `training_clock.py`, `server.py`, and `world_api.py`. Root implements personally after the frozen verification is complete.
