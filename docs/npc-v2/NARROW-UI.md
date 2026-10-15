# Narrow terminal regression (2026-10-14 UTC)

Actual own-cloud Chromium, 400 × 606 CSS pixels: a normal window at 125% zoom,
not a physical phone or claimed 390 px emulator. Developer tools were disabled
by browser policy; no policy or security setting was changed.

The visible test found a real legacy-style collision: below 850 px, the old
compact mode hid all six bid/ask columns and positions, while the source-shaped
renderer no longer populated the compact replacement cells. The result showed
periods and buttons but omitted decision-making prices. This was not a passed
mobile flow merely because submission buttons could be clicked.

Restrict the legacy compact selectors to non-source-shaped bodies. The current
terminal now retains all 13 economic columns in its existing 1210 px horizontal
scroll area; desktop column order and widths remain intact. Small-screen toolbar
inputs fit their container. The menu toggle's accessible label now describes its
actual expand/collapse action. No new navigation or product design was introduced.

After correction all 13 header widths were nonzero in the live DOM, bids and
prices were visible in the screenshot, the 60 MWh/80 yuan-MWh quick declaration
modal fit the 400 px viewport, and the declaration moved quota 698 → 697. Final
cancellation confirmation and desktop recheck are recorded in the next checkpoint.

Final checks: cancellation completed once, quota 697 → 696, working quantity
returned to zero and available quantity to 63.596 MWh. At 1180 × 757 CSS pixels,
all 13 desktop headers retained their prior widths (1210 px total table). The
same 1350-subject room recovered after a real process restart with date 10:15,
member identity, both cancelled order histories and quota 696 unchanged. The
recovery notice became hidden and trading controls were available again.
