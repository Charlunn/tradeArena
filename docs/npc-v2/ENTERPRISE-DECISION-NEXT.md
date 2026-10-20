# Enterprise decisions: next bounded iteration

Baseline: released `v0.2.0-rc.3`, remote develop
`37ef9548ff1e980e6f4542cb9938f0ab1a0e45e1`.
Owner requested autonomous continuation on 2026-10-20.
Status: implementation in progress, not accepted, merged or released.

## What changes

1. Persist bounded explanations for every assessed delivery-day plan, including
   no-order decisions. Distinguish no uncovered exposure, already-working orders,
   exhausted action budget, missing information and no economic improvement.
   A zero-order actor must not automatically be called a rational spot gambler.
2. Make retail contract risk explicit in utility decisions. Fixed-price retail
   income creates procurement-margin exposure; cost-plus passes ordinary
   procurement cost to customers and must not be represented as identical
   fixed-price risk. Preserve a customer-cost objective so pass-through does
   not reward waste. Weights are synthetic policy assumptions, not fitted facts.
3. Establish company policy identity for mixed generation ownership, without
   combining meters, declaration quotas, legal settlement or private information
   across unrelated companies. Any coordinated choice must remain bounded and
   evaluated against independently settled unit costs.

## Acceptance

- Decisions use only published market information and own/company information
  already available to the controlling participant. Future physical outcomes
  remain unavailable. Teacher diagnostics are not exposed to competing players.
- Buyer spot-versus-contract and generator inverse incentives remain intact.
  A different retail risk-bearing contract must produce an explainable policy
  difference under appropriate uncertainty, not just a different UI label.
- Working orders are not executed contracts; quota is charged only by the market.
  Empty assessments and replay do not consume extra opportunities.
- Validate sparse attention, material-sized original orders, all eligible
  maturities and deterministic replay. Report denominators, not selected examples.
- Observe actual browser room operation and readable final statements; isolate
  test data and retain evidence. Check latency/resource cost before claiming
  suitability for office multi-user use.
- Save incremental local and remote commits. Open a draft PR only after coherent
  changes exist. Existing released packages and historical evidence remain intact.

## Out of scope

No new neural-network service, real market connectivity, real cash, tariff/legal
claims, retail negotiation system, or UI redesign. No automatic merge or release.
Full global portfolio optimization is not assumed implemented by adding shared
policy identity. Old fingerprints are not force-migrated.
