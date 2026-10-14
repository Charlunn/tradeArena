# Enterprise NPC acceptance boundary

This is a synthetic training policy, not an empirically calibrated description of Qinghai firms. Status: candidate, incomplete. The recovered baseline and old acceptance reports are not proof for this implementation.

## Required observable behavior

- The room starts and subsequent trading days produce NPC opening plans without any participant or administrator having to click an AI action. Human-owned seats never receive NPC orders.
- Daily attention differs by firm: opening-only firms retain their queue position, periodic firms occasionally inspect, and active firms inspect more often. Shared functions never share participant state or reveal another firm's forecasts or opening contracts.
- A declaration considers each eligible D+2 through month-end maturity. An unattractive near maturity does not consume the opportunity to assess a later maturity. Successful batches cost one action; cancellation costs one per affected period; amendments budget both sides of the operation.
- Quantities relate to the enterprise's uncovered exposure after confirmed contracts and pending orders. They must not be repeatedly reduced to arbitrary dust. A real residual can be small; being small alone is not a defect. A 300 MW average load sustained over an hour is 300 MWh; each quarter-hour is 75 MWh. User-supplied quarter-hour MWh must be summed, not multiplied by four twice.
- Risk, predicted spot price, contractual recoveries and pending-reference uncertainty enter the same settlement-based score. An offered quote differs from the walk-away bound. The bounded candidate selector is a heuristic, not a guarantee of the global optimal hedge.
- Declining production or consumption can make a pending order inappropriate. Meaningful amendments can resize or reprice; confirmed disappearance of exposure permits cancellation without a speculative replacement. Failure preserves the original order and quota. An infeasible highest-ranked amendment cannot starve feasible alternatives.
- Futures are beliefs, not hidden outcomes. The NPC may use the same published DA/realized curves a human can inspect, own production forecasts and own confirmed/pending orders. Future actual weather, future dispatch, final monthly reference values and private counterpart portfolios are unavailable.

## Economic scenarios still to accept

1. Published low expected spot vs dearer fusion: some buyers rationally remain exposed while generators seek to lock revenue; no forced artificial crossing.
2. Tight supply and high expected spot: buyers seek coverage within fusion price limits; generators weigh retaining spot upside against forecast/output risk. Lower generation does not grant the right to sell unlimited volume.
3. Contract-heavy and initially uncontracted firms: residual quantities and recovery-reference uncertainty differ. Estimated reference is identified as a belief, never treated as an actual finalized tariff.
4. Flexible industry: only eligible processes shift intact work blocks; inflexible base load remains. Compare total expected electricity expense plus lost-output/recovery consequences, not only the cheapest hour. Production flexibility is not yet integrated into the reconstructed NPC controller.
5. Late month and low quota: remaining dates, last opportunity, cancellation needs and unfilled exposure remain consistent. No silent duplicate intent after a retry/restart.

## Evidence categories

- Visible browser actions: login, opening, switching maturity, placing/cancelling an order, seeing quota and capacity update. Record the actual viewport and account role. Kernel runs do not stand in for these checks.
- Economic replay: same source/rules/seed/commands reproduce trades and all participant policy states. Scenario variation changes market outcomes through the model, not by hard-coding a desired market price.
- Resource measurement: use 1,350 registered subjects with bounded attention, a complete 31-day horizon, ordinary save/compact behavior, one cold restore, and final snapshot/download timing. Report wall time, live/peak RSS and incomplete checks. Do not label historical reports as new measurements.

## Current remaining gaps

Full-month benchmark is running on the source fingerprint recorded in RECOVERY.md. Whole-month economic acceptance, flexible-production decisions, public-event forecasting, final restore/download responsiveness and a complete narrow-screen participant flow remain unaccepted. Default release behavior has not been switched to this opt-in candidate; no release or merge has been made.

## Opening priority limitation to resolve

