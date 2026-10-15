# Findings (in progress)

- FE-01 major: first public-world request failure cached its key before success, preventing retry at same simulation point. Reproduced with Edge offline on first realtime-ratio visit, then restored network: room polls recovered but chart stayed empty with Failed to fetch. Fixed by caching only successful response, room-id validation, bounded retry eligibility and non-destructive redraw. Repeated the same native Edge offline-first-entry scenario after fix: restoring network retried world request (HTTP200) and restored points without reload or changing simulation point; passed.
- FE-02 medium: Office Excel formatted numeric values containing thousands separators remained strings. Fixed conversion for strictly grouped numeric strings while preserving leading-zero IDs and literal formula-looking text. Actual generated OOXML parsed with openpyxl and passed.
- FE-03 minor: seller settlement selector labelled user-side report. Label now reflects generator side; no accounting logic changed.
- FE-04 performance: repeated polling replaced unchanged query DOM. Cache rendered content; unchanged results preserve DOM/focus/scroll. Browser monitoring baseline heap approx 4–9 MB with collection cycles; 3s room response about606kB and21–42ms on this localhost room. Network size remains a deployment capacity consideration; this is not a production load test.

GUI checks so far: offline operation disabling and reconnect; invalid 2026-02-30 rejected, corrected in place; contract96→24 first-point quantity .039360→.157440; current-seat buyer/seller profile; batch/detail Excel downloads. See previous limited increment report for exact artifacts.

- FE-05 medium: 390px header squeezed username/menu out of viewport and retained empty rows from hidden mobile tabs. Fixed narrow-only flex sizing, concealed redundant unit legend in header, restored tabs/breadcrumb visibility; verified account dropdown/profile at390px. Desktop shell unchanged.
- Unchanged room payload now skips full legacy/market DOM rebuild; query content separately skips equal markup. Pending/network recovery still forces redraw; fresh world-data requests still run. Performance retest pending.

Additional native Edge regression on fresh room43ac1c213a00 (1350 synthetic actors, NPC off): Excel template downloaded, filled externally with two0.1MWh/160yuan orders, imported through native file chooser. Confirmed successful import, not a parser bug (explicit Open worked). Double-click batch submit consumed one allowance700→699 and created exactly2 orders. Seller quick0.1MWh order filled once; both screens refreshed to160 and changed net holdings. Double-click cancellation consumed one more allowance699→698; refresh retained results, history2orders/1fill. Screenshots saved in engineering evidence. Current scope is same-profile tab sessions, not an independent-context isolation claim.

Narrow390 final: existing menu initially folded; tabs, breadcrumb, account dropdown and profile reachable. Profile correctly shows2orders/1fill/0.1MWh, current-room only; no new console errors visible. Seller settlement label verified发电侧日清分核对单.

FE-06 minor: organizer operation feedback from prior completed room persisted after creating a new room. Added display-scope reset for transient feedback and retry UI state on room/account change, without deleting any stored pending operation. Native Edge regression passed: ended43ac1c213a00, then created empty room68ae08893165 in the same page; prior completion feedback no longer displayed. Focused component check also verifies original pending records survive switching away and back.

Full native UI3-day closure completed:43ac1c213a00 ended Oct14point96; buyer profile2orders/1fill/0.1MWh and known issued amount4601.98, explicitly provisional not monthly final. Logout confirmed by server; browser Back returned to login rather than private page.

Recovery check in progress: stopped8790 cleanly at shell prompt, copied entire data directory to private stopped backup and independent restore directory; SHA256 matched all7files. Started same code against restored directory on8790; initial recovery notice automatically resolved for empty room68ae08893165. Loading completed room43ac1c213a00 next. Original data untouched.

Backup restore UI passed: completed room43ac1c213a00 recovered automatically to endedOct14point96,total288/288; original participants and last4clearing rows visible, each cash difference0. Empty current room also restored. No archive fingerprint override or original data modification. This is same-code recovery, not a cross-version rollback rehearsal.

Independent-context check: new Edge InPrivate window navigated/manage and required login rather than inheriting qa administrator. After syntheticbuyer login, only member/waiting-assignment view appeared. Direct organizer-world URL showed no organizer permission and no teacher data. Normal-profile administrator still viewed full own synthetic ended room.
