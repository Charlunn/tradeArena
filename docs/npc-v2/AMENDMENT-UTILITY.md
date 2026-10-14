# Preserve economically better working orders

2026-10-14 06:37 UTC. Root implementation; independent read-only review.

## Reproduced defect

The amendment path calculated the existing order's settlement utility, but used it only when no replacement was available. A material price/quantity change could otherwise trigger a replacement without comparing new and old utility.

Minimal actual-Market reproduction: no counterparty asks; own expected demand 10 MWh; no confirmed contracts; published reference 0.30 yuan/kWh; risk aversion 0.9. An existing 10 MWh buy at 0.10 yuan/kWh was cancelled and replaced by the same quantity at 0.284. On identical hypothetical-fill scenarios, the objective increased from 1,282.52 yuan to 3,122.52 yuan, a 1,840 yuan deterioration. There was no immediate fill in that empty ask book.

A more aggressive quote might improve future fill probability. The current bounded policy has no such model, so this defect establishes an inconsistency in its stated utility selection, not universal superiority of leaving low-price orders indefinitely.

## Correction

When there are working orders, evaluate their actual remaining signed quantity/cash and the rounded replacement quantity against the same private exposure and scenario set. Replace only when the new objective is strictly better by more than max(1 yuan, 0.1% of the absolute old objective). Retain the old order when scores are unknown. Existing adverse orders can still be cancelled without replacement when their modeled cost exceeds the confirmed-position baseline. Existing no-exposure cancellation, material-change debounce, daily revision limits and atomic rollback remain in force.

This deliberately conservative rule does not pretend to estimate execution probability or guarantee real-world trading performance. Quantity changes can still justify a higher price if total modeled risk-adjusted cost improves. More sophisticated execution policy remains separate work.

## Verification

Current fingerprint: `8e2016b0bceb20ce1a17dda39d76cc74760951206a622bc0ce2252e09570f2c4`. Source and regression saved remotely through `5a8e46a0777d1d10759bb2cd6949c360c426be29`, both fixed-commit readbacks matched.

- Four focused regressions passed in 0.005 seconds: preserve the better old hedge; accept an actual improvement; do not hide a later feasible improvement; restore predecessor/events/quota when replacement fails
- Combined shared-physical, production, scale and arrival checks: 37 passed in 15.056 seconds
- Request receipt checks: 8 passed in 6.776 seconds
- The first combined invocation named a nonexistent receipt test module and failed import; that invocation is retained as failed. The corrected commands above use actual module names
- Fresh 1,350-subject four-day run and authoritative replay: 384 points, 6,299 orders, 3,469 trades, 41 avoid-peak and 67 normal decisions. Run/save 51.270 seconds; replay 52.650 seconds. Events, NPC state, production plans and two statement totals matched exactly; source archive unchanged. This short fixture did not exercise a changed amendment outcome and does not replace the explicit defect reproduction

The previous fingerprint's full-month run remains isolated as a baseline. It cannot accept this corrected fingerprint. Current-fingerprint full-month and broader market calibration remain pending. No merge or release.
