# Organizer progression versus arrival frontier — 2026-10-15

Found by actual Chrome on managed manual-clock room20feb9b37406: clock-step
succeeds40→41; immediately ending trading returns409 although both pages show41.
This is a new blocker found during final UI acceptance, not a passed flow.

The request admission gate moves the NPC/human microsecond frontier from
899999999 to900000000 at the same physical interval before the organizer's
strict clock-cursor check. Exact dictionary comparison therefore rejected the
legitimate action. Independent seven-entity real HTTP reproduction confirmed
step200 followed by end-trading409, with unchanged point41.

The fix keeps exact day/point/start/finish/type/key checks and permits an older,
nonnegative arrival frontier only inside the identical physical interval.
Future arrival cursors still reject. Successful clock advancement changes the
physical cursor, so stale duplicate clock requests remain rejected. The browser
confirmation helper already compares physical cursor fields, so its behavior
is unchanged. An independent concurrent duplicate may reject at the earlier
ingress guard(400), rather than the later cursor guard(409); only one advancement
is allowed. No automatic retry of unknown business requests is added.

Root regression failed before the fix on the exact same-point case;8 focused
arrival/runtime checks pass after it. Final browser recheck and current-runtime
full-month/replay are pending. Prior candidate month runs are retained as partial
archives, not counted as final acceptance. Current fingerprint:
ecdf80442dfa352b893b3a1d8c9fd4c66cb1b24fb8396d1250bbbc0d8d77fa01.
