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
