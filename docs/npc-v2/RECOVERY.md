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

## Current scope

This checkpoint establishes the recovery branch and remote preservation route. Reconstructed NPC code and fresh acceptance are still pending.
