# Opening-book performance candidate — 2026-10-15

Profiled startup spent80.9/95.9 instrumented seconds in the initial contract book.
773760 forecast callbacks repeatedly built identical daily factory schedules;
actor/hour seed hashes were recomputed for each calendar day.

The candidate calculates each factory's normal baseline24-hour curve once per
build day, reuses it across direct/retailer callers, and deletes the temporary
cache in a finally clause. Actor coverage and24prices are calculated once because
they do not depend on delivery date. No calendar rows, quantities or price rules
are removed. Original hourly rounding is preserved, including rounding PV/heat
separately before net load. Generic callback semantics remain unchanged.

Independent review checked186tiny-room records, terms/cash/reference aggregates
and manifest equality; exceptions remove temporary cache and allow clean retry.
Root compared12312 hourly baseline values across profiles/scales/dates/plans.
A full1350entity opening book generated32240records with identical SHA256
38e5fcb6e31aaee89e3480183c7ad0592bc291fe9ba17a7461427135ce29b0d3.
One unprofiled concurrent pair measured16.479s before and15.115s candidate.
This is a modest sample improvement, not proof of a general latency target or
of eliminating the observed UI startup wait. The95.9s profiled duration must not
be compared directly with15.1s unprofiled as a speedup claim.

Candidate engine784325392fb998bcb8420a044673d68e06a85c4c3fb40e68cd68fc7f29878513.
New exact-engine full-month/replay and browser validation remain required.
