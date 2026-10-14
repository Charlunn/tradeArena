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
