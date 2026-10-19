# Mixed generation: implementation checkpoint

Status: mixed-company and retailer workflows implemented; final regression in progress. No merge or release yet. Historical checkpoints below retain what was verified at each stage.

## Chosen representation
A company owns existing independent generation market units. Unit IDs remain the keys for physical meters, contracts, nodal prices, reference-price groups and settlement. Company results sum the separately calculated unit results; they must not net deviations before recovery. A company ownership record never adds another generator or doubles province capacity.

The first foundation validates explicit disjoint ownership against authoritative physical assets. Composition is reported as installed MW proportions, not energy shares. Existing assets, generator states, opening contracts and NPC assignment remain unchanged when an ownership record is supplied. This is synthetic training configuration, not a declaration that all real enterprises use this registration arrangement.

## Current scope and boundaries
- Company selection claims every owned market unit together. Unit selection is request-local; separate tabs retain independent actors. Password rotation revokes old room tokens and refreshes all units, including recorded historical assignments.
- Room/account assignment is staged with a recovery manifest and write fencing; individual unit seat IDs remain authoritative for market operations and settlement.
- Each owned unit is excluded from NPC control after its company is claimed. Unclaimed companies still use the existing independent unit NPC policies; joint company optimization is not implemented.
- Declaration counters and gross limits remain per registered market unit, explicitly stated in the UI. No company-wide quota or blended hydro exemption is introduced.
- Synthetic mixed ownership covers a bounded subset of existing assets without new capacity. Mixed-company size labels use total installed MW terciles within the generated roster; these are training categories, not measured enterprise demographics.
- Retail contracts support fixed energy price and wholesale-cost-plus-service-fee training modes. They do not model taxes, grid charges, full corporate expenses or retail contract negotiation.
- Verification evidence and remaining limitations appear in the dated checkpoints below. Scripted browser acceptance and screenshot review are not labeled as blind-user testing.

## Checked locally
- Registry rejects duplicate company IDs, duplicate units and multi-company ownership.
- A 30 MW solar / 70 MW thermal example reports 30% / 70% installed capacity.
- Immutable registry supports room candidate deepcopy.
- Full default roster with a solar/wind/thermal company retains identical physical assets, initial generator states and opening contract quantities compared with the same seed without ownership metadata.

These are focused foundation checks, not a browser or economic acceptance pass. PR16 selection changes remain a separate pending merge.

## 2026-10-19 integration checkpoint (not acceptance)
- Added request-local X-Arena-Unit across room/world/preseason paths, owned-unit picker and per-tab URL context. Multi-unit mutation requests must explicitly select a unit. Reset rotates all company units; old managed tokens remain revoked.
- New management-created rooms build deterministic synthetic mixed ownership over existing assets (at most one third of each local technology pool). This is a training mix, not an observed Qinghai population estimate. Component units are removed from standalone selection.
- Assignment stages room/accounts together with a recoverable roll-forward manifest before publishing. Pending manifests are completed before subsequent HTTP reads/writes. Requires failure/restart verification before acceptance.
- Added enterprise sum of separate unit statements and installed-capacity composition; no deviation netting or blended hydro exemption.
- Added synthetic retail contracts: cost plus service fee (default 5 yuan/MWh) or fixed energy price, configured before room creation. Actual represented-client meters allocate wholesale costs; energy margin excludes tax/transmission/operations. Wholesale ledger remains authoritative; zero-load costs/rounding are separately visible.
- Focused HTTP check passed company allocation, every owned-unit room/world read, foreign rejection, omitted-write-context rejection and password reset/regrant. This does not cover full market/economic/replay or UI acceptance.
- Local browser service and CUA browser are separate environments; CUA localhost refused. Local sandboxed Chromium failed at socket creation. Escalated launch failed bwrap initialization; no security policy changed. Windows CI browser acceptance added; result pending.
- Existing test_management suite: 3 passed, 1 failed at legacy ai-round after clock start; needs reconcile against current clock contract, not ignore or mark full suite passed.

## First acceptance feedback and fixes
First Windows run 39189189870 passed desktop/390px mixed selection, navigation, two-tab unit isolation and retailer panel with zero page errors. Root inspected downloaded screenshots: mobile trading header overflowed despite functional pass. Unit selection moved out of account header into workspace, and explicit page-width assertion added.
Read-only review also found and root corrected: successful world claim returning 403 after ownership changed; stale portfolio ID on a new world room; practice cloning wrong historical portfolio; staged decision evidence indexing into the wrong database; draft keys missing actor; preseason pending-key change on first reload; missing historical per-room grants after password rotation; consumed recovery stage sources. Assignment publication now retains sources until both targets succeed and fences account/room saves while pending. These fixes require rerun; not an acceptance declaration.
The management regression's old ai-round expectation used the now-default automatic clock. Its manual-operation scenario now requests manual clock explicitly; all four existing management tests pass locally.

Cross-month physical/economic probe completed 384 quarter-hours with the default 1,350-subject roster and identical save/replay totals. October finalized; the partial November segment correctly remains provisional. No production or real-money data was used.
Second Windows run 39190159402 passed recovery and trading HTTP checks, desktop unit order placement, and both-width layout/selection checks, then stopped because the browser scenario attempted a hidden mobile-sidebar link without expanding its menu. The scenario now uses the visible “展开菜单” control first. No full-cycle pass claimed from that run.


Third Windows run 39190591707 on df4c347f18a8e4266f41f0babf84f77974d37644 passed the complete visible three-day workflow: two mixed-company members at 1440/390 widths, actual unit sell submissions, organizer clock progression and final company/retailer bill screens, zero page errors. Root and an independent screenshot audit reviewed the final evidence; no new-feature blocker identified. Retail mobile screenshot and a short-lock recovery refinement are included in the final rerun. The cross-month probe additionally passed original/practice company access after password reset. These are documented checks, not proof of absence of all defects or a full-month browser blind test.

Fourth Windows run 39191358960 passed the actual two-company sell/buyer-match workflow and three-day bill cycle, then the newly added mobile retail width assertion exposed a real client-table overflow. The new panel used table-wrap while this page's supported scroll container is table-scroll. Corrected to the existing world-table/table-scroll component, added an accessible scroll-region label and visible narrow-screen hint, and now exercise horizontal scrolling in the final rerun. Fixed-price new-room UI stage was not reached in that failed run.
