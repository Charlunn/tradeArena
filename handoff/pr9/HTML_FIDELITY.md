# Source-first interface reconstruction (in progress)

Authority: user-supplied 2026-10-12 archive, 17 HTML states and one declaration workbook.
Archive SHA-256: 324276153ba9158a624ed7038541e5e407591af1ef24d412a6af242ef7f9bedc.
The real captures remain private and outside the repository. No production scripts or endpoints are used.

The user requires two stages: faithful appearance and interaction first; user acceptance; only then usability changes. Implementation and browser verification are performed directly by Veylo, as requested.

## Preserved baseline

Source baseline e174fb0108e15016e4f3df1b88d498e23b398c38; existing paused PR9 results remain historical, not acceptance evidence for this frontend.
Only frontend files are being changed. Engine, permissions, orders, counting and ledger rules are retained.

## Source-derived contract

- Outer shell: 50px header, 256px collapsible menu, 36px tabs, 35px breadcrumb
- Element medium input/button height 36px; card body padding 20px
- 24-hour market: original column order; 57px header, 47px rows; per-hour blue/red actions
- Quick declaration: 580px centered dialog inside workspace, margin-top 15% of workspace height; 100px form labels; direction, daily quantity, total quantity, price
- Bulk declaration: full workspace overlay, 600px table, 42px header, 47px rows
- My trades: full workspace overlay, separate orders / fills tabs, period and side filters; original headers and order
- Expanded depth: 15/24 market pane, 9/24 detail pane, previous/next hour, ten buy/sell levels
- Contract curves: start/end filters, 96/24-point selector, quantity / weighted-price tabs, horizontal point columns
- Spot information: date filter, chart and horizontal 96-point table
- Announcements: Monday-first six-week calendar, month navigation, below-calendar trading list
- Settlement: source filter grouping, table actions, anchored download file-format popover

Inline widths for automatically sized columns and canvas bitmaps were frozen at capture time (e.g. 2289px canvas). These are recalculated for the current workspace rather than treated as intrinsic minimum sizes. Real company data, real logos and CA access are not copied into the simulation. Generic source component fonts and navigation icons may be reused offline after inspection.

## Explicit data / interaction boundaries

- Saved HTML is a rendered state, not a complete application source tree. Supplied scripts are not executed. Interactions are connected to existing simulation APIs and validated separately.
- Day-ahead prices remain the existing model's labelled forecasts. Day-ahead cleared volume and supply-demand ratio are unavailable and must be left blank, never synthesized for visual completeness.
- Real-time total currently uses the published model's net generation; ratio uses net generation divided by requested load. This is explicitly labelled and does not claim equivalence to the real exchange's bidding supply-demand definition.
- Real CA signing, settlement signature confirmation and dispute handling are not implemented by the simulator; controls are disabled with explicit descriptions.
- Bulk template now uses the supplied 13-column XLSX schema, with synthetic room/subject identifiers. XLSX stored/deflate data and shared/inline strings are supported; formulas, encryption and external sheets are rejected. Existing CSV import remains supported. Browser export and two-row deflate XLSX import verified; broader spreadsheet interoperability is not yet claimed.
- Test setup uses a new isolated local data directory. First launch via runpy caused the server module lookup to resolve the wrapper; corrected to the canonical python -m arena.server entrypoint. The created room was preserved and read back, not duplicated.

## Acceptance status

Source-covered first-pass implementation and direct desktop UI walkthrough completed on 2026-10-12. Awaiting the owner’s fidelity review; not an assertion of pixel-identical or complete production-platform parity. No merge, release or deployment has occurred. The chronological notes below include intermediate pending items; the final checkpoint supersedes them.

### Direct UI verification, 2026-10-12

- Isolated room e80548680e17 created via UI, NPC disabled, three-day training range
- Virtual buyer assigned to synthetic industrial entity; virtual seller assigned to synthetic hydro entity, both via UI
- Start completed and read back at point 40/96, manual clock paused, active contract trading window
- Buyer login and room navigation verified; new source-derived shell and full market table rendered
- Verification is ongoing; this is not a complete acceptance result

