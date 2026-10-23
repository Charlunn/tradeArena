# Supply/demand foundation: first bounded storage closure

This is isolated simulated training, not a calibrated Qinghai model or real
trading. Work continues from PR20 `2efe7216cfd92b6e774ae7b9df5ab0b81ca5e584`;
PR19 remains its unmerged dependency. No production data or accounts are used.

## Existing authority and remaining model gaps

| Layer | Existing behavior | Remaining boundary |
| --- | --- | --- |
| Physical supply | Sequential three-node DC cost dispatch; wind/solar weather; thermal ramp, minimum output/up/down and faults; hydro water/ramp inventory; explicit shortage, spill and dump | Synthetic fleet/cost/weather assumptions; no calibrated provincial assets, optimal commitment or water valuation |
| Demand | Industry fixed/flexible schedules, production task inventory, plan changes, curtailment, onsite PV/waste heat, retailer/VPP client ownership | Calendar/weather demand sensitivity is not a calibrated industry model; task units are teaching abstractions |
| Storage | MW power and MWh inventory limits, charge/discharge efficiency, one physical battery meter, no simultaneous charge/discharge | No optimized multi-period dispatch or promised future grid availability |
| Contracts and accounts | Contracts transfer exposures/cash; physical dispatch does not read contract positions; interval meters and clearing-pool cash balance | Existing simplified training settlement and recovery rules remain in force |
| Enterprise decisions | Own forecast/positions/working orders, public forecast vintages and notices; bounded expected-cost/tail-risk hedge selection | Synthetic risk/scenario probabilities and weather price-response coefficients, not fitted behavioral probabilities or market price forecasts |

Physical intervals are 15 minutes (`dt=.25` hours), dispatch in MW and meters in
MWh. Enterprise plans/contracts are hourly MWh. Physical/public prices are
yuan/MWh; matching/settlement internals use yuan/kWh with explicit `*1000` cash
conversion. Positive account meters consume electricity, negative meters supply
it. VPP customer meters appear once; the VPP account aggregates those meters and
its separate battery meter rather than creating another physical customer.

## Located defect and implemented increment

Actual storage delivery already enforced energy limits, but
`TrainingRoom.planned_meter_hourly` previously added the current battery MW
setpoint to **every** future delivery hour. An empty battery could therefore
appear to supply another MWh in each D+2 hour; a full battery could invent
charging demand. The UI called this an assumption, but it was not a physically
feasible inventory assumption and could distort the enterprise hedge direction.

`PhysicalWorld.planned_battery_hourly` now projects the current held setpoint from
the next uncommitted quarter through the requested hour, respecting own energy,
headroom and efficiency. Earlier projected charge/discharge uses the same finite
inventory. This reads no future actual dispatch/weather/random draws and mutates
no physical state. Grid shortage, spill and later plan changes can still reduce
execution, so the display describes a projection rather than a guarantee.
Existing market declaration limits and physical dispatch rules are unchanged.

For seed73's small roster, holding discharge at -1 MW exhausts the battery before
D+2 noon. The corrected VPP exposure produces a **buy** hedge of0.062 MWh at
0.0863 yuan/kWh, matched with an allowed hydro sell. The unhedged remainder is
less than0.001 MWh; contract matching leaves physical history unchanged. The
three-day simulated session reaches delivery and settlement, then independently
replays with the full state digest equal. These are deterministic test inputs,
not a general recommendation or a claim about inevitable market prices.

## Verification evidence

Seven inventory/efficiency/planning tests fail on the untouched PR19 source and
pass with this change. The initial new integration fixtures had one incorrect
method keyword and a scarcity contrast whose surplus baseline had already shut
thermal generation down; the final fixture uses identical disclosed stress
controls on both sides, keeping normal thermal supply online before the forced
outage. Failed logs are retained, not counted as passing results.

