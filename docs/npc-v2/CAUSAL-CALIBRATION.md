# Causal calibration continuation — 2026-10-15

Status: candidate implementation; paired scenarios and final replay are pending.
Current fingerprint: 0465b7f95c79f7ff315f2313ce17db9f8ee1f62eb876b471dda8e103ebc4c019.
The preceding a44985 full-month pass does not establish this candidate's pass.

## Observed reference data

User-provided CSV covers January1–August31 2026:243 days,23328 quarter-hour points.
SHA256 87a4c0f764428f9ba8e55cdfc0d090743e79d9b8965f69227eb5d45d5a372802.
User confirms volume means MWh per15minutes; multiply by4 for interval-averageMW.
Coverage/geography/aggregation remains unverified. It is not a basis for assuming
provincial total demand, capacities or fusion single-order sizes.
Observed floor80/cap650 yuan/MWh. The [10:00,17:00) interval uses idx41–68
(end labels10:15–17:00), floor fraction98.7801%; all-day54.3981%.
Do not apply the pooled January–August proportion as an October hard target.

## Proven mechanism inconsistency and correction

With identical known forecast load/weather/network in a seven-entity fixture,
old static DA cleared195yuan/MWh while carried operating bounds imply80:
thermal previous6MW requires5–7MW next; hydro previous2.0405MW requires
1.2405–2.8405MW. Old DA instead allowed thermal0–8/hydro0–3.5 and ignored
known minimum output/ramp. This is a structural model mismatch, not random error.

New DA carries detached unit states through96forecast points: hydro storage,
per-point inflow/spill/ramp; thermal minimum up/down, ramp, shutdown and already
known repair periods. No future faults, actual factory breakdowns or actual world
steps are evaluated. Known storage setpoints now use detached energy inventory,
efficiency, capacity and network injection/curtailment. This remains a teaching
sequential policy, not optimal unit commitment/storage scheduling.

## Published weather correction

The actual weather law couples wind drift to cloud change. Old forecast omitted
this term and called itself a conditional mean. At known cloud.9/wind.4, noiseless
next wind is.3934 rather than.4. The shared bounded prefix now includes coupling
and clipping without random draws. It is labelled uncalibrated_noiseless_weather_drift,
not a stochastic expectation. Owned solar/wind hourly estimates average the same
four quarter forecasts, including partial sunlight in a sunset hour.
Opening-contract dates beyond the bounded projection use explicit climatological
planning values(.35cloud,.4wind); this is not an extended published forecast.

## Checks so far and explicit limits

23 focused physical/public-belief/solar/DA/weather regressions plus5 world-view
checks pass. One old midpoint-solar assertion initially failed at sunset because
four quarter-hour energy is now nonzero despite a dark midpoint; the expected
quantity was corrected to independently sum four quarter factors, not loosened.
An independent review verified the sequential-only first-point fix, state
immutability and96point water/balance constraints. Combined candidate review pending.

Same-seed six-case no-NPC comparisons retain baseline a44985 and sequential-only
3baa8d separately. January12 midday DA205→160.357 while RT133.571 remains unchanged;
August12 DA109.312→96.150 (rounded) while RT90.787 remains unchanged. No parameter
was fitted to these samples; remaining stochastic/model error is retained.
Final combined comparison and NPC whole-month/replay must run before acceptance.
Line notices currently represent persistent generated limitations; finite validity
windows and an optimal future storage policy are not claimed. No merge/release.

## Paired diagnostic checkpoint, 03:15 UTC

All18 bounded runs completed: six matched fixtures each on a44985 baseline,
3baa8d sequential-only and0465b7 combined candidate. RT trajectories are unchanged
in these no-NPC cases; this isolates forecast changes rather than re-fitting prices.
Independent combined review passed8 targeted checks: four-quarter owned forecasts
match public data, cache bounded/reused/reset, far-date fallback does not grow cache,
known charge/discharge limited by energy/headroom, and no future actual/RNG access.
Root23 focused checks plus5 world-view checks passed. Full NPC month is running;
first day reached59836orders in300.072seconds, RSS533968KiB. This is partial progress,
not a terminal performance/acceptance result. Browser short-training check active.
Evidence summaries: evidence/causal-six-scenarios-20261015.json.
