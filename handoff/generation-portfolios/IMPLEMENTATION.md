# Mixed generation: implementation checkpoint

Status: foundation only; no selectable mixed company and no new release.

## Chosen representation
A company owns existing independent generation market units. Unit IDs remain the keys for physical meters, contracts, nodal prices, reference-price groups and settlement. Company results sum the separately calculated unit results; they must not net deviations before recovery. A company ownership record never adds another generator or doubles province capacity.

The first foundation validates explicit disjoint ownership against authoritative physical assets. Composition is reported as installed MW proportions, not energy shares. Existing assets, generator states, opening contracts and NPC assignment remain unchanged when an ownership record is supplied. This is synthetic training configuration, not a declaration that all real enterprises use this registration arrangement.

## Remaining integration
- Persist company ownership through room options and reconstruct it before replay (foundation wired; round-trip verification pending).
- Assign all component seats atomically to one account. Do not give the same room token to several seats: current authenticate returns the first match.
- Add explicit active-unit selection with server-side membership checks across management, room APIs, world APIs, stream authorization and decision replay. Do not trust a client-supplied seat ID.
- One company claim removes every owned unit from NPC control. NPC companies otherwise keep independently calculated unit actions initially; joint company optimization is a separate unimplemented behavior.
- Keep declaration counters and gross limits per existing registered market unit in this first representation. Display this scope explicitly, and do not advertise one company-wide quota. Company-wide quotas would need a separately versioned rule and replay key.
- Member chooses company type and size; show the composition and available units after assignment. No list of hundreds of interchangeable names.
- Company-level statements sum unit statements and preserve unit-level details. Never apply one hydro exemption or one blended reference-price class to the whole company.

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
