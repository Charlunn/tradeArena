# Matched local cold metadata experiment (2026-10-25)

Status: completed locally. No new Actions, push, PR edit, paid resource, merge or release.

## Purpose and sources

Test the `world_api.resolve` metadata-read correction with strict engine fingerprints intact. A is `32140b1cd83f2c883677871900780000de8154ab` (unchanged main performance branch); B is `01d445ecfcffd2c664d4927a52bf8180945d82a2`. Only engine source difference is `arena/world_api.py`. Each version normally constructs and saves its own compatible synthetic archive. The original 31-day archive remains unchanged, SHA256 `42d16dd948d851ee6326bb5b470014c6dc18cfbb32401a2285d263fbded95775`. No new-version/old-archive compatibility claim.

## Fixed workload and limits

1350 actors, seed 73, manual clock, 2026-10-01 through 2026-10-31, NPC arrivals/enterprise planning/mixed generation enabled, quantity multiplier 30; one inactive assigned human member, other actors use real NPC logic. Default cost-plus retail contract only. Same constructor, management fixture, 1738 command recipe, published inputs, audit nonce/time and synthetic session nonce. Audit nonce/time controls do not change forecasts, economic RNG or market policy. `PYTHONHASHSEED=0` is explicitly configured in the launcher; auxiliary /proc environment read was OS-denied and not retried.

Fresh service processes, same machine and resource quotas, warm OS file pages after copy/hash preparation. No cache flushing or security/solver changes. Polling waits 0.5 seconds after each response; it is not absolute fixed QPS, and request counts can differ. Detailed observer is identical in all four primary probes. Per-job 1800s/8GiB bounds are safety budgets, not an agreed latency SLA. Primary sequence is A1, B1, B2, A2. Two day16 continuation correctness probes follow serially and are excluded from day31 performance statistics.

Environment: Linux 6.18.55, AMD EPYC 9V74, cgroup CPU quota 4, memory 16GiB; Python 3.12.14, numpy 2.2.4, scipy 1.15.3. Fresh process does not mean cold disk cache. Browser launch with sandbox enabled failed on the installed SUID-helper configuration; no settings were changed.

## Equivalence evidence already completed

`equivalence.json`: 21 full-record business categories match at day16/day31; full room archives differ only in naturally generated engine fingerprint. Both SQLite files have identical physical bytes at each checkpoint. Complete audit rows (all fields/IDs/order) match: day16 52165 records, day31 63417. All 5079 observed published forecast outputs match. New A final room JSON is byte-identical to the preserved original 31-day room JSON; prior timings are not reused because the controlled audit SQLite contents differ from the earlier baseline.

Verification is performed after the first useful authenticated HTTP response. `.response_bytes` in raw files is the size of Python ASCII JSON reserialization, not recorded HTTP wire size. Nested/inclusive stage timings must not be summed. Original audit files and saved archives are checked unchanged after each primary probe. Day16 probes must resume all 840 remaining stock ticks, generate new NPC orders/trades and daily normal saves, then exactly match uninterrupted final business, full same-version archive and complete audit. They are not 840 real HTTP mutation requests.

## Results

| Sample | HTTP usable s | Load wall s | Load CPU s | Load peak MiB | 202 polls | Large JSON decodes | Post-HTTP validation s |
|---|---:|---:|---:|---:|---:|---:|---:|
| A1 | 895.332 | 893.294 | 895.684 | 1605.30 | 1396 | 1397 | 136.326 |
| B1 | 867.770 | 866.172 | 868.197 | 1591.44 | 1415 | 1 | 137.871 |
| B2 | 860.455 | 859.498 | 861.595 | 1590.88 | 1399 | 1 | 135.495 |
| A2 | 888.152 | 887.098 | 889.503 | 1606.36 | 1387 | 1388 | 136.903 |

All four primary probes passed generation-to-replay equivalence for all 21 categories, terminal-state rejection invariance, unchanged original archive, and unchanged full original indexed audit. A1/B1 and A2/B2 HTTP differences were 27.562s and 27.697s respectively. Mean A/B HTTP was 891.742s / 864.112s (descriptive difference 27.629s, about 3.10%). Both within-version ranges span about 7s. Only two samples per version, one machine, one synthetic month and response-relative polling: this supports the removed repeated-decode mechanism under these conditions, not statistical significance or a universal recovery claim. Old decode spans were 23.087s/23.002s CPU-near-wall, versus 0.0096s/0.0125s new. Remaining CPU load still exceeds 861s in both B samples.

