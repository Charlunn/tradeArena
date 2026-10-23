# Local outbox/index acceptance and identity repair

Base: `9f41bf36897db799e43fed8484e6120ff292c5cf`; all work remains local.
No push, Actions, paid resources, security changes, merge or release occurs.

## Reproduced defect and minimal repair

`DecisionStore.append` used `INSERT OR IGNORE` without checking ignored IDs.
An indexed ID with different outcome, observation, actor or room was treated as
success. The caller then acknowledged the outbox ID even though its original
content had not been indexed. Member reads and teacher exports could also skip
the conflicting pending original by ID and silently display the indexed version.
The retained baseline identity suite failed six assertions across three tests.

The repair preserves the unique-new-batch fast path. When SQLite ignores a row,
the same write transaction verifies every submitted ID against its complete
fourteen-column original. JSON object-key order is canonicalized; content and
JSON types are not discarded. A mismatch raises an explicit evidence-ID conflict
and rolls back the whole batch, including earlier new inserts. Nothing overwrites
or deletes the stored original. The room indexer catches the failure and retains
its durable pending evidence. Member original/summary reads and teacher export
validate conflicting pending IDs before merging, failing explicitly rather than
silently choosing either original. No automatic corruption repair is attempted.

Conflicts are server-integrity failures, not invalid trading intents. A real HTTP
regression first reproduced400 after an order had already matched and saved.
The dedicated conflict exception now returns503 with `decision_evidence_conflict`;
it does not claim that the trade was rejected. The existing client treats5xx as
unknown and retains its original pending request. The authenticated receipt-status
query still returns the actual committed receipt without another trade/action.
Teacher capture validates before beginning an export response, and conflicting
member exports return no silently substituted original.

Normal reads without pending outbox records retain their prior path; new unique
batches do not perform the duplicate verification query. Collision checks use
bounded primary-key lookups, not full historical-index scans. These properties
are not a claim of measured overall performance improvement.

## Actual subprocess coverage

Six real HTTP scenarios cover two synthetic retail contracts × index completely
unavailable / committed prefix then failure / ongoing deferred indexing. A real
earlier HTTP declaration is durably pending; another real matched declaration
adds a second outbox original. One previously indexed original precedes both.
No fabricated NPC decision replaces a business request.

The test-only server hook is invoked after the real room archive replacement.
It independently reads the archive and records its SHA-256, full outbox originals,
current index prefix, receipt and retail oracle. Failure cases exit74 only in the
test-created child. The partial-prefix case intentionally commits one pending
row separately, then fails the remaining append; the normal store batch itself
is transactional. The hold case publishes a normal response while indexing stays
unavailable. This is process-loss acceptance, not power-loss/device durability.

A fresh server with indexing still held must return complete own originals from
the indexed prefix plus committed outbox. Every original is compared field for
field, in order, with the expected room and seat; only the transport provenance
field `index_source` is removed for comparison. Receipt retries remain exact.
Two normal fresh-process recoveries then require exactly three unchanged raw
originals, with no duplicates, omissions or changed order. The final outbox clears.

Real HTTP progression then closes October. Both contracts' client allocations,
original daily procurement, corrections, service fee/fixed-price receivable and
known energy-margin bridge are checked by the existing independent interval
oracle. Missing reference prices remain pending. Complete final financial
snapshots match across all three failure modes within each contract.

Four identity unit tests cover exact duplicate idempotence, reordered JSON keys,
same-ID changed room/seat/content, atomic batch rollback, explicit delayed-read
failure, retained server outbox and teacher-export failure. Existing SQLite-lock
contention tests are also retained. Counts and final full-regression results are
reported in the final workspace handoff, not inferred from this checkpoint.

## Reproduction and boundaries

```sh
OUTBOX_INDEX_OUTPUT=tmp/outbox-index/focused .venv/unknown-recovery/bin/python -m unittest tests.test_outbox_index_recovery -v
.venv/unknown-recovery/bin/python -m unittest tests.test_decision_id_conflicts tests.test_decision_index_contention -v
OUTBOX_INDEX_OUTPUT=tmp/outbox-index/full-cases .venv/unknown-recovery/bin/python -m unittest discover -s tests -v
```

Evidence stays under the workspace `tmp/outbox-index`, including the red log,
exact originals, marker hashes, per-request responses, process logs and room/index
files. The final manifest and local git bundle preserve reproducibility without
remote CI. The prior two unpublished commits and their evidence remain intact.

Local rendered-browser preflight found no installed Playwright Chromium binary.
No sandbox is disabled and no permissions changed. New-code Windows/browser and
remote CI remain unaccepted pending budget. PR20 body writes remain independently
paused. Office LAN, real users,1350-subject monthly recovery and cross-runtime
interchange remain unaccepted; historical cold outliers and the unique earlier
`ERR_NO_BUFFER_SPACE` cause remain unexplained.

The archive-failure, lost-acknowledgement and index/outbox boundaries now have
representative coverage. Further rare corruption permutations should not displace
the supply/demand and training-flow roadmap without a concrete new failure.
