# Enterprise decision verification — 2026-10-20

Status: bounded enterprise-decision acceptance passed; broader suite debt remains. Not merged or released.
Initial reviewed engine fingerprint (before budget-skip evidence correction):
`1442151ef9dd763500c585156206e4b976a59d6b03558e6f50805a08a95ae82b`.

## Business semantics

- Every assessed delivery day records 24 period classifications. No uncovered
  exposure, already reserved working orders, no utility improvement, unavailable
  reference and position/precision rejection are distinct. Proposed quantities
  and hypothetical objective improvement are explicitly not executed trades.
- Cost-plus retail minimizes expected customer procurement cost. Its own risk
  term excludes costs passed to positive-load customers, but retains procurement
  losses in zero-load intervals. Fixed-price retail evaluates downside of
  procurement cost minus its scenario-specific retail revenue. The wholesale
  settlement engine and retail billing rules themselves are unchanged.
- Synthetic examples: expected spot cost 194 yuan/MWh, offered contract 200,
  with an uncertain 650 tail: fixed-price hedges 100 MWh, cost-plus leaves the
  100 MWh exposed; a cheaper 100 yuan/MWh contract is bought by cost-plus too.
  These examples do not imply that fixed-price firms must always buy more.
- Mixed companies share preference and public-price-belief identity. Each unit
  retains independent arrivals, orders, position limits, action counts and
  settlement. This is consistent company policy, **not** cross-unit joint
  optimization, energy netting or an optimal trading strategy.

## Paired market run, same synthetic seed and physical configuration

Each room: 1350 physical entities, 60 synthetic mixed companies, October 29
through November 1, 384 quarter-hour steps. Only October 31 is eligible in
the initial trading-month window. Therefore this is a cross-month consistency
test, not a representative monthly participation-frequency sample.

| Observable | Cost-plus (5 yuan/MWh fee) | Fixed energy price (260 yuan/MWh) |
| --- | ---: | ---: |
| Original orders, all actors | 2037 | 1938 |
| Trades, all actors | 1086 | 1167 |
| Retailer original orders | 260 | 161 |
| Retailer original offered MWh | 28444.416 | 13915.826 |
| Retailer offered VWAP, yuan/MWh | 166.125 | 161.086 |
| Active trading actors | 104 | 104 |
| Assessed delivery-day plans | 104 | 104 |
| Proposed period classifications | 2025 | 1933 |
| No economic improvement classifications | 255 | 347 |
| No uncovered exposure classifications | 216 | 216 |
| Maximum actor-month actions | 3 | 2 |

Every plan's reason counts sum to 24. Quantities above are original submitted
orders, not trades or currently resting order-book depth. A different quote
and risk objective can reduce offered quantity; more hedging is not the
acceptance target. Customer cost, own risk and legal limits are the target.

Both simulations passed interval cash/contract balance and independent archive
reload/replay comparison of market events, actor states and all retailer
wholesale statement hashes. Final audit uses historical actor-month counters:
the current November counter alone is zero and is not the October usage.

Largest-offered-quantity retailer in both rooms, retailer_009, serves the same
48711.947343 MWh. Cost-plus energy margin is 243559.74 yuan (approximately
5 yuan/MWh); fixed-price energy margin is 2990183.77 yuan. These are synthetic
energy-only margins under different contracts, not a controlled measure of
trading skill, company net profit or a real-world return.

Raw corrected reports: `output/enterprise-market-v3/*-report.json`.
The first run had a fixture-only invalid archive ID. The second run verified
replay but its report read the current month action count; it is superseded
by v3, with both failures retained locally.

## UI and focused regressions

Windows CI run 39370050402, commit
`1db429b4b7c9c2f10bebb37f8db2b38833604ef4`, passed 18 economic/arrival
regressions, the existing three-day mixed-company/retail browser journey, and
the NPC-enabled teacher explanation/member isolation browser journey.
Evidence artifact: 12240738824.
https://github.com/Charlunn/tradeArena/actions/runs/39370050402

Root inspected the actual teacher and member screenshots. Resizing an already
open desktop terminal to mobile left its menu expanded, constricting the work
area. The candidate now folds on entering narrow width while preserving the
user's ability to reopen it. Final Windows browser verification passed.

