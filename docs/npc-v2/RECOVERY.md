# NPC enterprise recovery checkpoint

## Final candidate acceptance: 2026-10-14 23:53 UTC

Runtime a44985e41ec3f949ae2535e9698e49e977bf0189d4001ee3b11b65e111de4103
completed a fresh 1350-entity, 1040-trading-seat, 31-day run (2976 points) and
independent authoritative replay: 344722 orders, 233995 trades. Events, actor
states, production plans and both selected monthly statements matched exactly;
the original archive remained unchanged. Run/save took 702.124 seconds, replay
693.237 seconds; peak replay RSS 1846988 KiB (about 1.76 GiB).
Historical monthly action audit: 763 actor-months, maximum 200 of 700 actions,
zero over-budget actor-months and zero invalid order quantity/price bounds.
This does not mean the 700-action boundary itself was exercised by this month.

The cross-month forecast-horizon defect was fixed and independently reviewed.
Actual final-runtime Chrome verified far-date graceful degradation, near-date
forecasts, and a separate member's 10 MWh sell submission and cancellation at
400 CSS px: quota 700→699→698 and pending volume 0→10→0. The current manual-clock
fixture is not presented as an autonomous timed-room acceptance; the earlier
849565 timed-room/settlement/Excel evidence remains pinned to that version.

The scoped NPC foundation implementation, defect fixes, exact-runtime month
run/replay and bounded UI checks are complete. This is not a release acceptance:
real Qinghai calibration, new Windows portable packaging and integration/merge
remain outstanding. The 30x fixture, attention mix and weather coefficients are
synthetic assumptions. NPC policy and completed-room cache remain opt-in.
The measured 849565 cache hit took 72.342 seconds and peaked about 2.35 GiB;
it is not a measured a44985 cache hit and is not enabled by default.
See evidence/final-boundary-month-replay-20261014.json,
evidence/final-boundary-economic-audit-20261014.json and
evidence/final-boundary-ui-20261014/README.md.

Historical checkpoints below are retained as history only.

## Latest checkpoint: 2026-10-14 07:04 UTC

The corrected current fingerprint `8e2016b0bceb20ce1a17dda39d76cc74760951206a622bc0ce2252e09570f2c4` completed a fresh synthetic 1,350-subject October run and a separate-process authoritative replay: 2,976 quarter-hour points, 350,787 orders and 232,606 trades. Market events, actor-local states, production plans and the two selected monthly statement totals matched exactly. Archive SHA256 remained unchanged. Production assessments selected 541 avoid-peak plans and 593 normal plans. See `evidence/amendment-month-replay-20261014.json`.

Run plus daily archive saves took 702.944 seconds; authoritative cold replay took 725.158 seconds. Peak RSS was 1,857,608 KiB and 1,864,108 KiB respectively (about 1.77/1.78 GiB). These are single-process measurements in this cloud environment, not concurrent browser/server performance or a general hardware guarantee. Cold replay still takes approximately twelve minutes and is an explicit unresolved usability/performance limitation.

This passes the stated deterministic whole-month run/replay checkpoint only. The 30x physical scale remains synthetic. Real-market price-regime calibration, market-behavior evaluation, final UI/fairness acceptance and release readiness are not established. No merge or release. The prior failed baseline result export remains preserved below and is not counted as a pass.

### Prior checkpoint: 2026-10-14 06:40 UTC

The current candidate adds a conservative amendment utility guard on fingerprint `8e2016b0bceb20ce1a17dda39d76cc74760951206a622bc0ce2252e09570f2c4`. See AMENDMENT-UTILITY.md: the old path could discard a cheaper existing hedge without comparing utility. Four defect regressions, 37 combined checks, eight receipt checks, and a fresh 1,350-subject four-day authoritative replay passed. Source is saved through `5a8e46a0777d1d10759bb2cd6949c360c426be29`; evidence through `498a1e7f1d5da3693bfbee4b01184a97c0314ca4`. All fixed-commit readbacks matched.

