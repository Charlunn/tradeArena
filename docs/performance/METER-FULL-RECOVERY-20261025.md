# Full regression and matched month recovery after forecast reuse

Status: completed locally. Tested production source is `daa72ce51d8e5e8421bd3abf18022c1effec3eb8` (engine fingerprint `d9f450327328d1e9b6550ed0ca52d3317804c6dea5ba3e66539ef1d6525aded4`). The 19-commit baseline, its bundle, previous branch/archive and all prior timing samples are preserved. No Actions/rerun/push/paid resource/PR body edit/merge/release/security changes.

## Gate and scope

First confirm no same Python/Node tests are already running, then run `python -m unittest discover -s tests -v` and every `tests/test_*.cjs` serially with Node, matching the repository's full regression file selection. JavaScript state/transport tests do not render a browser. Existing browser SUID-helper failure and `/proc/5837/environ` denial are not retried or bypassed. The month build/probes are gated on successful complete Python and JavaScript results. Failure preserves logs and prevents long work; fix/regress before continuing.

Python3.12.14 with numpy2.2.4/scipy1.15.3; Node24.19.0; Linux6.18.55/glibc2.41, AMD EPYC9V74, cgroup CPU quota4/memory16GiB. `comparison-plan.json` records current machine/boot identity, quotas and thread-variable settings without changing them. This is not Windows CI (whose interpreter/Node versions differ).

## Comparison design

Reuse previous verified *business inputs and originals*, not earlier elapsed times as current paired controls. Earlier B1/B2 do not record boot identity/thread environment, so strict equality of all measurement conditions cannot be established from their evidence. Their observations remain historical context only.

The old source is an isolated detached worktree at `2a3d86bc5d9d79c12daaef5fd95af532117c3e85`, engine `c3e08332722d590c9737d96896bcc73c7160f6c9cb2f27ed36b0bf94f5022efe`. It is engine-identical to the preserved prior B build. Generate a fresh new-source compatible month using the exact same fixed-input builder, SHA256 `b3efe09e7272a2872ac66adb2c325daa130cdf5510f54cc8ef02c2fad043088f`, and archived `fixed-inputs.json`. No archive header/fingerprint rewrite or compatibility exception.

Synthetic workload: 1350 mainly NPC actors, one inactive human seat, seed73, fixed hash seed0, manual clock, October1–31, quantity multiplier30, stock enterprise attendance/planning/matching, ordinary daily saves, default cost-plus. Identical constructor, command recipe, published forecasting inputs, audit UUID/time and management fixture. Fixing audit/session nonces does not change economic RNG or forecast/policy. Preserve day16/day31 checkpoints. Compare every record in 21 business categories, complete room JSON except naturally generated engine fingerprint, all audit fields/IDs/order, physical SQLite bytes, management bytes and complete published-forecast output hashes before any timed restore.

If equivalent, run the minimal contemporaneous pair: new then old, one fresh-process day31 authenticated HTTP restore each. Same unchanged detailed observer, source routing assertion, warm OS pages after independent copy/SHA preparation, identical complete index/outbox state, same .5s wait after each response (not absolute fixed QPS), same 1800s/8GiB probe bounds. Parent watchdog2000s; neither limit is a user-approved latency acceptance line. No CPU/solver/security changes or cache flushing.

First usable authenticated HTTP time and load CPU/memory are separate from subsequent full state-hash and audit validation time. `.response_bytes` in raw helper outputs is ASCII JSON reserialization size, not HTTP wire size. Nested/cross-thread stage timings must not be summed. One paired sample per source cannot establish significance or a general end-to-end gain; the prior hot-query ~30% reduction must not be extrapolated to recovery.

## Results

Complete Python: **421 passed**, exit0, 968.893s. Complete JavaScript selection: **11 files / 63 tests passed**, no failures/cancellations/skips. Initial auxiliary aggregation expected TAP only, while Node24 emitted Unicode spec summaries. Every Node process exited0; original logs/exit codes were retained and summaries recovered without rerunning tests. The stale progress file briefly looked like a Python exit wait; direct process inspection corrected that. This was a report-parser issue, not a product regression.

