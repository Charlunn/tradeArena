# Local HTTP unknown-outcome acceptance

Base: `8fbcb9a0d70c2b04eae7d69622a31dfcc3ec2747`. This round is local-only:
no Actions, remote reruns, CI-triggering pushes, paid resources, permissions or
security settings are changed. New code is not covered by the base commit's CI.
No production business or persistence implementation is changed.

Eight cases cover cost-plus/fixed-price × matched trading order/month-end
progression × exit before/after successful `save_room`. All data/accounts are
synthetic, seven participants with two represented retail customers. NPC is off
in the focused fixture; existing NPC/storage and long-accounting regressions
remain separate. The seed73 fixture starts October28, trades October31 delivery
from October29, and closes October at its final interval when required.
The focused fixture explicitly configures a three-declaration monthly budget
to reach a valid different-key conflict without hundreds of setup requests;
the normal training rule is700 and is not modified in production.

## Boundary and independent evidence

`tests/serve_unknown_outcome_fixture.py` is a separate test-only entry point.
It wraps `save_room` inside a child created by the test. It neither modifies the
production entry point nor accepts a user PID. At the selected candidate save:

* The before control exits before calling the real save; the old archive hash
  must remain identical and independent replay must equal the baseline.
* The after case calls the unmodified save, records the exact closed archive's
  SHA-256/length and the private candidate's complete business/audit digest,
  flushes a separate marker, and exits73 before publication/HTTP acknowledgement.

The HTTP client must experience connection loss, not a fabricated200. The parent
waits for that exact created child PID/exit code, independently rereads the archive
and checks its hash, then loads/replays it without the child or its candidate.
The after-case full digest must match; the before case must match original state.
A new HTTP server process then restores those actual files. A further fresh
process after all retries verifies the final account and raw audit originals.

This demonstrates process-loss recovery of a completed save. It does not prove
power-loss/device durability: no extra archive fsync is inserted into production,
and no operating-system or storage failure is simulated. The test-marker fsync
only makes the diagnostic marker unambiguous.

## Outcomes checked

Trading has a real resting opposite offer, so the request creates exactly one
match as well as consuming one action. A previously acknowledged separate
declaration provides a nonempty immutable audit prefix. For the after-save
case, the original request key returns the committed receipt with replay=true;
for the before-save control it first commits with replay=false. Further original
retries preserve order IDs, trade count, action use, receipt command count and
the complete account. Same-key changed intent is rejected400. A different key
with the same otherwise legal buy is a new intent: it encounters the exhausted
monthly action quota (or closed delivery window after rollover), returns400
with that explicit reason, and neither charges nor returns the prior receipt.

Progression uses its original revision/cursor rather than a trading receipt.
After-save retry is409; before-save retry is200 exactly once and later retry409.
The earlier trading receipt remains unchanged through rollover. Nonzero monthly
corrections, original daily bills, client allocation and known energy-margin
bridges are checked with the independent per-interval oracle. Missing reference
prices stay pending despite calendar close. Failed/conflicting acknowledgement
queries cannot append another correction or change account state.

The complete focused digest includes commands, receipts, orders/trades/events,
contracts, physical rows, interval ledger, original bills, monthly corrections,
inventory/plans/published information, financial finality, client allocation and
raw audit records. Historical action authority is separately retained and checked.

## Reproduction and saved evidence

```sh
UNKNOWN_HTTP_OUTPUT=/tmp/unknown-http python -m unittest tests.test_unknown_outcome_http -v
UNKNOWN_HTTP_OUTPUT=/tmp/unknown-http-full python -m unittest discover -s tests -v
```

Each case retains its baseline and immediate post-exit archives, boundary marker,
final versioned room archive and SQLite/outbox, all test-child service logs,
request statuses/latencies/revisions/cursors/receipt summaries, before/after
financial accounts and full business/audit digests. Authentication tokens are
not included in request reports. Diagnostic first-run logs are kept separately;
the first module run also picked up two imported old tests. The final module
exposes only the eight new cases and requires nonempty existing audit evidence.

Final local counts, commit and evidence manifest are recorded in the local final
handoff. Windows, browser and remote CI for this new code remain unrun pending
budget verification. PR20 description writes remain independently paused.

## Next local boundary

This hook exits after the full save path returns. A narrower remaining window is
after atomic archive replacement while decision indexing is unavailable: recovery
must drain the durable pending decision outbox exactly once and return the same
receipt without losing or duplicating raw audit IDs. That is suitable for the
next local-only test before any production change is assumed necessary.

Office LAN, real users,1350-subject monthly load/recovery and cross-runtime
interchange remain unaccepted. Prior slow recovery samples and the unique
`ERR_NO_BUFFER_SPACE` cause remain unexplained; these tests do not resolve
overall performance or calibrate the market model.