The previous `cb6ba...` baseline completed its simulation and final archive save (350,809 orders, 711.095 seconds, ending RSS 1,643,480 KiB), but the result writer then failed to serialize production-plan date keys. It is explicitly not a passed full-month acceptance. The failed run and archive are retained. The runner defect was corrected and checked; script remote `1df3544732e14a5cf73625cf65de7e2ea4a45297` readback matched. A fresh full-month run of the NEW fingerprint is now in progress in an isolated worktree. No new-version whole-month replay or final acceptance is claimed.

A bounded actual cloud-Chrome regression of the previous candidate passed; see FACTORY-UI-CHECK.md. Runtime code and assets are fully materialized and remotely preserved. Code continuity is resolved. Current market calibration and final end-to-end acceptance remain unfinished. No merge or release.

### Prior checkpoint: 2026-10-14 06:12 UTC

Own-factory D+2 planning is now an additional opt-in candidate on fingerprint `cb6ba213ac1ff4f2d425d78ebe66b6df3212ab57e6493e8c03a371e1fd0ad97d`. See FACTORY-PLANNING.md for scope: 26 focused checks and an actual 1,350-subject four-day run/replay passed; 41 shift decisions and 67 normal decisions were recorded. This is partial production-planning coverage, not final whole-month/UI or market-calibration acceptance. Source is remotely preserved through `16892dc6d41d0b8975e58f6e16232895fc32c5d9`, reproduction script through `bfd0dcfa9a0bf968787f31630c461e006f8be8ea`, and all three final documents/evidence through `84a1351a1dd79a4fb62ffd0c2842f3ba798898f5`. Fixed-commit readback matched every saved file. No merge or release.

The runtime login background has also been restored from the previously delivered 0.1.0-rc.2 Windows ZIP. The ZIP SHA256 is `6b25d946840263de3d462593fdb0825f187613ba508eebb51fc6c9512444ee32`; its 262,387-byte PNG matches the remote Git blob `d4caceb2ff05e2ba82ea71184d0d9e4cd251c18c` exactly. All runtime source/assets are now locally materialized; only 12 historical evidence screenshots remain remote-only. This clears the missing-image prerequisite, but is not browser acceptance by itself.

### Prior restored-scale checkpoint: 2026-10-14 05:55 UTC

Code continuity is resolved. After the cloud executor restarted,376 source/document files were independently fetched from remote5428bbd83be6fb815081e3030b946c9ef87ed973 and each Git blob hash verified. Restored engine fingerprint matchedd524c0...041a2 exactly;9 arrival/receipt checks passed. A new local snapshot history was created; it is not the original Git ancestry. Thirteen PNG files remain on GitHub but were not materialized by the text-only connector, including the login background and historical screenshots. This bounds local UI verification; it does not mean those remote assets were lost. Former local full-month raw archives are unavailable in the restarted executor; their committed summaries and reproduction scripts remain available.

Root subsequently implemented the opt-in common synthetic physical quantity scale. Current source fingerprint4d3ecde1b67840425119bfd7fc8d37cc29486f74f513523c01d942d7cb4fbcea, source checkpointsab65ab1 locally and35f1616fc41fd972dbd0ca71807bb5bdae50eccf remotely; completed evidence throughlocalc7e577c andremoteedb07ed339dd825878d2ae2532b8e30df2abbbf7. All changed files were read back exactly. See PHYSICAL-SCALE-GAP.md for22 passing targeted checks,1350-subject paired one-day physical verification and large feasible NPC opening declarations. Default multiplier remains1; the30x experiment is synthetic, not real provincial calibration.

Overall NPC acceptance is still incomplete. This new fingerprint has not completed its final full-month or browser acceptance. Published-information price regimes, heterogeneous capacity calibration, flexible production decisions and remaining UI/fairness checks remain open. No merge, release, existing-room migration or old-fingerprint compatibility bypass. The older sections below describe historical checkpoints and must not override this latest scope.

## Verified recovery boundary