New-source month generation completed: day16 and day31 all21 business categories equal old originals; full room archives differ only in naturally generated engine fingerprint; all audit fields/IDs/order and physical SQLite bytes equal (52165/63417 records). All5079 published forecast outputs equal. Both HTTP probes completed and passed all21 replay business categories, terminal-state rejection invariance, unchanged source archive and complete original audit checks. No unexpected product regression failed.

| Sample | HTTP usable s | Load wall s | Load CPU s | Load peak MiB | 202 polls | Post-HTTP validation s |
|---|---:|---:|---:|---:|---:|---:|
| old1 | 868.823 | 867.412 | 869.457 | 1597.59 | 1414 | 136.820 |
| new1 | 859.371 | 858.298 | 860.341 | 1591.91 | 1400 | 136.285 |

Observed HTTP difference old-minus-new 9.452s (1.09%). Load CPU difference 9.116s (1.05%). This is n=1 each, one synthetic month, same-session new-then-old order, not a statistically established/general improvement. Earlier hot-query ~30% is not the recovery result. No further timing samples are added.

Inclusive NPC drain 620 calls: old477.858s/new470.078s, difference7.780s; physical propose2976 calls: old62.119s/new62.123s. Stock tick1736 and export preparation1738 calls, daily open31 and settlement31 are unchanged. Each source decoded the archive once (~0.010s) and appended no new indexed decisions during finished replay. These observations support a small change concentrated in NPC work, without summing nested spans or asserting causal certainty from one pair. Cold replay still takes about14.3minutes in this deliberately full-replay workload, so overall recovery is not solved.

Same machine boot/host was rechecked after the pair. All sampled quotas remained CPU4/memory16GiB; this does not rule out host scheduling noise. README-recommended `node --check static/app.js` and `static/room.js` also passed, separately from the63 control-flow tests.


## Evidence and boundaries

Root `/workspace/tradeArena/tmp/meter-full-recovery-20261025/`: full logs, exact regression conditions, comparison plan/controllers, generated compatible checkpoints, original-input references, sample request durations/counts, full-record hashes and raw indexed audit. Final manifest, cumulative bundle and CRC/SHA readback will be saved after completion. Previous old archives and evidence remain untouched.

This workload is not real 1350-human concurrency, office LAN, Windows/browser UI acceptance, both-retail-contract month load, or real-world calibration. No remote CI runs. Historical slow-start outliers and ERR_NO_BUFFER_SPACE remain unresolved unless this experiment produces direct explanatory evidence; passing correctness alone does not resolve performance.

## Architecture and supply-model planning during the wait

Current measured cold recovery is server-side replay/NPC dominated. `load_room` re-executes top-level commands, including stock tick/NPC/physical computations; it is not merely applying stored fill events. Browser already executes UI state, input checks, pending-request deduplication and transport handling; a native desktop wrapper would not remove server replay. Visible-data filtering/charts/what-if previews are candidates for bounded client work, with server revalidation; matching, physical delivery, bills, original audit/outbox, receipts and hidden NPC state remain authoritative on the server.

An optional **finished-only** checkpoint path already exists in `server.load_room`; this full-replay fixture intentionally does not enable it. In-progress restore is primarily command replay. A consistent server checkpoint plus tail replay is a candidate requiring full physical/inventory/accounting/outbox/version equivalence and fault-recovery acceptance, not an implemented in-progress capability. No architecture change is started.

Supply-model facts, assumptions, missing data, unimplemented capabilities, minimum1.0 scenarios and a bounded next temperature/cooling candidate are recorded separately in [MODEL-1.0-SCOPE-20261025](../supply-demand/MODEL-1.0-SCOPE-20261025.md). The proposed2–4/6–10week windows are conditional planning budgets, not promised release dates.

## Final preservation

Production source remains exactly the tested `daa72ce` tree, fingerprint `d9f450327328d1e9b6550ed0ca52d3317804c6dea5ba3e66539ef1d6525aded4`. The final save commit only adds this report and the supply-model planning document. Old c3e083 archives still require their original code, including the preserved2a3d86b detached reference worktree. The prior19-commit bundle remains intact. Final exact commit, cumulative bundle prerequisite/heads, source hashes and archive SHA/CRC readback are recorded in the evidence final handoff. New1350 coverage is a finished-month restore with mostly NPC actors, default cost-plus and one inactive human; it is not1350 active midgame continuation, both-contract full-month load or real user concurrency.
