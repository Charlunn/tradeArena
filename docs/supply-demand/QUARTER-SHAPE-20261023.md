# Own issued 15-minute shape in NPC risk calculations

Quarter here means one 15-minute delivery interval (0.25h); it does not mean a
calendar quarter. This increment continues accepted79d4647 on PR20. All data and
accounts are isolated simulations. No merge or deployment is authorized.

## Red test and cause

On seed73, room start/issued step40, delivery2026-10-30 hour18, solar generator
`gen_solar_001` knows its own four availability estimates are approximately
[-0.175548,-0.009760,0,0]MWh (negative denotes export). The existing rounded
hourly plan is-0.1853MWh. `npc_controller._declaration` previously allocated this
meter estimate equally to four intervals, although settlement evaluates each
interval independently and hourly contracts really do split equally. This
invented generation after sunset. Industrial self-consumption shape was also
lost. Both integration tests failed before production edits; see the retained
baseline-red.log. An additional retailer-mode test initially omitted its required
rate fixture field; its error is retained and the complete fixture corrected.

## Small change and retained rules

`PhysicalWorld.forecast_meter_points` uses own industrial/client issued net
load, solar geometry/cloud or wind drift, and owned capacity. Dispatchable hourly
plans remain flat; no unknown dispatch trajectory is invented. Retailers/VPPs
aggregate each represented client once. Generator plans retain their existing
multipliers. `planned_battery_points` projects the held power setpoint through
current own stored energy, headroom and efficiency: power/energy constraints can
end charging/discharging within an hour, rather than spreading finite energy
into later intervals. Forecasts remain conditional on grid acceptance.

`TrainingRoom.planned_meter_points` preserves the exact existing hourly plan.
The single-sign own supply/client curve is scaled to its existing rounded hour
total before storage is added; known zero solar intervals remain zero. This
also handles aggregate clients whose individual rounded hour totals sum to zero:
an extra red test caught an initial largest-interval residual adjustment creating
a negative interval in a subprecision positive load. The regression is retained
and corrected. Mixed-sign VPP intervals are not scaled by a potentially near-zero
net hourly sum; only floating-point summation is reconciled after storage. `npc_controller` multiplies the four
known meter estimates by the existing scenario load factors. Scenario weights,
price beliefs, contract/cash equal allocation, action budgets, order/position
limits and precision are unchanged. Lightweight adapters with only hourly plans
keep an explicit flat fallback; real TrainingRoom always supplies the shape.

No future random draws, physical proposals, undisclosed faults, future dispatch
or actual meters are read. Current weather vintage and owned schedule/inventory
are the information set. Existing explicit climatology outside the supported
forecast horizon remains an estimate, not an invented released forecast.

## Deterministic decision and settlement experiment

`scripts/check_npc_quarter_shape.py` runs seed73 sunrise7 and sunset18 separately,
using the accepted source and current source. Each submits the proposed solar
sale against explicit industrial test liquidity, advances all288 intervals,
checks energy/cash/contract conservation and independently replays its own
compatible archive. `compare_npc_quarter_shape.py` asserts identical hourly
plans, opening contracts, known availability, actual physical meters, scenario
probabilities/prices and all other observation inputs. Different decisions are
intentional, so cross-version bills are reported rather than forced equal.

Initial local contrast (current dirty checkpoint identified by fingerprint):
- Sunrise: same-0.0949MWh, old four equal intervals versus[0,0,0,-0.0949]. Sale
  0.086→0.023MWh; actual day bill-5315.69→-5312.30yuan.
- Sunset: same-0.1853MWh, old four equal intervals versus approximately
  [-0.175540,-0.009760,0,0]. Sale0.185→0.043MWh; day bill-5319.51→-5313.17yuan.

Negative bills are generator revenue. Smaller sales in these examples reduce
realized revenue: this is not a profitability improvement claim. The decision
uses the available risk information, not future realized prices. Comparing two
objectives built from different meter assumptions is not proof of optimality;
the experiment also scores the old flat-policy quantity against the *same new*
observation and checks that the new bounded choice has a lower objective there.
No coefficients or quotes were tuned to produce a desired price/outcome. The
bounded candidate solver is still not a global continuous optimizer.

## Validation and boundaries

The new tests cover sunrise/sunset, zero PV, flat industrial/dispatchable plans,
wind drift, target hours/dates, generation multipliers, retailer cost-plus/fixed
modes, VPP aggregation, finite battery boundaries, hidden future information,
action exhaustion and real fill/delivery/settlement/replay. The existing Windows
workflow additionally runs all Python/JavaScript, five browser journeys,
three retained live pages,1350-entity two-mode four-day cross-month markets,
concurrency/duplicate receipts/outbox/restart and historical cold controls.
Final exact-head results and artifact checksums are recorded in the PR after CI;
a workflow definition or pending run is not itself a pass.

Browser plugin not available; existing sandbox-enabled Playwright is used on
Windows. No frontend or navigation changes in this increment. Actual office
LAN, real multiple people, month-sized cold recovery and empirical calibration
remain unaccepted. Historical cold-restore adverse samples remain unexplained;
this business change does not resolve overall performance.