The current candidate evaluates and submits the shuffled NPC opening population synchronously inside the start/day-transition request. Actor state is independent, but this does not yet model independently timed human/NPC arrival: a human who can submit only after the request completes necessarily arrives after the NPC opening batch. Do not claim realistic cross-human opening priority or release this as a fairness-complete mechanism. A future deterministic arrival queue must record simulated order-arrival times, interleave due NPC events with human actions under the room lock, and replay the same price/time ordering. This is a known design gap, not a passed check.


## Dated implementation update: 2026-10-14 03:40 UTC

The synchronous-opening limitation above describes the earlier controller. Opt-in npc_arrivals rooms now schedule attention, evaluation and frozen batch arrival independently, with a server ingress gate and actor-scoped durable request receipts. Visible browser and bounded integration evidence is under evidence/ARRIVAL-INGRESS-20261014.md and evidence/REQUEST-RECEIPTS-20261014.md. The legacy/non-arrival mode still exists and must not be described as having this timing behavior.

Current source e0a21ed fixes a reproduced quota-budget requeue identity collision. Its15 focused checks passed. A new31-day arrival-mode benchmark is pending. Production-plan choice, calibrated weather/event beliefs, broad economic regimes and narrow-screen full flows are not yet accepted. This update does not authorize changing the default release mode.

## Authoritative status update: 2026-10-14 21:57 UTC

This dated section supersedes the earlier pending-status paragraphs above; they are retained as historical context, not current acceptance claims.

The current tested runtime fingerprint is `8e2016b0bceb20ce1a17dda39d76cc74760951206a622bc0ce2252e09570f2c4`. Own-factory normal/avoid-peak comparison is integrated in the opt-in controller with the limits in FACTORY-PLANNING.md. A 1,350-subject, 2,976-interval October run produced 350,787 orders and 232,606 trades. Independent authoritative replay matched events, actor policy states, production plans and two selected statements. Applied factory plans include 541 avoid-peak and 593 normal choices. See evidence/amendment-month-replay-20261014.json.

The exact candidate also has a completed-room cache measurement (75.51 seconds to load in a separate process, about 2.36 GiB peak RSS). It remains opt-in; this is not instant startup or general service acceptance. See evidence/current-factory-cache-20261014.json.

Still outstanding: market-behavior acceptance (hourly price regimes, meaningful quantities, maturity coverage and actor activity distributions), latest-runtime visible-browser flows and information isolation, service restart/live recovery and concurrent responsiveness. Earlier browser evidence is bounded and version-pinned; it is not a full current-version pass.

Read-only diagnosis of the preserved current October archive is underway. Its SHA256 is `96f6506ed8f19e88e4574158d3bc633e048cdcab54af2164a3add6ee4b27a79a`. Historical hourly price reports from the d524 runtime must not be presented as current. Comparison against the user's January–August observations also needs a season/coverage caveat. The fixed 06:00–18:00 solar shape is a candidate physical timing defect, not yet a proven complete explanation of price discrepancies.

No merge, release, default-mode change or full acceptance is claimed.

## Latest measured checkpoint: 2026-10-14 22:34 UTC

Runtime `df72d2f19e2a6555603b911047aeb5b38874c1ed0ef22082efc39b3e6c68fd37`
includes date/location-aware synthetic solar timing and detached-record copy
optimization. The 31-day run completed: 1350 subjects, 2976 physical intervals,
344734 orders, 234172 trades, 674.17 seconds, 1.75 GiB peak RSS. Automatic factory
choices: 544 avoid-peak, 590 normal. Independent replay is running, not yet passed.

763 subjects placed orders. Configured attention profiles are 806 opening,
427 periodic and 117 active; this is a chosen synthetic distribution, not observed
Qinghai behavior or a claim that all registered subjects traded. Order-size
median is 11.522 MWh, P90 96.219, P99 512.277 and maximum 1500. Orders span every
eligible October 3–31 maturity and leads 2–30 days. Small orders still exist:
11908 below 1 MWh; size alone cannot distinguish legitimate residuals from dust.