Detailed inclusive B1 stages: stock tick 1736 calls/822.671s; arrival drain 620 calls/475.752s; open_day 31/67.396s; physical propose 2976/61.657s; export-record preparation 1738/38.139s; settlement 31/32.996s. Drain/open/propose/settlement are nested in ticks and must not be added. No DecisionStore.append call appeared during this replay: indexed audit already exists. Actual archive read/decode/reconstruction total is small; command replay dominates. The completed bounded first-day profile below distinguishes risk evaluation from matching after the continuation pair.

Both day16 continuation probes passed. Each restores 898 commands at physical point 1576, then executes all 840 remaining stock ticks with normal daily saves to 2976 points/1738 commands. New orders 39108, trades 21035 and original audit records 11252; final orders 368427, trades 216858, audit records 63417. All 21 final business categories, full same-version JSON archive and every original indexed audit field match uninterrupted generation. Existing audit prefix stays unchanged. Cross-version before/after business matches, and new audit JSONL bytes match exactly. First restored trading window is 2026-10-19 point41 and contains genuine new NPC orders and trades.

A16/B16 HTTP ready was 789.432s/542.354s; continuation including copy/daily save was 330.251s/323.527s. These are single correctness probes with a different (unfinished day16) archive and are not pooled into the month-end ABBA performance results. The larger day16 pending outbox made old repeated JSON decode expensive (170.704s inclusive), but the entire A16/B16 difference must not be assigned solely to that measured span.


## Bounded remaining-cost diagnosis

After all six HTTP restores completed, separate first-day 1350-actor command-prefix probes ran (58 commands, 136 physical points, 59251 orders, 32525 trades). Stock cold replay disables decision recording; these prefix probes also disable it and apply stock export-record preparation per command. Their audit count is zero, so audit-original correctness comes from the full A16/B16 proofs, not this profiler.

Plain prefix wall/CPU: 60.658s / 61.156s. cProfile prefix wall/CPU: 156.352s / 156.956s, with equal full 21-category business state and byte-identical room archive. Observed ratio 2.578, so cProfile is not a low-overhead throughput estimate. Its reported total 287.689s exceeds independently measured 156.352s wall and one native HiGHS callback has self-time greater than cumulative time. Cause is not established; do not attribute the reported callback self-time as real solver cost. Full pstats are retained.

A separate light perf_counter-wrapper prefix also matches all business and archive bytes. Wall/CPU 65.604s / 66.101s (8.16% observed difference from the single plain probe, containing both measurement overhead and possible sample noise). Inclusive scopes: `_score_validated` 1204396 calls/32.392s; `_declaration` 137112/44.322s; factory forecast points 595294/6.514s; matching 59251/0.788s; arrival drain 20/54.239s. These nested scopes must not be summed, nor extrapolated as precise month percentages. This supports prioritizing risk evaluation over matching or index rebuild for the next bounded experiment.

The next minimal candidate is reusing a baseline risk score already computed for the identical immutable observation inside one revision assessment. A test-process-only prototype passed exact full-business/archive equality. It reused 26041 baseline evaluations (2.16% of 1204396 scores), executing 1178355 scores. Wall/CPU 62.934s/63.465s did not beat the single plain 60.658s/61.156s sample. This does not establish a reliable net benefit, and the wrapper prototype was not applied to production. A production change would pass that result explicitly with the assessment, never use a global or cross-state cache, preserve public validation and re-evaluate the rounded replacement quantity. No production change is justified by call counts alone.

## Evidence and reproducibility

Workspace evidence root: `/workspace/tradeArena/tmp/matched-cold-metadata-20261025/`. `fixed-inputs.json` SHA256 `035da60414b9511030fa7541552b36d3d5c34737b3e2bf94c52956a56b780411`. The initial run without an explicitly controlled hash seed was stopped at a saved checkpoint before timing and retained under `A-pre-hashseed-control`; it is not a performance sample. `hashseed-control-adjustment.json` records it. `run-batch.py` and `run-active-checks.py` record commands and job outcomes.

