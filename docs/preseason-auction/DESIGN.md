# Optional pre-fusion centralized auction

Status: implementation candidate; full browser and scale acceptance still pending. 2026-10-15.

## Evidence and authority

- Qinghai 2026 power medium/long-term market rules, effective 2026-03-01:
  https://xbj.nea.gov.cn/dtyw/tzgg/202602/P020260228725127988554.pdf
- Official interpretation: https://xbj.nea.gov.cn/xxgk/zcjd/202603/t20260320_298288.html
- User supplied four offline HTML captures and one Excel-template ZIP. Read their embedded iframe `srcdoc`, not merely outer shell text. Do not fetch real platform links or upload source captures/company identifiers.
- The supplied historical multi-month announcement explicitly selects marginal-price clearing. Its example has three months, 24 hourly products each, sealed declarations, latest valid submission replacing earlier declarations, integer MWh and prices to 0.001 yuan/MWh; displayed bounds 80–284 yuan/MWh. These are that notice's parameters, not universal market limits.
- Excel has 72 data rows, 17 columns. First five carry platform identifiers; simulator must generate its own room/product/actor identifiers, never trust imported identity fields. Editable quantity/price columns are M/O; system-owned status and quote time cannot be imported as authority.

## Scope

An optional room-creation setting, disabled by default. Enabled rooms have preparation, sealed bidding, cleared/result review, then ordinary fusion training. Every actor passes through the same stage; zero bidding/abstention is allowed. No forced purchase or minimum hedge ratio. Existing independent synthetic auction in `arena/auction.py` is not this feature and cannot be advertised as Qinghai-compliant.

Preparation allows subject assignment. Organizer opens sealed bidding after members are ready; this locks participant assignment. Closing the common deadline freezes every declaration, clears atomically, then permits formal fusion start. No physical delivery, fusion orders or NPC continuous-market attendance before clearance. A manual organizer close is the first implementation; a timed deadline must use one server-authoritative operational clock and must not auto-catch-up across restart.

Opening contracts: when enabled, replace randomly allocated synthetic opening cover with the auction outcome (default zero baseline cover), rather than adding auction volume on top without disclosure. Explicit separately configured legacy/yearly contracts, if later supported, must consume the same quota. Disabled rooms retain existing behavior. Initial UI must explain this difference.

Products are grouped by calendar month and hour across the configured training delivery range. Full-month products follow Article65: monthly hourly quantity divided across calendar days, then four quarter-hour settlement points. A partial-month training interval must be labeled as a synthetic restricted-date product and divide across its explicitly listed eligible dates; never pretend that its total is a full-month contract. No delivery outside the configured room or duplicate volume.

## Declaration and privacy

- Same visible declaration form, precision, forecast/capacity basis and deadline for humans/NPCs.
- All rows submitted as one validated replacement revision; invalid input leaves the previous revision intact. Submission receipts and retry identity prevent duplicate replacement or ambiguous feedback.
- One side per actor/product; sellers cannot self-match and retail customers cannot trade independently of their retailer. This first version treats VPP as a buyer in preseason, as explicitly shown in the notice. General two-way VPP preseason bidding is out of this version.
- Validate own forecast/capability, existing net cover, already reserved declarations, quantity integer MWh, price tick and announced bounds. Forecast is not realized metered energy.
- Before close, participants can see only their own bid and status; no other actor's quotes, volumes, ranking or demand/supply aggregate leaks via HTML/API/downloads/public display. Organizer sees readiness, not hidden individual strategy in participant mode.
- Excel import validates schema, room/actor/product ownership, duplicates, non-finite values, dates, bounds and quantity precision; protected metadata is generated anew. No formulas executed, macros/links ignored/rejected, ZIP expansion bounded. Preview and one confirmation before replacement. Zero quantity clears a row; skipping entire stage is allowed.

## Clearing

Article69: buy descending/sell ascending; price ties prorated by declared volume. Submission order cannot determine allocation. Support this first release's announced uniform marginal mode only; do not quietly mix with pairwise average pricing.

Determine maximum feasible traded volume and compatible marginal price interval from aggregate step curves. If one side's marginal step fixes the intersection, use its price. If curves leave a valid interval after exhausting the short side, use the midpoint of lowest accepted buy/highest accepted sell as specified. Multiple/discrete-boundary ambiguity must be documented as a synthetic convention, not falsely attributed to official text.

