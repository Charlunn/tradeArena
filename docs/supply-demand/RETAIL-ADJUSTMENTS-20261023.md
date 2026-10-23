# Retail original costs, monthly corrections and known energy margins

Continues748d627 on the existing PR20 branch. Isolated virtual data/accounts;
no merge, release, real money, production data or access/security changes.

## Contract and account semantics

A represented customer has one retailer and one physical meter. It does not
acquire a second wholesale settlement. The registered retailer aggregates the
actual customer meters and faces wholesale energy, contracts and excess/short
recovery. Retail contracts are synthetic energy-only terms, excluding network
fees, tax, funds and operating costs. Energy margin is not company net profit.

- Fixed price: current customer receivable is realized meterMWh×agreed yuan/MWh,
  rounded per customer. Procurement/reference corrections change the company's
  known energy margin, not that fixed-price formula.
- Cost plus: customer receivable is its actual-meter share of currently known
  wholesale costs plus meterMWh×service fee, rounded per customer. Valid later
  recovery-price references can therefore change the current retail projection.
- Recovery reference is scoped by the existing contract book: users use a
  calendar-month/hour sample, generators their own delivery-day/archetype/hour
  rule. A reference from another scope is not invented or borrowed. Missing
  samples stay pending after calendar close. Known spot/contract cash is still
  included; pending does not mean all procurement cost is unknown.
- Original wholesale interval/daily bills retain their sealed reference cutoff.
  Month close uses its confirmed-trade cutoff and appends separate corrections.
  A late sample is not permission to rewrite original bills. Customer tables
  are current cumulative projections, not a separate archived customer invoice.

Sum of rounded client costs plus explicitly unallocated/rounding amounts equals
company known procurement. Zero-meter procurement losses remain with the firm;
they are not shifted to absent customers. Per-client revenue rounding, daily
wholesale-cent rounding and raw interval costs have separate bridges. In cost
plus, service fee minus unallocated cost plus the revenue-rounding bridge equals
known energy margin. A one-cent change is not forcibly removed as a "bug".

## Initial tests and minimum changes

Before changes, paired nonzero-correction list-ledger tests passed both contract
modes, immutable originals and repeated finalization. A streamed ledger failed:
allocation exhausted the iterator and the following statement reader required a
length. Normal member HTTP requests pass lists, so this is not evidence that
those existing displayed amounts were wrong. `retail_contracts.statement` now
materializes its input once; the allocation, pending count and company bridge
read the same published rows. Allocation/formula/price/risk rules are unchanged.

Reusing the prior long-cycle audit-prefix helper exposed its hard-coded roomID.
A new room-identity guard failed with an empty prefix even though originals
existed. It now reads the actual roomID; the retail verifier explicitly rejects
an empty prefix when its audit count is nonzero. Earlier exploratory long runs
are retained but are not represented as final prefix-immutability acceptance.

The member workbench adds contract-specific explanatory text, identifies the
numbers as cumulative published-interval projections, distinguishes pending
recovery costs from fixed receivables, and keeps the source table column order.
No customer-invoice ledger, retroactive contract-switch API or new fee is added.

## Acceptance matrix

Six focused tests cover both modes/nonzero corrections/replay, iterator versus
list, fixed versus cost-plus on the same procurement, zero-meter losses, foreign
customer ownership/non-retail exclusion, and room-bound original audit prefixes.
The independent oracle uses every physical customer meter and original/current
interval cash; it does not use a preset final price/profit or sampled totals.

`python scripts/check_retail_adjustments.py --output /tmp/NEW-empty-path`

This runs two actual NPC-enabled seven-subject rooms, one per contract, seed73,
Oct29–Nov30 inclusive: four generation technologies, a retailer and two different
physical customers (cement and food processing). Opening coverage is explicitly
zero to exercise missing references and nonzero monthly corrections. Enterprise
arrivals and15-minute risk remain on; customers have no independent market
orders, and no scripted trade replaces NPC decisions. There is no battery in
this focused roster; the existing seven-subject storage/NPC33-day job remains.

Each mode compares uninterrupted execution, actual save/load before and after
October close and at Nov15, and a fresh-interpreter final command replay. All20
business/audit components, original bill/ledger/audit prefixes and all5544hourly
positions are checked exactly within each runtime. Final correction processing
is repeated twice without extra charges/entries. Both months must actually have
nonzero retailer corrections. Full client-level original procurement bases,
raw allocated corrections, changed retail projections and company margin bridges
are reported, alongside all pending-reference points. They are explanatory bases
for the same realized meters, not two issued customer invoices.

Short deterministic ledger tests use declared synthetic trades to isolate the
accounting rule. The separate33-day acceptance uses real NPC choices. Different
retail contracts may change those choices; their outcomes are not an experiment
proving one contract generally earns more or physical shortages always raise price.

## Browser and evidence

Flow: member login→enterprise workbench→current retail projection→refresh;
contract-specific explanation and amounts must remain correct and unchanged by
refresh. Both contracts run against real managed synthetic HTTP rooms with an
actual nonzero October correction and pending November references, at1440px and
390px. No UI response is injected. Existing five browser flows are retained.

Browser plugin not available; the repository's regular Playwright path is used.
The local browser executable is absent, so local rendered QA was not run and the
exact failure is retained. No sandbox setting is disabled. Real rendered QA is
performed by the pinned Windows CI browser with sandbox enabled. Local actual
member HTTP smoke passed both modes and repeated reads; it does not substitute
for rendered QA.

Raw pre-fix errors and focused/HTTP results are retained in the evidence folder.
Final-head CI, raw original auditJSONL/SQLite, command archives and screenshots
will be downloaded and SHA256-verified before final acceptance is reported.
PR20 body remains paused; final evidence is saved as a local draft instead.

## Boundaries

Seven-subject33-day correctness is not1350-subject monthly load or real office
LAN/multi-person operation. Pending references and current known energy margin
must not be labeled fully settled net profit. Cross-runtime archive interchange
and empirical market calibration remain unaccepted; history's cold outliers are
still unexplained. All timings describe validation workload, not a speedup.
