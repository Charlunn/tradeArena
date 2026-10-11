# R13 resumable daily checkpoints - PREPARED_NOT_RUN

External copies only. Original preparation retained byte-for-byte as original-full_month-prepared.py. Business source/candidate/tests were not changed. No engine/service/browser/test was launched. full_month.py/replay_month.py and retained original passed AST parsing; stable-checkpoint/source/scale/decision/resource assertions are static only.

Fresh invocation after root admission:
PYTHON312 -B -X utf8 full_month.py --repo FINAL_REPO --expected-sha FINAL_FULL_SHA --output ABSENT_FRESH_DIRECTORY

Continuation from a stable saved point:
PYTHON312 -B -X utf8 full_month.py --repo SAME_FINAL_REPO --expected-sha SAME_FULL_SHA --resume-from PRIOR_CHECKPOINT_DIRECTORY --output ABSENT_NEW_DIRECTORY

Final independent process replay (normal engine replay, not independent financial oracle):
PYTHON312 -B -X utf8 replay_month.py --repo SAME_FINAL_REPO --expected-sha SAME_FULL_SHA --input COMPLETED_DIRECTORY --output ABSENT_REPLAY_DIRECTORY

Use root's verified Python3.12 with -Xutf8 and normal identity. No automatic service launch/identity change/process termination. Run under resource_run.py for measured1s discrete peaks. At startup before engine construction/replay, before normal start, and before EVERY next day, require actual system free>=1GiB. This guard is not a measured sufficient peak budget; root must independently admit each heavy run. No resource PASS exists.

## Progress / resume

Normal start is checkpointed. Every complete normal advance_day is immediately saved through existing save_room; only after successful save does atomic progress.json record SHA/Fingerprint, archive hash, actual physical/ledger point counts, last completed calendar day, trading day, finished flag and command count. The next day gets an advance_inflight marker before execution. Completed day counts can include the normal next-day opening40-point prefix; they are actual physical points, not rounded day labels.

Low-memory admission failure never issues the next day command. It saves the CURRENT STABLE room with normal save_room, records resource_guard_stopped and original traceback in first-error.json/errors.jsonl, exits75 normally. Startup before a fresh constructor has no computed point/archive to save; this is explicitly a stopped unstarted attempt, not a fabricated0-point recoverable archive. A resumed startup can retain the copied prior durable archive. Resource failure before initial normal start saves the valid unstarted0 room.

Resume requires exact same HEAD/Fingerprint, recognized stable phase and matching archive hash. It preserves the source attempt, copies only the normal fullmonth001 archive to a NEW directory and backs up the ENTIRE existing decisions.sqlite3 using SQLite's backup API, including committed WAL state and all tables/annotations. Normal load_room reconstructs the saved prefix; actual point/ledger/command counts must match progress before any new operation. No room reset, rule/seed/roster change or known-command repetition is allowed.

advance_day appends its advance command only AFTER its tick loop finishes (room.py853-860). Therefore exceptions/KeyboardInterrupt/hard stop inside a day can leave in-memory physical progress not represented by a complete command. The tool never overwrites a durable archive with that partial prefix. It preserves unresolved_inflight/checkpoint_error; resume refuses those phases and any archive/progress mismatch. Root must first perform normal read-only reconciliation, rather than auto-reissue an unknown advance. Atomic save completed before a progress update can also create this fail-closed mismatch; the archive remains intact, no blind retry.

## Decision completeness boundary

Old prepared full_month.py left TrainingRoom.record_decisions at constructor defaultFalse. New fresh run explicitly sets normal room_id=fullmonth001 and record_decisions=True before start, matching the existing actual server recording path; normal load_room sets recordingTrue after economic replay. This can materially increase CPU/RAM/SQLite costs. Legacy no-log benchmarks do NOT establish a usable budget for this recording-enabled run.

save_room schema2 atomically replaces config/roster/profile/generation/commands/clock plus pending_decisions JSON; it does not persist full physical/ledger rows. After economic save it appends pending decisions into SQLite and clears memory ONLY on successful append. SQLite append failure is deferred, not economic rollback: pending decisions remain in JSON/in memory for the normal idempotent append on later save/load. progress and final summary report pending memory and SQLite presence, never claim complete indexing merely because save returned.

Previously indexed decisions live in SQLite, not the latest archive's pending batch. Copying only JSON would drop that earlier evidence; hence the full DB backup. If progress says SQLite existed and it is now missing, resume refuses. If no index had yet been created, its absence is explicit and archive pending evidence is handled by normal load/save. Economic load replay does not synthesize prior decision records; independent decision-count/content/cutoff/annotation checks remain required. No decision/history/NPC deletion is used for memory savings.

## Final acceptance boundary

Default1350 roster, NPC=true, seed73, normal scenario, Oct1-31,31days2976 physical/ledger points and all original physics/ledger/commands/events/adjustments/adjustment_pool digest paths remain. Explicit final assertions require1350/2976/finished; pending reference counts and financial_finalized remain reported. Final summary and fresh-process exact replay are required even after a resumed run. Digest uses the tested engine's own prior state, NOT an independent financial expected value. Small cash residual or finished=true alone cannot accept full accounts, pending/null references, monthly adjustments or decision completeness; the separate independent matrix remains mandatory.

Unexecuted: actual daily checkpoint/replay/SQLite backup/deferred append,1GiB guard stop, same-SHA continuation, unresolved-command refusal, recorded default31-day runtime and final digest/independent financial/decision checks. Root heavy unit run was not touched. Source comments/design are not runtime PASS.

Root static review: normal load_room may append deferred decisions. Fresh replay now copies economic archive and backs up whole SQLite into unique replay-data before loading; completed input retained. This is tool preparation only, no replay PASS. Snapshot hash/decision completeness still independently required.
