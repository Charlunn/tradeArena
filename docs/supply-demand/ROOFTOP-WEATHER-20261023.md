# Shared rooftop PV: issued forecast, own exposure and committed actuals

Continues accepted `c5c9c4535541738467eef2dcd1bc00269e9ed801` on PR20.
This is synthetic training data and an uncalibrated weather/asset model, not a
real-market forecast. PR19/PR20 stay unmerged and no deployment is performed.

## Reproduced defect before changing production code

Two tests fail on the accepted source. In identical constructed seed73 issuance
states at step52, known cloud is0.05 vs0.9 and the published hour13 solar factors
differ (~0.88 vs~0.11 at the first quarter), yet own industrial net forecast was
0.2821 MWh in both states. With zero *current* innovation, actual total grid
demand was also5.746372 MW in both cases. These are isolated interval states,
not a fabricated replayed prefix. The baseline JSON and failed tests are retained
in `evidence/rooftop-20261023/`.

The cause crosses several existing paths: ProductionModel used constant0.8
daylight for rooftop forecasts and a separate day-level random rooftop factor
for actuals; shared industrial forecasts, aggregate customer forecasts, day-ahead
demand, optional NPC production planning and own production summaries inherited
those separate assumptions. Grid solar generators already used room weather.

## Increment and information boundary

- `ProductionModel.onsite_supply` is a pure energy conversion with explicit
  gross MWh, fixed kiln MW, solar factor and duration hours. PV and waste heat
  are self-consumed up to production demand; unused availability is curtailed,
  not an invented grid export. PV availability is bounded by effective capacity.
- `PhysicalWorld` computes four own quarter-hour forecasts from the same current
  issuance as public weather. No future physical proposal, actual production
  trajectory or future random draw is read. Retailer/VPP forecasts sum their
  existing customer meters once. Initial contractual baselines remain frozen.
- Actual rooftop consumption uses the current interval's realized solar factor,
  including realized cloudy-supply effects, alongside the same factor used for
  grid solar availability. It only becomes history when the interval commits.
  A scalar solar factor is stored with the existing physical row; no second
  rooftop/customer meter or large per-factory forecast history is added.
- Day-ahead demand uses those quarter-hour issued factory forecasts (grid MWh
  divided by0.25h gives MW), with its published vintage frozen. Optional NPC
  normal/avoid-peak scoring uses the same own forecasts, not future actuals.
- Own summaries distinguish selected-day estimates from delayed visible actual
  rooftop consumption. Actual quantities follow the existing IoT/delayed meter
  boundary; a forecast cannot populate unrevealed actual telemetry.

Physical time is96 quarters/day,0.25h each. Dispatch/capacity is MW, energy and
contracts MWh, quotes yuan/kWh, public physical prices yuan/MWh and bills yuan.
Effective rooftop capacity follows the existing frozen profile capacity times
the factory load/size factor. The weather drift, profile capacities, variation
and production task units remain disclosed teaching assumptions. Standalone
legacy ProductionModel climatology methods remain for legacy callers/opening
baselines; shared rooms route through the physical authority instead.

## Controlled vertical behavior

`scripts/check_rooftop_weather.py` runs the same seed73 miniature roster through
an enterprise hour13 hedge, one allowed matching fill, three-day physical
delivery, settlement and complete independent replay. Explicit standing test
liquidity is at the configured fusion floor; it is not an endogenous price-
discovery claim. The two input resource factors are0.2 and1.3, with the same
gross industrial task, initial own contract and public weather on old/new source.

| Resource case | Accepted net forecast → corrected MWh | Accepted hedge → corrected MWh | Accepted delivery grid → corrected MWh |
| --- | ---: | ---: | ---: |
|0.2|0.2821→0.3442|0.101→0.163|11.405486→11.699316|
|1.3|0.2821→0.2782|0.101→0.097|11.405486→11.225700|

The controlled quote was0.0849 yuan/kWh in all cases. Corrected delivered own PV
was0.087361 vs0.560977 MWh. Daily bills changed2024.93→2074.04 yuan and
2041.78→2015.63 yuan respectively. These describe this fixed input and liquidity
case; no universal weather/shortage→price/profit law is asserted. Contracts never
mutate already committed physics, all point meter/contract/cash balances hold,
and each version's full live/replay digest agrees.

Local initial behavior reports were generated in the uncommitted engine
worktree above c5c9c45; their engine fingerprint identifies that checkpoint even
though Git HEAD still reads c5c9c45. Final CI regenerates reports against exact
committed current/accepted sources. Raw failed attempts are retained, including
one incorrectly named broader test module; the corrected28-test suite passes.

## Verification and evidence plan

New tests cover the before/after weather defect, no PV, no resource/zero output,
capacity/self-consumption bounds, night, issued quarter/hour consistency,
cross-midnight target dates, forecast read invariance, detached/frozen vintages,
delayed actual visibility, current forecast innovation/error, day-ahead boundary
and the whole hedge/fill/delivery/settlement/replay chain.

Full Python regression,61 JavaScript tests, existing enterprise/arrival tests,
storage and three-page live-browser regression, and1350-entity four-day
cross-month two-contract replay are retained. New rendered flow:
management login → enterprise workbench → selected-day PV forecast → organizer
clock progression → delayed visible own PV actual → desktop/narrow review.
Browser plugin is not available; the existing pinned Playwright/Chromium workflow
is used with browser sandbox enabled. Local SUID-sandbox environment limitations
from the preceding round are not bypassed; Windows is the rendered test target.

The historical performance pair stays pinned to unchanged-economics sources
b4e7c96 and2efe721, preserving the strict cross-source financial digest check.
The current weather model gets an additional full-roster multiuser probe with
strict own exact replay, receipts and original-evidence checks. Its intentional
physical/economic change is checked in a separate matched-input behavior report;
new/old bills are not required to be identical.

Final pass/fail counts, exact head and artifacts are recorded in PR20's latest
CI checkpoint. Initial local23-test and10-rooftop suites passed; expanded28-test
suite passed. Full and browser checks remain pending at this document checkpoint.

The historical cold-restore outlier and same-source22–41s variance remain open.
This model correction is not a cold-restore speedup. Actual office LAN, multiple
real people, month-sized cold recovery and real-market calibration remain
unaccepted. No existing archive compatibility guard is relaxed.