- Buyer quick declaration at 00:00: 0.100 MWh at 160 yuan/MWh submitted once; pending quantity became 0.100 and allowance decreased 700→699. My-trades page displayed the order. Selected cancellation succeeded; status showed 已撤销, cancelled quantity 0.100, open quantity 0.000; allowance became 698.
- XLSX template export initially failed because a new static script was not in the server allowlist. Adapter was folded into the existing room.js asset; no server/engine modification. Export then appeared in the native Edge download UI.
- Two-period compressed XLSX imported through the native file chooser; checked rows 00:00/01:00, quantity 0.1, total 0.100, price 160 visibly correct. Batch submission read back successfully: two 0.100 MWh buy orders at 160 yuan/MWh at 00:00 and 01:00. Batch counted as one operation, allowance 698→697.

- Expanded depth and next-hour navigation verified with the two submitted bids, 10-level rows and source 15/24–9/24 split.
- Contract quantity/weighted-price tabs and 96/24 selector exercised. Found fixed 8090px minimum causing 24-point columns to stretch; changed width to source column sum based on chosen points, then verified 24-point rendering.
- Real-time price/volume and supply-demand pages exercised. Corrected chart point x positions to match 00:15…24:00 headers, permitted negative y-range, wrapped long synthetic metric names to avoid overlapping the first value. Final post-fix full table evidence pending.
- Announcement calendar and list exercised. Restored source explicit column widths [50,172,110,110,140,140,140,140,140,120] and wrapping to remove overlapping trade names; verified list after fix. Navigation now resets workspace scroll on changing pages.

- Seller quick form: buy disabled, sell selectable; submitted 0.100 MWh at160 yuan/MWh once, matched the existing buyer order. Seller fill list showed quantity0.100, price160.000 and correct side. Engine Trade has no execution timestamp; source-shaped 成交时间 field remains — rather than inventing one.
- Administrator is advancing the new isolated room via UI to generate settlement records; no old-room data modified.

- Source quick-modal title is an el-dialog__title span with 18px/24px normal weight; restored 400 instead of the first-pass 550.
- Still pending: full final bill and download popover, exact CSS comparison for remaining source states, source menu/style-switch states not supplied in captures, full-browser final pass. Header style switch is currently only a source-shaped label, not a completed interaction. Source CA and dispute controls remain explicitly unavailable.

- New room completed all three days through administrator UI and read back ended at2026-10-14 point96. This does not mean financial finality: monthly recovery remains provisional until month-end.
- Settlement list displayed all three synthetic daily bills. Found file-name/format overlap in download popover; restored source 293/100/80 column allocation and verified. Also found background polling replacing an open popover; blocked redraw while it or a selected bill is active and changed bill selection identity from row index to delivery date. Single CSV and JSON downloads verified through Edge download UI after the polling fix; selected-date batch verification in progress.

- 03:56 UTC: single CSV, single JSON and selected Oct12/Oct14 batch JSON downloads visibly completed in Edge. Selection persisted across polling. File-content audit remains separate. Real-time 96-point first-column wrapping verified after the fix.
- Further source inspection found settlement details are a paperclip icon, not an inline amount summary; restored that source affordance and exact fixed column widths, retaining synthetic amount/status detail in the existing modal. Generic Element UI WOFF from the supplied HTML is embedded with a unique font-family alias for source glyph fidelity. No production scripts, identity or data are copied. Paperclip opened the correct dated 96-point settlement detail through UI.

## Required final delivery
User requested screenshots of every recreated page on completion (2026-10-12 03:59 UTC). Include named page captures plus source-covered modal, expanded detail and trading states; do not deliver interim captures as final acceptance evidence.

- Restored source date-field YYYY-MM-DD text rendering and left calendar icon independently of browser locale. Calendar selection delegates to the native browser picker because expanded Element date-popup state is absent from supplied captures; this is an explicit remaining interaction-style difference, not an exact replica claim. UI selected2026-10-13 and read back correctly. Invalid calendar dates are rejected on query, with editable correction.

- Date-filter regression: invalid2026-02-30 was rejected with an inline browser validation message; correcting to2026-10-14 allowed query and restored the corresponding curve. Native popup selection of2026-10-13 also changed the queried curve.

- Final source-page walkthrough found synthetic announcements generated deliveries beyond the room training end. Corrected list/calendar eligibility to the existing engine delivery offset and the lesser of selected month-end/training end. No engine changes. A three-day Oct12–14 room has an Oct12 announcement for Oct14 only; Oct14 must not advertise Oct16–31. Browser recheck passed: Oct12 calendar selection produced exactly one Oct14 delivery announcement, and Oct14 no longer advertised outside-range deliveries.