The13-test focused suite passes: eight storage tests (including the full
decision→fill→delivery→settlement→replay chain) and five seed73 contrasts:
baseline balance, light-load surplus, scarce supply under the same stress
inputs, cloudy forecast error, and storage charging response. They check energy,
cash/contract conservation, inventory losses, no duplicated customer meter, no
future actual reads and allowed quote/order execution. They do not encode a
universal shortage→price increase rule.

Reproduce:

```sh
python -m unittest tests.test_storage_planning tests.test_supply_demand_scenarios -v
node tests/browser_storage_planning.cjs
python -m unittest discover -s tests -v
```

Logs are in `../performance/evidence/cold-20261023/`. At the initial checkpoint,
13 focused Python tests and61 JavaScript tests passed; full Python and Windows
CI remained running/pending. Local browser launch was blocked by the execution
image's Chromium SUID sandbox setup; its log is retained and sandbox protection
was not disabled. Windows CI includes real rendered storage plan save and24-hour
exposure verification at1440px and390px after starting a fresh fixture service.

The first complete local regression then ran307 tests in671.508s with one
failure: an old HTTP assertion required+1 MWh charging in every future hour,
even after the battery fills. That assertion is replaced by an independent
finite daily charging-energy budget (including pre-delivery charging), hourly
power bounds, corresponding exposure changes, unchanged forecast/declaration
limits and immediate inventory, while retaining the original actual next-quarter
meter and account-ledger checks. The expanded14-test focused suite passes.

The first Windows browser assertion also exposed a fixture scale difference:
the rendered fixture owns50 MWh, so its -1 MW plan legitimately still contributes
at the start of D+2. The test now uses the UI's actual owned discharge limit and
first proves inventory is exhausted before D+2, then retains the full24-hour
comparison at both widths. First failures and screenshots remain in
[CI39912360403](https://github.com/Charlunn/tradeArena/actions/runs/39912360403).
These corrections implement the new physical assumption; they do not waive
inventory, energy, price/order, actual-delivery or replay assertions. Final full
and browser results are recorded in the PR's latest exact-head CI checkpoint.

The Linux complete rerun at9682b21 passed307 tests in684.873s. Its Windows
desktop storage case also passed; a second, narrow, independent same-account
page timed out waiting for initial data, which arrived roughly30 seconds later.
The eventual screenshot has correct storage values. This is a separate real
multi-session latency observation, not evidence of a storage arithmetic defect.

That multi-session scenario remains a required regression: the test retains
the administrator and both member pages, the original30-second wait and all
24-hour numeric checks. It now captures browser request/connection timing and
fixture-only server-entry/exit timing, without logging authorization headers.
No responsive case is replaced by closing the other page.

One independently reproduced connection-capacity gap was found: the existing
server's standard accept backlog is5. With the accept loop deliberately paused,
only7 of24 isolated loopback connects completed in0.5s. A backlog of64 allowed
all24 connects and their subsequent real HTTP responses (one regression passed
in0.034s). `ArenaHTTPServer` now supplies that bounded queue to the actual CLI;
authentication, bind address/port, room locks and economic execution are
unchanged. This test proves burst capacity, not the unique cause of the earlier
30-second browser delay. Windows multi-page timing must confirm the behavior.
The original HTTP benchmark uses the actual selected source's listener class,
falling back to its original standard listener for old source checkouts.

The9682b21 Windows full-regression job completed successfully:307 Python tests
in1069.561s and61 JavaScript tests, zero failures/errors/skips. Its overall
workflow still failed the distinct narrow multi-page snapshot wait; those full
passes do not override that failure. The listener follow-up adds one independent
accept-burst regression (total308 Python tests) and retains the existing real
multi-page browser assertion for final verification.

## Next model closure

Continue the existing cold-restore investigation alongside business work. Next
extend an explicitly issued supply/demand observation through enterprise
exposure and decisions, with known asset/industry parameters and forecast error
contrasts. First define information release, units, temporal boundaries and
uncalibrated assumptions; retain existing contract/energy independence. Long
sessions, multiple real people and the actual office LAN remain separate
acceptance work, not covered by this increment.