The accessible local repository is at 2b1e38c (RC6). Previously reported NPC commits 410dae7 and ce850ad were not found in local Git objects or GitHub commit lookup. No available backup containing the NPC source or raw full-month evidence has been found. This does not establish permanent loss.

Previous chat reports described a 1,350-participant full month, 2,976 delivery points, 68,786 identical replay commands and about 2.82 GiB end-of-month memory. Those historical reports are NOT fresh acceptance evidence. Cold restore was still approximately seven minutes and 3.87 GiB; it had not passed the resource requirement.

## Recovery implementation scope

1. Preserve existing release source and reconstruct work on this development branch. No merge or release.
2. Rebuild deterministic participant-local utility scoring, transaction plans and a state machine. No LLM dependency and no private information sharing.
3. Account for initial contracts, actual remaining exposure, outstanding orders, forecast uncertainty, risk tolerance and the declaration budget. Avoid repeated microscopic splitting.
4. Plan across every eligible D+2 through month-end delivery day; opening-only and occasional attentive participants must not become uniform high-frequency traders.
5. Preserve atomic batch declarations, cancellation quotas, private information boundaries, order-price/time priority and exact replay.
6. Validate normal, surplus and scarcity regimes using visible user workflows and economic outcomes. Separately measure whole-month runtime, restart, memory and download responsiveness.
7. Commit each verified increment remotely and read back its content. Keep failed/unexecuted checks explicit; do not inherit old acceptance results.

## Current implementation and fresh evidence (2026-10-14 00:42 UTC)

Reconstructed and remotely preserved: pure settlement-based utility, participant-local attention/profile state, initial plans covering eligible maturities, opt-in room adapter, and undo-journal atomic batches. The policy is opt-in as enterprise-reconstruction-v1. Default released behavior is unchanged. Every source increment was read back from GitHub.

Focused checks passed: invalid second batch row rollback including IDs and position cache; 24-hour batch costs one action, 24 cancellations cost 24 actions; room replay; finite utility bounds, weighted tail risk, hydro exemption and VPP residual direction. This is limited evidence, not complete acceptance.

Fresh own-cloud-browser fixture npcbuild0002: synthetic administrator logged in, started a 1,350-subject Oct28–31 room, ran one AI round, entered the market and clicked delivery dates. Archive reconstruction confirms 2,745 orders and 1,394 trades. The room contains one human-controlled synthetic member. This is not a full-month result.

Visible defects discovered: observer delivery-tab selection was not repainted when public data was unchanged; last-price display used only the global recent 50 trades and wrongly showed empty prices for previously traded periods. Root fixed both, committed remotely (1c21b59d6ded2c9efbfa173720676509da65cb8b includes both files), and created a fresh isolated ui-v3 room for browser regression. Independent actual-fill check confirms 20 traded hourly periods per delivery day while the old 50-trade window contained 0 and 16, respectively.

Still incomplete: browser regression of the two presentation fixes; useful active/periodic amendments; explicit handling of pending reference cases; realistic heterogeneous forecasts and production flexibility; economic regime evaluation; final whole-month performance, restore, replay, and full UI acceptance. No merge or release.

## Incremental checkpoint 2026-10-14 00:55 UTC

Latest source checkpoint: 2421b7c0f11f0a699815a973677aca5a5d9c3e9a. Engine fingerprint a685dc575c024072753d53bf520c8fb40f956004ff22ebb40edb6845eb5a11e9.

- Observer delivery-tab and hourly last-fill fixes passed actual browser regression in ui-v3.
- Quota now limits successful declarations, not free date assessments. Stable private forecast variation and quotes distinct from walk-away bounds replace the zero-surplus tie.
- Opening-only actors retain plans; active/periodic actors have bounded material amendments. Confirmed no exposure permits cancel-only, charged once per period. Failed replacement rolls back predecessors and quota; another feasible candidate can proceed. Independent targeted fault injection and exact Market replay passed.
- Pending settlement reference is explicitly estimated from the already-published hourly curve within contract bounds. No final/month-future/private counterpart reference is consulted. It is a decision assumption, not a claim of accurate future recovery charges.
- New-policy opening orders execute during start/day transitions without a manual AI button. Verified in own cloud Chrome ui-v5 by login, start, opening the book; no AI-round click was used.
- Fresh 1,350-subject Oct28–31 four-day engine run: 384 points, 6,366 orders, 3,498 trades, 5 room commands. Exact event and participant-state archive replay passed. Run to end: 39.39s; restore: 48.54s; complete run/save/replay: 92.91s; process peak RSS 922,036 KiB. Kernel/replay result, not four days of browser interaction. Raw fixture remains local and contains only synthetic accounts; no account files uploaded.