## Replay commands

Use a new output directory; the scripts intentionally refuse to overwrite existing evidence. Preserve the archived `fixed-inputs.json` and run with `PYTHONHASHSEED=0`. For each A/B source separately:

```bash
PYTHONHASHSEED=0 "$PY" "$B/scripts/matched_cold_metadata.py" build --source "$SOURCE" --spec "$FIXED_INPUTS" --output "$NEW/$TAG"
```

With `NEW/A` and `NEW/B` built, compare using `matched_cold_metadata.py compare --output "$NEW"`. Run `probe --source "$SOURCE" --stage "$NEW/$TAG/stages/day31" --output "$NEW/$SAMPLE" --detailed` in A1/B1/B2/A2 order. All invocations use the same interpreter and explicit hash seed. For continuation, use `matched_cold_active.py probe --source "$SOURCE" --stage "$NEW/$TAG/stages/day16" --spec "$FIXED_INPUTS" --output "$NEW/${TAG}16" --detailed`. The archived controllers contain exact original commands and resource guards. Do not manually edit any archive fingerprint to reproduce the experiment.

Business evidence consists of hashes over every record in 21 explicit categories, not sampled summaries. Source plus original command archives can reconstruct those records. SQLite audit originals, deterministic fixture commands, complete request timing logs, source SHAs and all diagnostic samples (including the stopped setup run) are preserved. No prior slow sample was discarded or substituted into the matched timing table.

## Unverified boundaries

Windows, office LAN, real human multiuser load, UI/browser behavior, fixed-price retail variant in this particular 1350-actor month scenario, and full Python/JS regression on the final evidence-only commit have not run in this phase. The previous 26 focused HTTP/authorization/metadata tests exercise the same unchanged production correction. Historical slow cold-start samples and ERR_NO_BUFFER_SPACE remain unexplained. This test is neither a realistic industry calibration nor proof that overall performance is solved.

## Next minimal candidate and acceptance

Code inspection identifies another strictly local candidate: `TrainingRoom.planned_meter_points` obtains `_forecast` for its rounded total, then calls `planned_meter_hourly` during reconciliation, which obtains the same `_forecast` again. Within that one method invocation, reuse the already obtained rounded total and compute the VPP battery-hour term with exactly its current arithmetic; do not introduce any cross-call cache or derive a rounded total from a different summation. The light prefix observed 595294 factory-point forecast calls, so count eliminated calls and time before deciding to retain a change. This is a candidate, not an implemented fix or established throughput benefit.

Acceptance for that separate small step: exact point tuple and hourly total for industrial PV, hydro inventory, mixed generation and mixed-sign VPP/storage; no mutation/query side effects or future information; normal published weather/plan/state changes still affect the next call; unchanged quote/order/fill/billing/audit/replay results in bounded synthetic tests. Retain only with measured benefit beyond observer/sample noise. The current production correction is intentionally unchanged while its full-month evidence is archived.

## Validation and preservation

Four day31 HTTP restore probes passed; two day16 restore-plus-840-tick continuation probes passed; the cProfile/plain, light/plain and test-only-reuse/plain prefix comparisons preserve all 21 business categories and full room archive bytes. Prefix audit is explicitly empty as in cold replay. Previous 26 focused post-fix metadata/HTTP/authorization tests are preserved with logs and engine/config hash readback (`regression-reuse.json`); their production source remains exactly B. No full suite, JavaScript suite, Windows test or new browser UI test was started for these evidence scripts. An initial expected-red run had 4 failures among 12 metadata tests; post-fix 12/12 passed. No later scenario/correctness test failed. Profiler timing anomaly and the unsuccessful reuse proposal remain in evidence and are not hidden.

Original performance branch and all prior local commits remain. Final delivery commit adds only these two diagnostic scripts and this report, preserving tested engine fingerprint `c3e08332722d590c9737d96896bcc73c7160f6c9cb2f27ed36b0bf94f5022efe`. Final exact commit, cumulative bundle prerequisites/heads and SHA256 readback are in the external evidence manifest and final handoff. The evidence ZIP excludes volatile progress and packaging output files to avoid self-changing manifest entries. This is local-only delivery; no new remote CI claim.
