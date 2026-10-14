# Public weather / notice beliefs (candidate)

The same participant-visible delivery forecast is now used by the enterprise
trading controller and own-factory normal/avoid-peak comparison. The current DA
clearing publishes its frozen weather reference alongside the DA curve. No new
future actual simulation, private generator state, hidden capacity or other
participant plan is consulted by this belief layer.

Method `public-weather-delta-v1` keeps the existing published DA/realized-hour
persistence price anchor. The target-day hourly mean solar/wind factors are
compared with that frozen DA vintage's same hour. Lower forecast renewable
availability raises the belief; higher availability lowers it. Explicit teaching
coefficients are 0.12/0.08 yuan/kWh per unit solar/wind factor difference, with
0.8 response damping and a +/-0.06 yuan/kWh total increment cap. These are
synthetic assumptions, not calibrated Qinghai coefficients or promised savings.
Missing, incomplete, duplicate or unpublished weather points cause a named
persistence fallback. All scenario prices remain within the spot rule bounds.

An already published outage notice affects uncertainty only if its stated
validity overlaps the target hour. No unpublished outage, expired event or
unknown return time is extended into D+2 by assumption. Thermal/cloud/line risk
increments are 0.015/0.01/0.02 yuan/kWh, capped at 0.03 in total; no secret asset
capacity is used to invent a mean price effect. Duplicate notice IDs count once.
Current line limitation announcements lack return times, so they do not receive
this increment. This is a deliberate information limitation, not comprehensive
maintenance forecasting. Forecast uncertainty also grows with delivery lead.

Initial delayed order batches freeze all 24 public hourly belief summaries in
their observation, including issuance, method, weather increment, notice IDs,
fallback and three public scenario prices. Submission does not silently reprice
against a newer observation. A participant-specific seeded belief deviation and
risk preference remain private. Revised plans and factory assessments also
retain public belief evidence. They do not share another firm's memory.

Performance bounds: one longest public monthly forecast per issuance, sliced
into detached 96-point delivery-day projections. The physics working forecast
cache retains only the largest current-issuance projection; public snapshots
already own their detached historical copies. Public hourly beliefs are shared
by step/day, not recalculated by all 1040 trading seats.

Exact runtime849565 has now passed its independent 31-day replay (703.83s),
matching all compared market/state/plan digests and selected statements. The raw
archive remained unchanged. See evidence/public-belief-month-replay-20261014.json
and evidence/public-belief-ui-20261014/README.md for actual browser coverage.
This establishes bounded synthetic behavior, not empirical Qinghai calibration.


## Final candidate acceptance: 2026-10-14 23:53 UTC

Runtime a44985e41ec3f949ae2535e9698e49e977bf0189d4001ee3b11b65e111de4103
completed a fresh 1350-entity, 1040-trading-seat, 31-day run (2976 points) and
independent authoritative replay: 344722 orders, 233995 trades. Events, actor
states, production plans and both selected monthly statements matched exactly;
the original archive remained unchanged. Run/save took 702.124 seconds, replay
693.237 seconds; peak replay RSS 1846988 KiB (about 1.76 GiB).
Historical monthly action audit: 763 actor-months, maximum 200 of 700 actions,
zero over-budget actor-months and zero invalid order quantity/price bounds.
This does not mean the 700-action boundary itself was exercised by this month.

The cross-month forecast-horizon defect was fixed and independently reviewed.
Actual final-runtime Chrome verified far-date graceful degradation, near-date
forecasts, and a separate member's 10 MWh sell submission and cancellation at
400 CSS px: quota 700→699→698 and pending volume 0→10→0. The current manual-clock
fixture is not presented as an autonomous timed-room acceptance; the earlier
849565 timed-room/settlement/Excel evidence remains pinned to that version.

The scoped NPC foundation implementation, defect fixes, exact-runtime month
run/replay and bounded UI checks are complete. This is not a release acceptance:
real Qinghai calibration, new Windows portable packaging and integration/merge
remain outstanding. The 30x fixture, attention mix and weather coefficients are
synthetic assumptions. NPC policy and completed-room cache remain opt-in.
The measured 849565 cache hit took 72.342 seconds and peaked about 2.35 GiB;
it is not a measured a44985 cache hit and is not enabled by default.
See evidence/final-boundary-month-replay-20261014.json,
evidence/final-boundary-economic-audit-20261014.json and
evidence/final-boundary-ui-20261014/README.md.

