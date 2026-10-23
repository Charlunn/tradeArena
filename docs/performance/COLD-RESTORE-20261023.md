# Cold restore investigation checkpoint

The adverse Windows result is **open**. PR20's last verified head is
`2efe7216cfd92b6e774ae7b9df5ab0b81ca5e584`, original enterprise source
`b4e7c9642f4e4c0718ce483bd19920d7866c404e`. Both draft PRs remain unmerged.
The successful old CI is [39399456912](https://github.com/Charlunn/tradeArena/actions/runs/39399456912).

## Original Windows evidence

The original paired artifact was retrieved and verified against SHA256
`ec6af769b5930814c35f36972fc1fce0298fa79bd7b02e5a56f683f1e6446105`.
Its baseline/candidate JSONs are retained in `evidence/cold-20261023/`.

| Measurement | Enterprise source | PR20 |
| --- | ---: | ---: |
| Uncontended direct restore |19.437410s|37.752201s|
| SQLite append within that restore |0.023690s|0.026310s|
| HTTP cold-cache ready |20.930256s|26.601676s|
| Contended wave slowest request |14.743141s|4.825245s|
| Ordinary request p95 |4.896261s|4.701966s|

The2.62ms index delta cannot directly account for the18.315s restore increase.
The original timers do not expose constructor/start/advance/export/GC costs.
Each source also builds its own concurrent HTTP command arrival order, and the
probe retains live/restored rooms during later restores. Financial equality was
checked, but this was one paired sample, without memory/GC evidence. These are
uncontrolled factors to investigate, **not established causes**. Neither the
ordinary p95 change nor a green correctness job proves a performance improvement.

## Controlled Linux diagnostic

`scripts/diagnose_cold_restore.py` creates six fixed synthetic member assignments,
starts the full1350-subject seed73 enterprise room, advances to136 physical
points, submits24 deterministic orders and saves one genuine unindexed original.
Every replay uses a fresh process and a fresh directory copied from its block's
template; no live room is retained in the replay process. Each source constructs
its own compatible archive; fingerprint checks are not bypassed.

Order is A,A,B,B,B,B,A,A on this one machine with Python3.12.14,
NumPy2.3.5/SciPy1.17.0. All eight replays preserve their archive bytes and exact
evidence IDs. Both sources' commands hash and complete economic-state digest
match. Blocks A1 and A2 rebuild economically identical commands but their
synthetic evidence ID/time differs, so byte identity is within a block, not
across all A blocks. The original raw report's method string says "per source";
the script now describes this more precisely as "within each block".

| Four samples per source | Enterprise source | PR20 |
| --- | ---: | ---: |
| Median wall |13.194387s|12.915142s|
| Wall range |12.728460–13.651509s|12.682867–13.356201s|
| Median process CPU |13.730759s|13.443622s|
| Median start phase |5.441639s|5.364036s|
| Median advance phase |6.321393s|6.213345s|
| Median export freeze |1.268141s|1.248923s|
| Median GC time |0.792365s|0.786780s|

Timers for JSON parsing and GC overlap the enclosing phases; do not add them all
as exclusive stage totals. CPU can exceed wall because numerical solver threads
are included. Peak process memory was added **after** this local diagnostic and
is unmeasured in these eight saved samples, not retroactively fabricated.

This controlled Linux workload does not reproduce a near doubling. It is not
the original HTTP/receipt workload, Windows runner, OS filesystem-cache-cold
condition, month-long archive or office LAN. It does not resolve the Windows
regression. No speculative production performance optimization was applied.

## Next reproducible Windows evidence

The workflow adds eight analogous fresh-process replays on **one** Windows
runner, same pinned Python3.13.5/NumPy2.2.4/SciPy1.15.3, alternately surrounding
the PR20 block with the enterprise-source blocks. Both checkouts are pinned to
the exact historical commits above, independently of the new storage fix.
It captures constructor, start, advance, submit, export freeze, index, process
CPU, GC and peak process memory. `summarize_cold_restore.py` checks matched
workloads and complete cross-source economic replay before comparing timings;
it deliberately has no performance pass threshold.

```sh
python scripts/diagnose_cold_restore.py --source-root BASE --output-dir NEW_A1 --repeats 2
python scripts/diagnose_cold_restore.py --source-root PR20 --output-dir NEW_B --repeats 4
python scripts/diagnose_cold_restore.py --source-root BASE --output-dir NEW_A2 --repeats 2
python scripts/summarize_cold_restore.py NEW_A1 NEW_B NEW_A2 --output NEW_COMPARISON.json
```

Continue matched original-workload repetitions and finer profiling if Windows
still diverges. Preserve the measured contention gain, durable outbox, exact
acknowledgement, idempotent receipts and exact replay. Local/CI synthetic tests
do not constitute actual office-LAN or long-session cold-restore acceptance.

## First Windows diagnostic result and continued investigation

[Run39912360403](https://github.com/Charlunn/tradeArena/actions/runs/39912360403)
at39512ef completed the controlled and original-workload jobs successfully.
This run's new browser fixture failed and its full-regression result must not be
described as a full pass. The storage browser assumed its50 MWh battery would
exhaust at -1 MW before D+2; the screenshot showed a valid6-hour residual. The
fixture now uses the actual owned power limit and explicitly checks exhaustion
before applying the unchanged24-hour zero-extra-supply assertion.

| Windows fixed workload, four samples/source | Enterprise source | PR20 2efe721 |
| --- | ---: | ---: |
| Median wall |19.203237s|19.182202s|
| Range |19.152777–20.815670s|19.013188–19.299837s|
| Median CPU |18.992188s|18.898438s|
| Median start |7.570771s|7.592070s|
| Median advance |9.757085s|9.716674s|
| Median export freeze |1.619338s|1.591886s|
| Median GC |0.293703s|0.298008s|
| Peak process memory range |418,967,552–419,565,568 bytes|419,536,896–420,065,280 bytes|

Every replay and cross-source full economic digest matched. Artifact SHA256:
`5a6fb11b1112adbce70cf8f639df4d93d463bcbf935c95f836def41edebe69e3`.
Comparison and complete phase/GC reports are archived beside the Linux reports.

The repeated original HTTP workload on that runner (source39512ef, whose
default zero-storage-plan economics equal PR20) gave direct20.314→18.728s,
HTTP ready20.100→21.289s, contended slowest7.498→4.204s and ordinary
p953.928→3.983s. All exact-replay/receipt/evidence checks passed; the last metric
again does not improve. Fresh-service-process restoration reached200 in24.949s
with unchanged archive bytes, own positions/cursor and independent replay equal.
Original-workload artifact SHA256:
`74df912343556d7cea77bcf7a8816e2f661d8ca3f64415be3f38b9c133b055bf`.

The original-workload probe now additionally captures constructor/start/advance/
export phases and per-restore GC/process-CPU/peak-memory profiles, preserving its
HTTP request pattern and retained-room lifetime. A local diagnostic of this
instrumentation gave direct13.674s (GC1.067s, peak688,750,592 bytes), contended
13.113s (GC0.802s, peak914,980,864 bytes), and HTTP14.139s (GC1.111s,
peak1,218,019,328 bytes). This confirms the probe retains progressively more
memory than a standalone replay process, **not** that memory/GC caused the
historical37.752s outlier. No stable doubling or root cause has been established;
no speculative backend optimization was applied. Continue original-workload
Windows profiling and repeated matched runs before closing the regression.

At9682b21, another four-per-source Windows fixed-workload block gave medians
19.136362→19.379494s, with all invariants passing. The instrumented original
HTTP workload gave direct20.131→20.127s, process CPU19.812→19.844s,
GC0.546→0.620s, and near-identical corresponding peaks660,246,528→658,948,096
bytes. Contended slowest requests were8.258→4.926s; ordinary p95 was
4.579→4.473s (still no significant improvement claim). The two Windows batches
run on separate machines and must not be pooled as one machine's samples.
No current profile explains the historical near doubling.

The second storage browser attempt passed desktop but found a distinct initial
snapshot delay with multiple same-account pages left open. Its log and failure
are retained; no timeout/physical assertion is relaxed. A separate24-client
paused-accept-loop regression demonstrates the standard backlog's capacity gap;
the CLI's new listener queue64 addresses that measured gap while preserving the
same three-page browser scenario. Detailed client/server timings are added to
test causation rather than assume the old browser delay is explained.

CI concurrency is now isolated per commit and does not cancel older runs when a
follow-up is pushed. This retains the already-running complete regression while
allowing the corrective revision's verification. Job coverage, permissions and
timeouts are unchanged; cancelled/failed earlier attempts remain failures or
incomplete evidence, never final passes.
