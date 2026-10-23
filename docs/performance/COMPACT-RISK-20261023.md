# Allocation-only NPC risk scoring

Continue25eb31a, keeping the issued15-minute shape, all candidate quantities,
scenario probabilities, price beliefs, canonical settlement arithmetic and
floating-point operation order. No PR description publication is attempted:
the separate PR20 final-body approval rejection remains pending parent action.

## Measured hotspot and small implementation

The previous profile counted1,038,982 `volume_difference_point` calls in a
1350-subject/136-point recovery. Risk scoring uses only total yuan and the
pending-reference flag, but each call constructed a complete audit dictionary.
The candidate uses a private compact-result option in that same canonical
function, returning those two values before allocating unused audit fields.
Actual settlement keeps the full default audit row, unchanged. There is no
second settlement formula, clipping shortcut or coarser meter representation.

No persistent cache was introduced. The existing point-result reuse lives only
inside one `_score_validated` invocation. Its key is `(meter,contract+delta,
contract_value+delta*quote*1000,spot_price)`; subject type, recovery rules and
reference bounds are fixed by that invocation's validated observation. Results
are destroyed on return. A new quantity/observation re-evaluates current values;
weather, generation/production plans, trade cash/positions, stored energy and
clock/day changes cannot reuse a prior observation's result. No room lock,
server durability setting, access scope or publication rule changes.

## Equivalence and allocation experiment

Freeze both the25eb utility implementation (including retailer modes) and its
independent full-row canonical settlement function under `tests/reference/`.
The fixed seed7325 experiment compares every floating-point score/choice field
with exact equality, not a tolerance:1000 observations,2000 score checks and
1000 choice checks, including users, generators, exemptions, zero solar points,
nonuniform intervals, pending references, working orders and retail modes.
Unit tests additionally check mixed-sign meters,1000 full canonical rows,
invalid inputs and real-room updates of weather/step, contract fills,
generation/production plans, battery inventory and crossing delivery days.

Initial local ABBA-repeat microbenchmark (12 samples/source): median0.201259s
full rows versus0.175426s compact (-12.8%). Both make61,983 canonical point
calls. Cumulative shallow return-container bytes28,760,112→3,471,048 (-87.9%);
tracemalloc peak16,428→9,772 bytes (-40.5%). These are different metrics, not
process RSS or a claim that all allocated memory fell87.9%.

Same-machine Linux direct-cold ABBA: baseline15.518/15.812s;
candidate15.821/14.984s. Median15.665→15.402s (-1.68%), within sample variation;
**no whole-restore speedup is established**. The complete command/event/physical/
trade/settlement/cursor digest is exactly equal across all four runs. Each
source's archive/evidence IDs are preserved and independently replay exactly.
The initial Windows cold comparison exposed another fixture nondeterminism:
the one artificial pending original had fresh UUID/time on every block. Fix
only that synthetic trace creation with deterministic UUID/time inputs. Preserve
cross-block ID equality and strengthen the check to compare complete original
record content both across blocks and against the derived index after restore.
Production UUID generation, outbox acknowledgement and canonical records are
unchanged. The actual failed CI log is retained.

The compact allocation/score improvement is useful, but it does not remove the
previous fine-shape model's extra scoring work or resolve the55.247s Windows
fresh-service sample.

## HTTP recovery controls and CI

The existing disposable restart probe gains an explicit source-root selector
and optional instrumentation in a temporary child-service wrapper. Production
server code is unchanged. On one runner,25eb/current/current/25eb fresh HTTP
processes record health/login,202→200 readiness, restoration phase wall/process
CPU/thread CPU, unchanged positions/cursor/archive and independent full replay.
Both versions get the same instrumentation; inclusive stage timers overlap.
An initial raw-digest comparison failed even between two unmodified baselines:
the disposable management fixture generated different room-token hashes in its
assignment command. Retain the failed inputs/log. Fix the synthetic fixture
secret before creating its virtual accounts, only inside TemporaryDirectory;
keep the complete raw digest assertion. No authentication field is excluded,
production Management/security configuration is unchanged and no persistent
access is created or expanded. Random login sessions/password salts remain.
No OS cache purge or forced scheduler/CPU-frequency attribution.

CI retains historical controls and adds source-matched direct ABBA, HTTP ABBA,
exact digest comparisons and the allocation microbenchmark. The paired job
budget increases20→30min to accommodate four additional full process probes;
individual90s recovery deadlines, request deadlines, economic assertions and
three-page browser30s waits remain unchanged. All ordinary full Python/JS,
five browser journeys,1350-entity cross-month retail modes and outbox/receipt
checks remain required. A test definition or pending run is not a pass; exact
final-head evidence is reported separately.

OfficeLAN, real multiple people, month-sized recovery and empirical market
calibration remain unaccepted. No merge or deployment. Historical19.437→37.752s,
40.942s and55.247s slow samples remain retained.
