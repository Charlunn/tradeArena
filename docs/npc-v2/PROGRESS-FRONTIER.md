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

## Actual current-runtime UI and Windows follow-through (04:00 UTC)

Own cloud Chrome, manual-clock synthetic three-day room `3eb10f18e751`:
organizer progressed 40→41→60→136→156→232→252→288 through displayed
controls without the former 409. Independently logged-in member saw completed
288/288, 100%, and all three daily settlement rows. The download icon first
opens a format popover; waiting for a download at that first click timed out.
After inspecting the actual popover, a single click on its XLSX control completed
the download. This was a test orchestration mistake, not an application download
failure. Downloaded workbook is valid ZIP/OOXML with 97 rows (header + 96
quarter-hours), A1:M97, frozen header, SHA256
`9da800743c053a10fc8df749d3eebb8bdfe261cc1c950967c0045f242fcfc1e7`.
Local UI evidence: `output/frontier-browser/`. This is a three-day UI flow,
not a 31-day human-interface acceptance claim. Daily bills remain provisional
before month-end, as labeled in the UI.

Windows verification-only CI run 38678633855 passed all steps at source
`5d608ad5dce3b7943b0c50039c92c693b89bfb36`: pinned offline build, native
Windows startup, actual launcher, authenticated rooms, saved-data recovery,
public heatmap/forecast checks and market calibration checks. No release was
published. Development artifact 11947797095 (64,778,336 bytes), expires
2026-10-29, API digest
`sha256:d64c0e7b1b51b6e6b7ca16bdfeed4e4e1cc1e37e2227889a2d5c72764dc09fe3`.
CI: https://github.com/Charlunn/tradeArena/actions/runs/38678633855

A fresh current-runtime 1350-entity 31-day run started at 04:00 UTC in
`output/frontier-final-month`, room `frontmonth01`. Final month and independent
replay remain pending; stopped earlier-version archives are not substitutes.

## Final 05:11 UTC update

The current-runtime month and independent authoritative replay both passed;
see CURRENT-ACCEPTANCE.md and evidence/frontier-month-replay-20261015.json.
354046 orders,220066 trades,2976 points; all compared hashes, selected monthly
statements and archive bytes match. Earlier pending paragraphs are chronological.
