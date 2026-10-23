# Real enterprise NPCs over two natural calendar months

Continues74ce5290199cae90f42a1100ed4528129d668174. This increment adds
acceptance coverage only; no production business code is changed. All inputs,
accounts and evidence are isolated synthetic training data.

## Why this adds coverage

`test_crossmonth_engine` already executes33days with NPCs disabled. Public
forecast horizon tests construct31-day rooms without executing31days. Existing
NPC/weather/quarter/market vertical closures execute3–4days. This acceptance
runs current enterprise NPC arrival/production/risk decisions for33days, from
2026-10-29 through2026-11-30 inclusive,3168real physical15-minute intervals.

Seven representative physical subjects are retained:

| Subject | Covered behavior |
| --- | --- |
| Solar generator | Issued weather, daylight shape, realized delivery |
| Wind generator | Issued drift and realized innovations |
| Hydro generator | Water inventory and constrained dispatch |
| Thermal generator | Operating bounds, commitment and dispatch |
| Direct cement industrial consumer | Real NPC normal/avoid-peak comparison, onsitePV/waste heat, task/output inventory |
| Food-processing customer | A real physical customer, no independent market authority |
| VPP owning that customer | Customer aggregation plus finite lossy battery, counted once |

There are six claimable NPC actors; the dependent customer does not submit
orders. No participant is made human and no policy is replaced by scripted
quotes. Enterprise arrivals, NPC production planning and15-minute risk remain
enabled. A journaled ±0.75MW daily battery instruction is an exogenous operating
input; it does not prescribe NPC trades, prices or fills. All NPC declarations
are selected by the unchanged production policy.

Seed73 and manual stepping are explicit. Industry/generation scales are the
existing representative-room parameters. **Opening user coverage is zero** to
exercise a missing-reference boundary: real NPC trades supply later monthly
references and produce nonzero append-only corrections in both months. This is
a deliberate training scenario, not a proposed production default or an
empirical price/profit claim. Opening records remain frozen; physical supply
and demand do not directly read contract positions.

## Paths and independent checks

1. Uninterrupted live33-day run, normal daily authoritative saves.
2. Same live input with actual `load_room` at Oct31 before month-end close,
   Nov1 after the October close, and Nov15. At every boundary compare all
   component hashes, quantities, cursor and original audit count exactly;
   verify replay does not create new audit originals or rewrite the archive.
3. A fresh interpreter receives only a copy of final authoritative JSON and
   original audit SQLite. It executes complete command replay; finished-room
   checkpoint caches are disabled. Compare its entire business state to live.

Component digests stream every command/order/trade/event, monthly action and
direction authority, all opening records, all3168physical/financial intervals,
asset/task/storage/weather inventory, production/generation plans, published
information, NPC memory/arrival queue/frontier, original and displayed bills,
monthly adjustments/finality, the entire7×33×24position matrix, and every column
of every original audit record. No rounded totals, sampled subjects or repr
fallbacks stand in for complete data. Nested audit JSON is compared as data;
original IDs/timestamps are retained. Only virtual fixture UUID/time are fixed
so independently generated live histories can be compared exactly.

Checkpoint prefixes of physics, interval accounting, original bills, audit
records and prior month adjustments must remain unchanged at finality. Both
months must actually contain nonzero corrections; original+adjustment must equal
final amounts. Every interval checks energy/cash/contract conservation, dispatch
bounds, water balance and battery power/energy/efficiency. Accumulated industrial
task=produced+remaining, quotas, real orders/fills and real applied NPC production
plans are required, not optional counters.

While real NPC planning/scoring runs, guards reject physical future innovations,
future dispatch or full current/future actual factory trajectories. Past revealed
factory trajectories remain permitted. These guards observe the real policy;
they do not substitute its results. Guard calls are recorded in each report.

## Run and evidence

`python scripts/check_long_enterprise.py --output /tmp/NEW-empty-path`

Choose a fresh destination; previous results are never overwritten. Reports,
daily progress, command archives, complete original auditJSONL/SQLite and an
independent-process comparison are retained. The Windows `long-enterprise` job
runs the same program and uploads its raw evidence. Production/startup changes
are absent. The preceding8-process startup experiment is not repeated; its
scripts and historic slow samples remain available and unexplained.

Initial complete run passed replay but failed the new nonzero-adjustment
coverage requirement: ordinary opening contracts resolved all references, so it
had no adjustment entries. The retained coverage-red log explains the stronger
zero-opening scenario. This was an inadequate scenario, not a discovered
production defect. An audit-mutation unit fixture initially used invalid JSON
number `2.`; corrected to `2.0`, retaining the same mutation assertion. Three
acceptance-guard unit tests then passed. Logs are in the adjacent evidence folder.

Final-head CI results will be read back and saved in the local final handoff;
this document is the implementation checkpoint, not a claim that pending CI has
passed. The final local worktree run passed all components including displayed bills
and all5544positions:16401orders,1261trades,3483original audit records and40
nonzero daily corrections; total144.942s. Independent fresh replay34.112s.
Its source manifest identifies the then-uncommitted fixture hashes on baseline
74ce529; it is not mislabeled as final-head CI. Raw local checkpoints and
comparison are retained in the evidence folder. Timings overlapped other
correctness regression work and are not controlled performance measurements.

## Boundaries and next value

Seven-subject correctness is **not**1350-subject monthly load, officeLAN,
real-person concurrency, or calibrated market behavior. Timings describe actual
validation workload, not a controlled performance comparison. This roster has
VPP aggregation but no standalone retailer: full-month fixed-price versus
cost-plus client allocation/profit bridges remain a specific follow-up gap.
Existing1350-subject/four-day retail regressions remain separate evidence.
Historical cold slow samples, including55.247seconds, remain unexplained.
PR20 body is still paused; no merge, release, real funds, production data,
persistent access or security-setting change.

## First Windows correction

Run39946214844 at d532a83 stopped in a guard test before executing the33-day
scenario: the test's `with sqlite3.connect(...)` committed but did not close the
connection, so Windows correctly refused temporary-file cleanup (WinError32).
The connection is now explicitly closed, with cleanup and mutation assertions
retained. Investigation also proved the shared read-only diagnostic `evidence`
reader left its connection open; a new lifecycle test fails on that old helper
and passes after explicit `closing`. This changes only test/diagnostic resource
handling, not production database settings or business semantics. Nine targeted
guard/observer tests passed. Full failed Windows logs and the lifecycle red test
are retained here. The preceding CI is not cancelled or presented as passed.
