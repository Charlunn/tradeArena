# Retail month-boundary HTTP acceptance

Baseline: `a8b86465d1bcb3429a0dd9118bd9dbd09b817f64`. Only isolated synthetic
accounts, loopback HTTP and disposable storage are used. No production logic,
contract formula, browser assertion, security setting or persistence protocol is
changed. The initial implementation passed the new business checks.

`tests/test_retail_http_boundary.py` runs two independent contract-mode cases.
Each contains seven physical/market participants and two represented customers.
The fixture begins on October28 and targets the last October31 interval, with a
known synthetic trade that produces a nonzero monthly correction. NPC behavior
is disabled in this focused concurrency fixture; real NPC/storage/33day and
full1350subject regressions remain in the existing workflow. This is not a
monthly load or office-LAN benchmark.

## Existing protocols and checks

Trading intents have an actor-scoped durable `request_id` receipt. Two real
HTTP connections submit the same intent simultaneously: both return200, exactly
one is a replay, and receipts match. A changed intent using the same key races
an original retry:400 versus200, with no second receipt command. The original
receipt remains available across month rollover, stale revision and two fresh
server processes, including after its delivery window has passed.

Organizer progression uses the original `revision` and `expected_cursor`, not
a trading-intent receipt. Two independent HTTP requests race the same month-end
cursor while three member reads race alongside them. Exactly one progression
returns200 and one409. Further stale retries return409. Every successful member
response must equal either the complete pre-close or post-close financial
snapshot at its advertised revision/cursor; mixed bills, corrections, totals or
customer allocations fail. A202 recovery response must contain no partial own
account data. Missing reference prices remain pending after calendar close.

The save-failure case holds the full computed private candidate immediately
before persistence. An instrumented test-only HTTP handler confirms a separate
reader reached the server while the writer is held. It cannot return through
the publication lock. Releasing an injected `OSError` yields503; the reader gets
the original account, and live and archive-replayed business/audit state match
the original. No production fault switch is introduced.

New interpreter processes load the actual management file, signed room archive
and decision store before and after the boundary. The focused business digest
includes commands, durable receipts, orders, trades, events, contracts, physical
rows, interval ledger, original bills, corrections, monthly rows, finality,
configuration, inventory, plans, published information, client/margin oracle and
raw audit originals. Nonempty original prefixes remain immutable. The independent
retail oracle verifies per-interval meter allocation, original procurement plus
correction bridge, both contract formulas and rounding.

## Reproduction and evidence

```sh
RETAIL_HTTP_OUTPUT=/tmp/retail-http python -m unittest tests.test_retail_http_boundary -v
python -m unittest discover -s tests -v
```

The optional evidence directory retains each mode's complete before/after
financial snapshots, every request's intent/status/latency/revision/cursor and
financial digest, original receipt, full audit/business digests, signed archive,
SQLite/outbox and fresh-process service logs. The Windows full-regression job
sets this variable and uploads the evidence in `enterprise-full-regression`.
No test-only account tokens are included in the request report.

Initial harness failures were a D+2 order placed a day too late, a33day NPC-only
helper used with a focused no-NPC fixture, and assuming immediate200 during
documented asynchronous restoration. These were test setup assumptions, not
observed production failures. The corrected restore check explicitly verifies
the202 envelope and forbids partial financial payloads.

The first accepted two-case local run completed in27.198seconds. Follow-up
targeted and full regressions and final-head CI are recorded in the final local
handoff; this checkpoint does not claim those pending runs passed.

## Remaining boundary

Fault injection here is a failed save followed by fresh-process recovery; it
does not kill the process between successful durable write and HTTP acknowledgement.
That narrow unknown-outcome window is the next useful reliability acceptance:
retain the committed state exactly once, recover the original receipt, and
reject a repeated original progression cursor without another close.

Historical cold-start outliers and the earlier `ERR_NO_BUFFER_SPACE` remain
unexplained. No overall performance improvement, office LAN, real humans,
1350subject monthly recovery, cross-runtime interchange or market calibration
is claimed. PR20 description writes remain paused; final evidence is saved
locally without retrying that action.
