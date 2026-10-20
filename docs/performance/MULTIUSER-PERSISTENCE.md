# Multiuser persistence milestone (2026-10-20)

Dependency: draft PR19 at b4e7c9642f4e4c0718ce483bd19920d7866c404e.
Independent branch: perf/multiuser-persistence. No merge/deployment authorized.
Only disposable synthetic accounts, rooms and HTTP clients are used.
AGENTS.md and existing opening/restore/performance evidence were read. Neither
repository nor workspace contained readable .agents/skills. Historical Windows
latencies and month replays are context, not the current baseline.

## First measured milestone

Current 1350-entity, six-member, three-wave run at b4e7c96 (Linux/Python3.12.14):
24 normal requests: p50 1.081s, empirical p95 2.548s, max 2.610s.
Eight requests during a deliberately held four-second SQLite IMMEDIATE write
transaction: p50 4.777s, max/p95 6.375s. SQLite append waited3.837s with roughly
0.007s aggregate append-thread CPU; normal append total was0.009s. This establishes
SQLite writer contention as a tail amplifier, not as the cause of all normal
latency or proof of physical disk latency. Normal JSON writes total0.399s and
room saves0.756s across the normal waves. Direct cold replay took14.154s.
Initial evidence: evidence/multiuser-20261020/baseline-initial.json.

Reproduce with scripts/benchmark_multiuser_persistence.py --output NEW_FILE.
The probe records every request, global lock acquisition wait, JSON writing,
SQLite append and save wall/thread-CPU times, fresh login, duplicate receipts,
complete economic-state digest and independent cold command replay. Six member
POSTs race with a login and an overview GET. It uses a real SQLite write lease,
not sleeping inside mocked business code. Percentiles are small empirical samples,
not population latency estimates or office LAN acceptance.

The refined paired probe also times candidate copying and places a retained
outbox observation in the archive. Its cold-restore writer lease begins exactly
when restore reaches indexing, so replay duration cannot expire the lease first.
Every version creates its own fresh archive; fingerprints are never bypassed.
Concurrency order can differ across runs: each run must replay its own commands
exactly; cross-version comparison must distinguish invariant final quantities from
arrival-order-sensitive event IDs.

## Selected implementation boundary

Bound synchronous lock waiting for the derived decision index after durable JSON
publication; retain the complete durable outbox on deferral, acknowledge only the
exact inserted IDs, and preserve pending records through cold restore. Ordinary
annotations and reads retain their current semantics. No async worker, WAL mode,
synchronous setting change, relaxed persistence, response-before-archive commit,
economic-policy change, cache-as-authority or engine-compatibility bypass.

Follow with real-SQLite contention/failure/retry/restart tests, the same paired
HTTP workload, browser flows, exact replay and final complete CI. Preserve all
baseline outputs. Normal state-copy/projection tails, underlying slow disk commits,
full cold replay CPU and actual office network/many-human acceptance remain open;
this milestone must not be described as solving overall performance.

Refined baseline (benchmark-only commit3eaa72d, business source identical to
b4e7c96): normal p95 2.423s, contested max6.339s; cold replay13.917s and
replay with a writer lease at indexing17.658s. Under contention, observed room
lock wait reached3.272s and management lock wait4.298s. Normal candidate copies
sum3.942s versus0.600s total saves and0.009s index append: ordinary state-copy
latency is separate and remains a clear follow-up. Each baseline replay and all
receipt/action/evidence-ID checks passed.

## Sequential Linux paired result

Pinned original b4e7c96 and index candidate b218a7d ran sequentially, with no
other test process running. Six distinct virtual members, three normal waves
(24 requests) and one eight-request contention wave, 1350 entities and136 already
committed physical intervals. Candidate business files match c37cec5.

| Sample metric | Original | Index candidate |
| --- | ---: | ---: |
| Normal empirical p95 | 2.394s | 2.443s |
| Contended max / empirical p95 | 6.085s | 2.785s |
| Maximum contended SQLite append | 3.736s | 0.052s |
| Direct cold replay | 15.112s | 13.662s |
| Cold replay with writer lease at indexing | 18.237s | 13.334s |