Not accepted yet: full-month resource/restore benchmark, realistic regime calibration and large-entity volume coverage, flexible production integration, complete member/browser flow and broader information/fairness audit. No merge or release. Previous historical full-month evidence is still unavailable and is not substituted by this four-day run.

## Checkpoint 2026-10-14 01:12 UTC

Latest economic fix ddd53e0b6f67f62e7a098e7f7a1ae3fcb0caa7ae revalues actual outstanding order cash and volume before cancel-only decisions. Direction-lock rejection no longer starves a feasible alternative; adverse old hydro sell orders are cancelled while beneficial old prices remain. Independent exact reproductions and their Market event replay passed, including last-quota cancellation. Current engine fingerprint: 955027da038440bd14fb24c0c9b055e34c276e4273cd8e2ca991ea27d6a79ff8.

Fresh four-day verification of this fingerprint passed: 1,350 subjects, 384 points, 6,366 orders, 3,498 trades, 5 commands. Run/save47.42s, in-process archive restore47.59s, total95.14s, ending live RSS496,228KiB and restored live RSS497,828KiB. Daily save/compaction was used. Same event and participant-state hashes before and after restore. This is not a fresh executable-process cold restore.

The PREVIOUS fingerprint a685dc...a11e9 completed a separate full October run: 2,976 points, 344,362 orders, 239,503 trades, 32 commands, run/save662.49s and end live RSS1,603,836KiB. Its archive replay is still pending as of this checkpoint. This run does not accept the newer pending-order fix across a whole month.

Actual browser ui-v5 member flow: login, open book, submit 1MWh at80yuan/MWh, inspect exact pending order, select and cancel. Displayed quota700 to699 to698 and capacity release passed. Detail pane also had the recent50 truncation bug; fixed in1ecf2e6f05f3324fabe136428286539df94a857d and browser-verified latest199.200yuan/MWh. Curve now honestly labels its recent window and latest-only fallback; complete historical chart loading is not implemented by this change.

Narrow viewport remains unexecuted: native resize attempts left viewport1180x757, and this browser disallows DevTools. That restriction was respected, with no policy changes. Desktop observations are not claimed as narrow-screen acceptance.

Opening-arrival fairness remains a known design limitation, detailed in BEHAVIOR_ACCEPTANCE.md. Overall candidate remains opt-in and incomplete; no merge or release.

## Completed benchmark checkpoint 2026-10-14 01:20 UTC

The prior-engine full-month run and in-process archive replay both completed successfully. Fingerprint a685dc575c024072753d53bf520c8fb40f956004ff22ebb40edb6845eb5a11e9: 1,350 subjects, 2,976 points, 344,362 orders and 239,503 trades. Exact event and participant-state hashes matched. Run/save 662.49s, restore 671.64s, total 1,334.98s. End live RSS 1,603,836KiB; restored live RSS 1,618,976KiB; process peak 1,823,160KiB. Restoring by recomputing the full month takes approximately 11.2 minutes: replay correctness passed, interactive restart latency did not become acceptable. This measurement does not cover the later pending-order economic fix.

The latest engine 955027da038440bd14fb24c0c9b055e34c276e4273cd8e2ca991ea27d6a79ff8 additionally passed a genuinely new executable-process restore of the four-day archive: 46.77s including event/state hash verification, peak RSS 497,272KiB, 6,366 orders and 3,498 trades. This completes the four-day cold-process check, not a whole-month cold-process check. Both benchmark processes exited successfully. Full-month final-version acceptance, efficient restart, economic calibration, opening-arrival fairness and production flexibility remain open. Candidate is not release-ready.




