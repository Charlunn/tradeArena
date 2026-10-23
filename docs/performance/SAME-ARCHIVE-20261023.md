# Same-archive fresh-process attribution

Continue3cea531 without a production change. This experiment addresses the
unresolved same-source fast/slow recovery and tests whether compact scoring
causes an overall regression. No PR20 body publication, merge or deployment.

## Fixed inputs, separate measurement costs

`scripts/diagnose_same_archive.py` builds one disposable virtual snapshot for
25eb (full-row scoring) and one for the current equivalent compact code. The
manager credentials and trace creation UUID/time are deterministic only during
fixture creation; production authentication/record creation is untouched. The
complete business digest and command digest must agree between versions. Each
trial gets a byte-identical copy of its version's archive, index and virtual
management data; every initial file hash is checked. Original archive bytes
must remain unchanged. After actual HTTP202→200 recovery, complete recovered
business state, own positions and clock are checked. The analyzer additionally
compares every field of all439 original indexed audit records, both across
versions and against every trial's restored index.

A separate copy restores a live parent-room object, matching the previous
restart probe's parent footprint without modifying the child's frozen inputs.
No other benchmark/test load is deliberately run on the diagnostic machine.
Source-specific engine fingerprints remain enforced; no old archive is opened
using a different engine or compatibility bypass. SHA256/fingerprint manifests
are integrity records, not a new signing-key/access system.

Two balanced cycles produce16 fresh service processes: four trials per version
in each of two modes. Each mode uses interleaved ABBA (reverse BAAB in cycle2),
and mode order reverses in the second cycle. All samples, including slow ones,
remain in the report. Minimal mode includes only a common load timer, endpoint
checks and complete post-load validation. Full mode adds stage timing,
GC callbacks, read-only memory/system samples and native solver observation.
Observer overhead is an observed full/minimal difference; it is not subtracted
or assumed zero. User-visible readiness includes post-load validation time,
which is reported separately. Raw `load.wall` excludes that validation. These
instrumented readiness numbers are not an unchanged production-SLA benchmark.

## Attribution without changing the solver

`scripts/recovery_observer.py` wraps existing calls only in a temporary child
process. No options, thread counts, priorities, affinity, CPU clocks, security
settings, sandbox controls or persistence settings change. The original solver
receives the same objects and its result is returned unchanged. Fingerprints
retain exact float bits and CSR structural order (no sorting/normalization),
covering objective, equalities/inequalities, bounds and options. Each call logs
input fingerprint, solution fingerprint, iterations/crossover iterations,
status and wall/process/thread CPU. Hashing time is recorded separately.

The native hook is attached at the start of the already timed room-start phase,
so its import/setup cost remains within full-mode load time. Nothing prewarms
SciPy outside that measurement solely for the detailed observer. Stage spans
are inclusive and overlap; they must not be summed as independent totals.
Child memory RSS/peak, GC events and guest-visible system CPU counters are
read-only. They do not identify host scheduling/frequency uniquely. Fresh
process does not imply OS disk-cache purge.

The initial Linux batch is running when this checkpoint is saved. Early full
samples have equal native inputs/iterations/solutions (328 solves,1002 total
iterations), but contain both faster and slower compact samples. This is not a
final regression/gain conclusion. The complete16-trial result, observer controls
and final exact-head Windows evidence are required before attribution. No
production optimization/rollback is justified by selected early samples.

## Regression and boundaries

The existing full Python/JS, five real-browser journeys, full-scale two-retail-
mode cross-month exact replay, concurrent receipts/outbox/original evidence and
previous cold controls remain required. This adds a separate Windows diagnosis
job; existing timeouts/assertions are unchanged. Each request still has20s,
startup30s and recovery90s deadlines. The new30min job budget accounts for16
sequential full process trials, not a relaxed latency acceptance threshold.

Historical19.437→37.752s,40.942s and55.247s samples remain retained and not
uniquely explained. Office LAN, actual multiple people, month-sized cold restore
and empirical market calibration remain unaccepted. Conclusions apply only to
the tested fixed virtual workload and observed environment.

## Completed Linux checkpoint and Windows harness correction

The first16-process Linux batch completed with identical business and full
439-record audit content. All8 detailed traces share identical328-problem
input/solution sequences and1002 native iterations. Minimal-observer medians:
base19.332s /compact19.009s (-1.68%). Detailed-observer medians: base18.942s /
compact19.882s (+4.96%). The complete per-source arrays, including compact22.051s,
are retained. Full/minimal overhead contrasts are-2.02% and+4.60%; the negative
estimate is run-to-run variation, not a physically negative instrumentation
cost. Do not subtract it. This batch rules out changed problem inputs or
iteration growth in its observed native solver work; it does not establish a
global latency gain/regression or identify the historical55s cause.

Windows's first process recovered and validated the correct business state,
then the new harness failed a manifest lookup: Windows backslash-relative file
keys did not match the portable forward-slash archive key. The file-content
hash assertions were retained; manifest keys now use `as_posix`, with a
PureWindowsPath and real-file byte-preservation regression. The actual failed
job log is retained. No production restore defect or timeout relaxation is
claimed. SQLite audit reads now use standard file URIs for platform portability.

The follow-up observer additionally reads default GC configuration and
collection-count deltas in both modes, without forcing collection or changing
thresholds. This distinguishes natural collection counts from full callback
telemetry. The batch now signs its controller/observer file identities and
rejects mid-run changes; runtime source commit is distinguished from snapshot
creation commit. The original Linux checkpoint retains its original observer
hashes and is not silently relabeled as the follow-up protocol. Final Windows
results and complete regression still require exact-head CI readback.
