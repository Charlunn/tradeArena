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
