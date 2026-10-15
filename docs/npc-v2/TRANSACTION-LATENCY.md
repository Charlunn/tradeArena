# Transaction-copy latency checkpoint

Measured against a frozen copy of the actual synthetic browser room at 10:15,
61,970 orders and 47,140 trades, with the original archive SHA256 recorded in
evidence/transaction-copy-profile-20261014.json. The archive was not modified.

A baseline engine loaded that archive, then the candidate's actual copy methods
were installed in the diagnostic process. Whole-room copy fell from 2.749 to
2.095 seconds in this paired measurement (about 24%). This is a single-machine
component benchmark, not an end-to-end UI latency guarantee. Cold authoritative
replay was 37.24 seconds and remains separate from warm-room transactions.

Orders remain detached mutable objects; both order indexes preserve their
shared reference to each copied order. Frozen scalar-only trades can be shared,
but the trade list itself is copied. Non-scalar metadata falls back to recursive
copy with the same memo. No transaction atomicity, persistence order, quotas,
matching or price calculations are changed.

Five targeted isolation regressions pass. Save-failure, receipt/idempotency and
clock integration regressions and fresh browser acceptance are tracked separately.
The older profiled run that overlapped a browser trade failed its end-of-run
archive-hash assertion; it is not used as preserved-source evidence. The frozen
copy experiment above avoids that race. Profiling instrumentation overhead is
not reported as normal transaction time.

Subsequent validation: 24 existing receipt, stream-save and room-clock checks
passed in 138.897 seconds, including partial-write/replace failure, duplicate
request receipts, rollback, and preservation of clock deadlines. These are
regressions for the changed transaction mechanism, not substitutes for the
visible desktop/narrow member workflows documented in NARROW-UI.md.
