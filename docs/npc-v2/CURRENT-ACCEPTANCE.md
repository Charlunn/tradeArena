# Enterprise NPC foundation — current acceptance, 2026-10-15

Status: implementation and the bounded current-runtime verification cycle have
completed. Ready for owner design review, not merged, released or deployed.
Runtime fingerprint:
`ecdf80442dfa352b893b3a1d8c9fd4c66cb1b24fb8396d1250bbbc0d8d77fa01`.
Historical checkpoints elsewhere retain their original pending/pass states;
this document and the fingerprinted evidence below are the current conclusion.

## Implemented model

Per-subject utility scoring, trading plans and state machines use private own
contracts/exposure and public beliefs. Synthetic attention schedules separate
opening, periodic and active firms. Plans cover eligible D+2 through month-end,
respect action budgets, preserve beneficial existing orders and assess flexible
production against normal operation. Shared functions do not share private
actor state. No large language model is called for each NPC action.

This round additionally repaired sequential day-ahead generator/water/storage
constraints, made public/own weather forecasts use the same noiseless drift,
reduced repeated opening-contract calculations without changing contracts, and
fixed a real browser organizer progression rejection caused by microsecond
arrival advancement inside the same physical interval.

## Final evidence

- Full 31-day synthetic month: 1350 physical entities, 1040 claimable trading
  seats, 2976 quarter-hours, 354046 original orders, 220066 trades. Run/save
  2006.35 seconds, peak 1844056 KiB (~1.76 GiB).
- Separate-process authoritative command replay: 2025.48 seconds, peak
  1842216 KiB. Exact market-event, actor-state and production-plan hashes,
  inventories and two chosen monthly statements matched. Archive unchanged.
  This room did not enable the optional finished checkpoint cache.
- Historical actor-month audit: maximum 220 of 700 actions; zero over-budget
  actor-months and zero order quantity/price violations. Lower-quota boundary
  regressions remain separate evidence; this month does not reach the cap.
- Actual current-runtime Chrome three-day organizer/member flow and Excel
  download passed. 96 quarter rows summed to the displayed original cash;
  final cash correctly remained blank before month close. See PROGRESS-FRONTIER.
- Windows verification-only CI 38678633855 at source 5d608ad5 passed pinned
  offline build, native runtime, real launcher, authenticated rooms, recovery,
  public release timing and market calibration checks. Runtime matches this
  candidate; later changes are diagnostic scripts and evidence only.
  Development artifact 11947797095, 64,778,336 bytes, expires October 29.
  https://github.com/Charlunn/tradeArena/actions/runs/38678633855

## Observed market behavior, with denominators

- 763/1040 trading seats submitted orders. The synthetic attention assignment
  is 625 opening, 324 periodic and 91 active; the 310 non-trading physical
  customers must not be counted as independent market traders.
- Original order median 11.711 MWh, P90 92.017, P99 454.480, maximum 1500.
  13732/354046 (~3.88%) are below 1 MWh; these may be real residuals and are
  not automatically errors. Trade fragments are not original-order sizes.
- Exact replay observer recorded 30861 accepted new batches / 353786 orders.
  2147/2171 actor-days with a successful new batch first did so within two
  simulated minutes of 10:00. Samples include a 1500 MWh single-period
  declaration at 23.58 seconds after open. These are original submissions,
  including immediately filled ones, not a snapshot of resting book depth.
  Amendments are excluded from these timing counts and explain why they do
  not equal all final orders. No observer data fed back into NPC decisions.
- Every October 3–31 maturity had both declarations and trades; lead days2–30.
- Hour10–15 fusion VWAP is about93–98 yuan/MWh; hour18 VWAP is284, against
  actual spot mean385.81 in that hour. These are synthetic October results,
  not empirical fitting to the supplied January–August data.
- Current deterministic utility examples choose no hedge for buyer spot80
  versus contract100, and300MWh for spot650 versus contract284; generators
  choose the corresponding sell/no-sell directions. These assume known
  prices and full execution, not proof of every monthly actor's motivation.

## Explicit limitations and next development boundary

The30x quantity scale, weather/attention parameters and portfolio mixture are
synthetic inputs. Original real-data geographic/aggregation coverage remains
unverified. This is not a return guarantee or a complete replica of Qinghai.

Quotes use public expected prices and risk terms; there is no learned opponent
model, calibrated fill probability or demonstrated strategy equilibrium.
Zero-order assessment reasons are not persisted in this runtime. Never equate
no orders with a proven rational decision to remain exposed to spot. Coverage
cohort statistics are descriptive and confounded by firm size/type, not causal.
The next behavioral improvement should make these explanations observable and
calibrate parameters, rather than simply increase NPC action frequency.

The full-month run/replay is engine validation, not 31 days of browser interaction.
Browser coverage and Windows portable evidence are separately scoped above.
No default-policy migration of existing rooms is included. The draft PR targets
develop, which predates the existing portable-release baseline; owner review
must account for the inherited integration scope before merging/publishing.

## Reproducible evidence

`evidence/frontier-month-run-20261015.json`,
`frontier-month-replay-20261015.json`, `frontier-month-behavior-20261015.json`,
`frontier-month-economic-audit-20261015.json`,
`frontier-month-behavior-audit-20261015.json`, `utility-choice-20261015.json`,
`frontier-ui-20261015/`, and the exact compressed command archive described in
`evidence/FRONTIER-ARCHIVE.md`. Prior partial runs remain local and are not passes.