Solar correction moved late-afternoon scarcity closer to evening. October
12:00–13:00 mean RT is 116.45 yuan/MWh with 79.0% floor quarters; 17:00–18:00
mean RT is 306.05 versus pre-correction 424.44. This is not January–August matched
calibration, and the simulation still has simplified supply/forecast assumptions.
Full hourly statistics are in the behavior evidence file, including increases,
not just improved hours.

The synthetic archive is committed as a deterministic gzip, alongside its source
fingerprint and SHA256 in the run result. Restore to `solarent0001.json`; the
first diagnostic script used an overlong filename and was rejected before replay.
The corrected 12-character alias is an exact byte copy, not a rerun or changed
archive. Original local filename is preserved. This tooling error is not an
engine replay failure.

Fresh actual browser checks on this runtime: user-created room, independent
member login, human order #1 at opening before NPC arrivals, automatic NPC
orders after a single clock step, per-account quota/capacity, desktop/narrow
submit/cancel and process restart. No AI-round button was used. See NARROW-UI.md
for a discovered and fixed legacy CSS bug; the full current engine still awaits
replay and final market acceptance. No merge/release/default-policy change.

## Latest verified checkpoint: 2026-10-14 22:46 UTC

The df72 runtime's independent 31-day authoritative replay has now PASSED:
681.94 seconds, 1.75 GiB peak RSS. All compared inventory fields matched,
including 344734 orders, 234172 trades, events, actor states, factory plans and
two selected final statements. Raw archive bytes remained unchanged. See
`evidence/solar-enterprise-month-replay-20261014.json`.

Denominator clarification: the 1350 registered physical entities include 310
retail customers without independent trading seats. Among the 1040 claimable
trading subjects, the configured attention counts are 625 opening, 324 periodic,
91 active (60.10%,31.15%,8.75%). The 763 actors with orders are 73.37% of those
1040, not an observation that all 1350 independently trade. This configuration
is synthetic, not fitted to the user's market.

Public weather/notice-to-future-price beliefs are being integrated in a separate
candidate. The df72 replay is evidence for df72 only, not the changed candidate.
No merge, release or full completion is claimed.

## Public-belief candidate checkpoint: 2026-10-14 23:10 UTC

Runtime849565 completed the fresh 1350-subject,2976-point month:344722 orders,
233995 trades,714.71s including daily saves,1.76GiB peak RSS. Factory choices
are542 avoid-peak and592 normal. Its independent replay is running; not yet
passed. Source was verified remotely at5bd7ef65871cb5b078b46b65945906763f82b70c.

A fresh timed browser room demonstrated NPC orders without manual AI/tick,
member60MWh submit/cancel, live clocks, final short-exercise settlement and a
valid96-quarter Excel download. See evidence/public-belief-ui-20261014/README.md
for exact observations and limits. Public beliefs are recorded in actual
arrival decisions. No merge/release/default switch.

## Current exact-runtime replay: 2026-10-14 23:20 UTC

Runtime849565 independent authoritative replay PASSED in703.83s, peak1843996KiB.
The344722orders,233995trades, market events, actor states, factory plans and
two selected monthly statements matched exactly; source archive unchanged.
Evidence: public-belief-month-replay-20261014.json.

Current trading-seat participation is763/1040; order median11.540MWh,
P90 96.219, P99 512.294, maximum1500. 11835orders below1MWh remain; do not
classify every residual as a defect. All eligible October3–31 maturities traded.
The configured attention mix is synthetic and is not an empirical fitted distribution.

Fresh browser recovery restored the ended three-day room and original698 remaining
actions. At400CSSpx, all13book columns remain available via scrolling; trading is
disabled after end. A narrow statement download matches desktop byte-for-byte.
Two UI defects found during this check were corrected: invisible old notifications
remained in the accessibility tree, and statement export actions overflowed their
narrow dialog. The corrected notification appears then leaves the accessibility
tree; wrapped export buttons fit and the Excel download was actually exercised.
The CSS-only corrections do not change the engine fingerprint.

A separate opt-in completed-month cache experiment is still running. No release,
merge, production deployment, default policy switch or empirical calibration claim.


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