Allocate better-price tiers in full; marginal tiers proportionally. Deterministic rounding residual uses an announced participant-stable rule independent of arrival time. Prefer exact decimal/rational quantities throughout allocation and daily split; all outputs conserve both sides at chosen settlement precision. Clear empty sides/no overlap as a successful zero-volume outcome. Repeated close is idempotent, never creates contracts twice. No self trade; one-side-per-product simplifies matching.

One result price per monthly-hour product. Register signed daily allocations ONLY in the compact opening book, replacing synthetic random cover; never also register Market trades. Preserve authoritative paired matches separately. The zero-net clearing intermediary is not an outside buyer/seller. Fusion action/gross limits cover fusion submissions; opening cover consumes portfolio capacity. Reuse existing position/cash/reference/recovery/settlement mechanisms. Do not post final month cash at pre-auction time. All contracts must be inside the same replayable room transaction as the close result. Save failure publishes neither partial fills nor a closed phase.

## NPCs

NPC sealed bid plans use participant-local production/load forecasts, known scenario/weather/maintenance, public price priors, risk/coverage preferences. They cannot inspect human/other NPC sealed bids, future prices or realized load. Heterogeneous coverage includes zero, partial and high cover; it is not a single random one-size price or guaranteed full contract. Auction outcomes update ordinary NPC residual demand/portfolio before fusion attendance starts. Bids are generated/journaled at shared bidding phase entry (not opportunistically after observing human quotes). Performance uses shared immutable forecast computation with per-actor observations, no thousand concurrent model calls.

## Acceptance

- UI-first: organizer enables, assigns, opens; buyer/seller independently inspect template, edit/import/confirm, revise/abstain, close, review, enter fusion; disabled mode skips cleanly.
- No premature fusion or public bid leak via any API/export/display. Reload/restart maintains sealed phase and revisions. Timed/manual path must share cutoff boundary.
- Same-price proportional fairness with order permutations; intersection/interval midpoint; equal-price, empty-side, no-overlap, partial fill, decimals/tail allocation, zero bids, invalid replacement, duplicate close.
- Sum monthly allocations = sum daily contracts = sum quarter-hour energy; signed quantity and cash balanced; positions/remaining fusion capacity/settlement use those exact records.
- Synthetic multi-actor behavior: meaningful cover diversity, no ghost contracts for abstainers, no future-information advantage, realistic remaining quantities under action limits.
- Save/reload/replay exactness, memory/runtime with1350 subjects, clear frontend failed-state responses. Completion requires actual browser evidence, not syntax alone.

## Separate immediate corrections

The enterprise NPC standalone `ai-round` button is obsolete: these rooms use shared-clock attendance. Hide and guard it for enterprise mode, retain baseline only, show shared-clock instruction. Existing terminal room restore failure must stop auto-polling; startup should preflight incompatible archives without modifying them. These static/launcher corrections preserve the released economic fingerprint and are separate from the auction engine change.

## Candidate-specific numerical conventions

- Declaration quantity integer MWh; allocation unit1e-9MWh; proportional tails largest remainder with stable actor key, never arrival time. Pairwise dated splits aggregate before float conversion. Quarter settlement divides hourly quantities by4 without re-rounding.
- Crossing example: buy10@100+20@70; sell10@80+20@90 yields10at85, midpoint of the common vertical interval80–90 (declared discrete simulation convention).
- Short-side exhaustion example: buy10@100+10@90; sell10@50 yields10at75, mean of accepted lowest-buy100/highest-sell50 under the no-intersection rule. The90bid remains unmatched despite exceeding the resulting price. This is price-priority with finite supply and the explicit accepted-quote-midpoint convention, not a claim of a Walrasian equilibrium or of filling every bid better than final price in the no-intersection case.
- Limits are conservatively derived from minimum own daily forecast in the product×announced coverage ratio×datecount, floored to integerMWh; exact integers remain eligible. Display the own-forecast basis.
- Before final release confirm these staircase conventions against a real outcome sample if available; do not present them as a fully calibrated real exchange.
- Aggregate opening-book entries use a zero-net clearing account; matched volume and two-sided allocated volume are distinct. No nonzero contracts outside the training interval; zero padding is not counted as a contract.