Financial/physical digest matched across versions; both replayed their own full
command streams exactly. Arrival order can legitimately differ. Receipts consumed
one action per accepted request and duplicate retries consumed none. Candidate
retained six pending originals after the contended wave and one on contended
restore, then reconciled exactly once; the original waited for indexing instead.
These are small observed samples, not statistical confidence intervals. Ordinary
latency did not improve, and no cold replay CPU speedup is established.

An additional profile identified candidate-copy CPU work, especially Market.
An isolated atomic-event-copy experiment (9a54ab4) retained alias/cycle isolation,
but normal empirical p95 was2.370s versus2.394s and p50 worsened. This does not
establish useful ordinary-request improvement; that implementation was withdrawn.
Its evidence and profile are retained as explicitly unadopted experiments.

The final benchmark additionally measures authenticated HTTP cold launch:
initial202 response, a second login during replay, ready200, and exact equality
with the archived economic state. Windows CI runs original and candidate
sequentially with the same final probe and pinned dependencies. This is still a
short136-point live archive, not a month-long cold-start result.

Completed focused checks:24 existing persistence/receipt/clock tests and3 new
real-SQLite outbox/receipt/restore/ack-ID/failed-publication tests. Final complete
regression, browser and Windows paired results remain pending at this checkpoint;
PR20 records the exact final source, CI and evidence when complete.

## Browser finding in first candidate CI

Run39397582326 at1f27376 passed its20 focused tests, mixed-company/retailer
browser journey and sequential Windows performance job. The NPC-evidence browser
journey failed: automatic panel loading overlapped the explicit report refresh;
a later successful report response hid the evidence immediately after its button
was clicked. Both report HTTP responses were200. The failure text and service log
are retained. Final regression was still running when this finding was inspected.

The repair accepts only the latest report response, keeps evidence visible only
while its exact original record ID remains in the accepted report, and closes
stale evidence when that ID disappears. Annotation selection is tracked separately
from the visible evidence record. Four deterministic response-order tests pass;
all61 JavaScript checks pass locally. The original browser visibility assertion
is retained without retrying clicks or extending its timeout.

scripts/verify_process_restart.py additionally launches a genuinely fresh service
process over a disposable archived1350-entity world, measures readiness/login/202
and eventual200, checks account-owned positions and the exact cursor, confirms
archive bytes unchanged, then independently replays and verifies the complete
economic digest after shutdown. It is not an OS filesystem-cache-cold measurement.

## Completed pre-final checks

Local Python:294 tests passed in692.515s. JavaScript:61 checks passed across10
files. Fresh-process probe at9facffb:1350 entities/136 points, health readiness
0.112s, member login0.045s, first overview202 in0.043s, teacher login during
replay0.046s, eventual ready200 at17.298s. Positions/cursor matched, archive SHA
was unchanged, independent full replay digest matched. This is one local virtual
process, with warm OS caches; not LAN or a general startup percentile.

First Windows sequential pair at1f27376 also passed: normal empirical p95
5.180→4.899s, contended maximum8.287→4.876s, contention-at-index cold replay
24.517→21.774s. Initial cold-cache202 was about0.015s in both; ready200 was
21.917→21.993s. Financial digests and exact replay matched. Ordinary/cold replay
latency remains significant. See windows-first-*.json.

First Windows full suite finished294 tests in687.051s with0 assertion failures
and1 teardown error (new test's raw sqlite3 writer was not explicitly closed).
SQLite's connection context manager handles transactions, not connection closure;
the fixture now uses contextlib.closing. All3 contention checks pass after this
fix in2.528s. No cleanup failure was ignored. Windows JS was skipped after the
Python error; final-source full CI must still pass. Failure log is retained.

The four report-race checks were independently run against PR19's original JS;
they fail there and pass after the targeted UI correction. No browser assertion,
click retry or timeout was weakened.