## Checkpoint 2026-10-14 03:40 UTC

Original local commits 410dae7 and ce850ad have not been located; their permanent loss has not been established. The candidate is a reconstruction, now saved incrementally and independently read back from feature/npc-enterprise-recovery. Current runtime local e0a21ed (documentation HEAD c81e355), remote 685e251f72b517bc07395024f9dbd62b8045e7bf; fingerprint d524c0d6646ab118ac3e4ed410a243fa1c9582fc677f46dab306ef6dc5e041a2.

Sub-interval NPC attendance and delayed batches, server-received human ingress ordering, error freeze and durable actor-scoped receipts are implemented in opt-in arrival rooms. Normal browser submit/cancel and one post-commit response-loss recovery passed on the immediately preceding receipt fingerprint23d2a4ed...92a50; full artifact hashes and acceptance boundaries are in evidence/REQUEST-RECEIPTS-20261014.md. This browser evidence is not silently relabeled as testing the latest queue-ID fix.

A review found that dates skipped after exhausting an attendance's reserved declaration budget reused their plan event IDs during a later attendance. This reproduced an identity conflict that could freeze a room. The fix scopes the queue identity to its attendance without falsely marking skipped dates as evaluated. The exact reproduction failed before the fix, and 15 focused arrival/receipt checks passed after it in10.917seconds. Source and regression are committed and read-back verified.

The earlier arrival full-month run was stopped deliberately at its saved daily checkpoint once this bug was confirmed. It is incomplete, not a pass. A fresh1350-subject31-day run, cache/restore and authoritative replay are now running on d524c0...041a2 in a separate output directory. Whole-market economic calibration, flexible factory planning, and broad browser acceptance remain open. No merge or release.
## Completed recovery verification: 2026-10-14 04:24 UTC

Final arrival runtime d524c0d6646ab118ac3e4ed410a243fa1c9582fc677f46dab306ef6dc5e041a2 completed1350 subjects and2976 physical points over31 days:349546 original orders and229672 trades. Run/save704.286s. A fresh executable process replayed authoritative commands in717.011s, exactly matching all market-event and NPC-state hashes and the two recorded participant statement totals; the original archive hash stayed8daae7e68ba863a97788eba9e07c32a854fe33e5a4fc8de738cd28bc9efa1b33. Replay peakRSS1843952KiB.

The initial optional cache build was interrupted, leaving a retained incomplete temporary file. This was not used as a pass. A new cache was built from the verified replay in455.582s,780774902bytes. An independent fresh-process cached restore subsequently passed the same comparisons in78.144s, peakRSS2432624KiB. This is substantially faster than full replay but still not instantaneous. Evidence is in arrival-full-month-{run,replay,cache-build,cached,market}-20261014.json.

Actual market diagnostics:1040 claimable seats,763 actors placed orders; configured synthetic attention625 opening-only,324 periodic,91 active. Orders cover D+2 through D+30. Largest monthly action count191 of700. Median ORIGINAL declaration0.394MWh;58475 of349546 original orders are below0.1MWh,9363 are at least10MWh. A small original order is not necessarily a bug, but these distributions do not establish realistic enterprise scale. Diagnostic inspection found that default seed42 Oct3 buy-side hourly forecasts peak at only17.9804MWh, while the generic single-order cap is50MWh. The user's300MW industrial example is not represented by these defaults. Correcting this requires coherent participant capacity/physical-network/quantity-limit calibration, not multiplying submitted volumes beyond private load limits. See default-roster-scale-20261014.json.

Code-reconstruction/save/replay continuity is restored and independently verified. Old inaccessible commit identities have not been recovered. Full NPC product acceptance remains incomplete: economic/regime and capacity calibration, flexible production decisions, richer published-information beliefs and remaining broad UI cases are separate open work. No merge/release.