The first diagnostic UI run correctly encountered a disabled end-trading button
while automatic progression was running. The test now pauses through the
visible control before ending the phase; it does not force-enable controls.

Cloud-local browser connection was refused. An approved shell escalation failed
during environment setup with a read-only runtime path; no security configuration
or protected path was changed. The permitted GitHub Actions Windows/browser
workflow is the reproducible verification route.

## Broader suite debt — not a full-suite pass

The initial broad run had 293 tests (including four imported duplicate tests,
subsequently removed from the new test module), with 16 failures and 5 errors.
All 21 failure/error method names were reproduced on the unmodified local
baseline whose business-code blobs match remote develop. No new-only failures
were found in this comparison. This is not evidence those older checks pass.

Observed stale expectations include:
- HTTP fixtures skip the now-default pre-opening preparation phase.
- Direct handler mock omits the HTTP command field.
- Old privacy field allowlist omits the authenticated account's portfolio ID.
- Old query expects tomorrow's day-ahead prices before their publication.
- Static-asset test treats a version query as part of the filename extension;
  the lightweight JavaScript mock omits modern browser primitives.
- A stale-revision test submits an out-of-bounds price of 500 rather than a
  valid fusion price, so validation correctly rejects it first.
- A legacy single-player test assumes east-region shedding must increase when
  one line is constrained. The paired runs instead redistribute shedding
  between east and central while aggregate deficit remains 1427.932214299156
  MW summed over the sampled intervals. Local shedding is not monotone under
  redispatch; this failed assertion alone does not establish a physics defect.

The broad suite has not been rewritten or declared green in this iteration.
New behavior must be judged against the explicit focused, paired-engine and
real-browser evidence, with its coverage limits retained.

## Review correction and final rerun

Read-only review found that exhausted actors returned before assessment,
so the existing quota classification was unreachable in normal dispatch.
The correction emits a separate `enterprise_plan_blocked` record with
`assessed_periods=0`, from synchronous and scheduled paths. Exhausted quota
and reserved amendment opportunities are distinct; neither is described
as a decision to gamble on spot. The real-dispatch reproduction is now a
passing regression. Focused economic/arrival suite: 19 tests passed locally.

Corrected engine fingerprint:
`0bf009f086c68d1846e47157b72b48c9642e78fb585db74cd543954573e28324`.
Final paired simulation/replay and Windows/browser run are in progress;
earlier results above do not substitute for the final rerun.


## Final source verification

A second review caught a final-action boundary: after consuming the last
available action, the synchronous planner must report quota exhaustion rather
than reserved amendment capacity. This is fixed and independently reviewed.
The focused suite now passes 20 tests locally.

Final business-code commit: `f2e0257056c350a7fd3897e516790a7976065ede`.
Final engine fingerprint:
`e6ff752c4e9abf99b55caf5acb7c9ad846bf6824d66ed336b0f8094c5fdba56c`.
Both final-source paired rooms and independent replay passed locally; market
counts above are unchanged. Durable synthetic reports are in
`docs/npc-v2/evidence/enterprise-decision-20261020/`.

The preceding full Windows workflow (39372187835) passed all browser, scale,
and paired-replay steps. Its inspected mobile screenshot confirms the sidebar
folds correctly. Its single visible opening submission took 1822 ms; this is
one sample, not a latency percentile or evidence of sub-second performance.
Final-source workflow 39373600610 completed successfully on 2026-10-20 at
05:21 UTC. All 20 focused checks, mixed-company/retailer browser journey,
NPC explanations and member isolation, 1350-entity live browser check, and
paired retail simulations with exact replay passed. Artifact 12243090850
(SHA-256 5f2ffbb6850b7d6a8ee3fc1ef365b639edca2786a6e67bc654eee11466b7ad75)
was downloaded and verified. Root inspected actual rendered screenshots.
The final run opening request took 880 ms; again, one sample only.
https://github.com/Charlunn/tradeArena/actions/runs/39373600610

The historical in-progress checkpoints above are superseded by this section.
No claim is made that the 21 baseline broad-suite failures were repaired,
that office many-user latency is established, or that company-wide joint
optimization has been implemented.