- Final-state screenshot/interaction room3c692fdf69d2 created via UI with the same three-day Oct12–14, seed42, manual clock and noNPC. Existing virtual buyer/seller assigned to load_electrolytic_aluminum_005/gen_hydro_006. Start submitted once at04:16 UTC and read back at40/96, trading stage, two assigned members. Original ended roome80548680e17 and its bill evidence retained.

- Final-room UI: buyer quick00h0.100MWh@160 submitted once; open0.100, remaining allowance699. New-room XLSX successfully imported00/01h0.100@160 with only those two rows selected; batch submitted once at04:21 UTC, readback pending.

## Final checkpoint — 2026-10-12 04:36 UTC

- Final-room batch readback succeeded: 00h open0.200 and01h open0.100; allowance699→698. Seller then sold00h0.100@160; both buyer position and seller fill reflected the match. Remaining00h0.100 was cancelled through the source-style cancellation dialog, allowance698→697. Final order list visibly contains one open01h order, one cancelled00h order, and one fully filled00h order.
- Fixed expanded-depth price text pushing the next-hour button out of the panel; constrained the text span and retained full text in its title. Previous/next hour rechecked.
- All17 supplied state aliases have named final-candidate screenshots; wide tables and tall chart pages have paired views, plus cancellation confirmation and final readback. Screenshots contain synthetic accounts and simulation data only.
- Narrow390px view checked through Edge device emulation: sidebar collapses and date query is operable; dense desktop charts/tables still require horizontal navigation. This is not mobile UX acceptance or the postponed phase-two audit.
- Remaining fidelity boundaries: native calendar popup replaces the uncaptured Element popup; header style-switch is a source-shaped label without an alternate theme implementation; unavailable day-ahead volume/ratio and execution timestamps stay blank; CA/signing/dispute functions are unavailable. These are disclosed, not counted as complete production-platform interactions.
- First-phase review package does not certify engine-wide PR8 acceptance, monthly accounting finality, or a release. User review precedes phase-two UX changes.

## Owner feedback applied — 2026-10-12 04:56 UTC

Owner confirmed visual similarity and requested removal of unavailable sidebar entries plus a default home from an additional HTML capture. Parsed the supplied homepage as inert HTML: greeting102px, source7/10/7 cards and lower calendar. Implemented simulation-specific greeting, training state/date/progress, own pending orders/action allowance/fills, recent orders, working shortcuts and simulation-date calendar. No production labels/data copied.

- No hash or unknown page now opens home; explicit fusion route still opens market. Home is no longer an alias for announcements.
- Removed unavailable day-ahead-ratio menu, auxiliary auction/auction-result menus outside this supported replica, dead theme-switch and decorative duplicate menu selector. Existing underlying auction engine remains untouched. Kept actual chart/query/contract/settlement workflows. Search hides empty groups.
- Direct cloud Edge check: empty-hash default home, reload, shortcut into fusion, back to home, current own-order/remaining-allowance numbers verified. Home calendar shows simulation date. Screenshot saved for owner review.

## Source navigation hierarchy correction — 2026-10-12 05:02 UTC

Owner clarified hierarchy. Read actual el-tree-node parents and indentation in latest home HTML: home is root leaf; 中长期交易 is root group; 融合交易 is nested group; announcements/trades/results are its children; contract curves are a second-level leaf alongside fusion. Replaced flat navGroups with recursive semantic tree, source18px depth increments, independent collapse, and auto-expansion of active page ancestors. Browser verified root home, collapsing fusion preserves sibling contract page, and shortcut reopens active ancestors. Logo options A–D drawn as original standalone SVG; not yet chosen or applied to favicon.

## Owner-supplied brand applied — 2026-10-12 05:19 UTC

Owner supplied virtual-power-trading-brand-kit(2).zip and requested direct use. Inspected SVG XML (only svg/title/desc/g/path, no scripts or external resources) and PNG appearance. Preserved supplied geometry and colors. Full white variant used on dark headers; color variant on login; supplied simplified favicon replaces emoji/old lightning across all HTML pages. Three original SVG assets retained under static/brand; full marks are embedded as data-image resources to use existing server routes without backend changes. Browser verified room/home and login rendering and new tab icon. No PWA installation, service worker, publishing or security configuration changes.
