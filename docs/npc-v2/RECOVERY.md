# NPC enterprise recovery checkpoint

Updated 2026-10-14 UTC. Status: incomplete; not release-ready.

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
