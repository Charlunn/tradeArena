# Enterprise decision broad regression closeout (2026-10-20)

Scope: PR #19, `feature/enterprise-decision`. Synthetic accounts, ephemeral
local stores and CI only. No production data, real funds, merge or deployment.
Remote baseline verified as `b4c95e320b39c3e384df551610a7362f9eeec82d`.
Business source remains `f2e0257056c350a7fd3897e516790a7976065ede`.
The previous uncommitted fixture work was unavailable and was not recovered.
Repository AGENTS.md and README were read; neither repository nor workspace
contained a readable `.agents/skills` directory.

## Reproduction and classification

The first full Python run collected 291 tests and finished in 582.872 seconds:
15 failures and 5 errors. The separate unchanged static fixture run reproduced
one additional script initialization failure (4 tests: 1 failure, 1 error).
The JavaScript DOM adapter was repaired while the first full run was in progress,
so its later static script test passed; the first full result is not described as
an entirely unchanged-source 16-failure run. Together the logs reproduce the
previously reported 16 failures and 5 errors. Logs are archived under
`evidence/enterprise-regression-20261020/`.

Failures were traced to test contracts and fixtures, without changing business
source or weakening economic/security invariants:

- Legacy HTTP fixtures omitted a clock and inherited timed preparation. They now
  explicitly choose manual progression for deterministic trading tests. They
  refresh the room reference after assignment publishes a replacement authority.
- Direct handler fixture supplies the real POST method. Asset checks parse the
  URL path while continuing to verify actual HTTP MIME types and exact bytes.
- Account projection allowlist includes only the additional public portfolio ID;
  the fixture also verifies it is null for its non-portfolio member. Organizer
  configuration checks retain the complete explicit synthetic portfolio settings.
- Current day-ahead teaching clearing publishes the current boundary vintage,
  not tomorrow's old independent forecast. Tests verify source, publication step,
  deterministic repeated reads and prohibition on future actual price access.
- Live trading deliberately ignores stale global revisions. Plan mutations still
  reject stale revisions. Tests cover both, plus no mutation on rejected plans.
  Duplicate network requests use stable request IDs and must commit exactly once,
  charge once, return an identical receipt, and replay exactly.
- Expired-window order checks now assert the trading-closed error and preserve
  physical tick, pause and zero-action-charge assertions.
- The DC grid fixture previously assumed east-node shedding and one factory's
  consumption must be monotone in a line limit. Paired synthetic runs instead
  redistribute shedding (total sampled deficit remains about 1427.9322143 MW
  summed over intervals). Replacement assertions require a binding line control,
  changed shedding/load, per-line limits, nodal shortage bounds, numerical balance
  residuals and metered energy conservation. Curtailment/replay checks remain.
- JavaScript adapters now provide browser primitives, a stable synthetic SSE
  stream, active body focus, current API dependencies and category assignment
  selectors. All original production scripts execute without replacing them.

## Validation status

- Passed locally: 57 JavaScript tests across all 9 `tests/test_*.cjs` files.
- Passed locally: static HTTP/script checks (4), request receipts/clock/query (19),
  grid/curtailment/replay (1), crossmonth HTTP (2), member scope/cold restore (3),
  full-roster HTTP views/physical bills/storage ledger (3).
- Passed locally: complete corrected Python suite, 291 tests in 666.897 seconds,
  zero failures/errors/skips. Archived as `linux-full-passed.log.gz`.
- Local rendered browser attempt: blocked before page launch because this Linux
  container cannot provide Chromium's sandbox. Sandbox was not disabled and no
  security setting was changed. Browser plugin is unavailable; existing regular
  Playwright verification is used by Windows CI instead.
- Windows run [39384374845](https://github.com/Charlunn/tradeArena/actions/runs/39384374845)
  at `01ebf521de1a78b3e0417329e5f615d1a10f402b`: all 20 focused tests, three actual
  browser journeys and both paired simulations/replays passed. Evidence artifact
  12247356652 verified against SHA-256
  `59bf467126ce9c1b564fe5f6629db594408ed87d825f5dd6c4d8ec43a23da338`.
  Inspected desktop/mobile screenshots and reports; no recorded page errors.
  One opening submission took 1524 ms; this is a single sample.
- The same Windows run completed all 291 broad tests in 1193.152 seconds:
  281 passed, zero assertion failures, 10 encoding errors, zero skips. Its JS
  step did not run after Python failed. All 10 errors were UTF-8 fixture reads
  implicitly using Windows cp1252. The subsequent fix specifies UTF-8 for those
  reads/writes; all 10 affected tests pass with cp1252-default Path I/O simulated
  locally (18.228 seconds). Both successful local and failed Windows logs are
  archived, not replaced.
- CI now streams its full log while retaining the artifact. The final source
  must rerun Windows full regression; its final conclusion and immutable run
  link are recorded in PR #19. This document is the checked-in checkpoint; the
  PR final evidence section supersedes pending status here. Historical runs
  only support their own exact commits.

This work does not establish office-scale many-user latency, resolve all overall
performance problems, calibrate the synthetic market to production, or implement
company-wide joint optimization. All final pass/fail/not-run counts must remain
separate from these limits.
