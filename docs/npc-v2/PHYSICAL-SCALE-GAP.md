# Physical scale gap, 2026-10-14

Status: diagnosed, not calibrated. This does not reopen the resolved code-continuity issue and does not constitute NPC acceptance.

## Evidence

The verified final-month market contains 349,546 original orders, with median original quantity 0.394 MWh. Default seed42 October3 buyer forecasts peak below18 MWh/hour. These are synthetic observations, not a measured real-market distribution.

All current industrial base profiles use rated_mw=5.8. At generation_scale100, room construction multiplies industrial profiles by5, then production applies base load factor0.07, size weight and seasonality. A large weight5 factory therefore has nominal gross peak5.8*5*0.07*5=10.15 MW before seasonal variation; fixed production, auxiliary scheduling and own generation further change net purchased energy. Generation, residents and network use different base scaling. The single-order50 MWh cap is not the cause of missing physical demand.

The user's300 MW example must be represented with coherent asset and net-load quantities. A steady300 MW net load means75 MWh per15 minutes and300 MWh per hour; existing contracts and outstanding orders reduce the amount still to purchase. A300 MW nameplate is not automatically300 MW net demand.

Current shared15-minute physical world contains generation, industry, resident demand, imports, storage and dump. It does not implement an independent export boundary. The separate monthly sandbox's38 TWh export planning input must not be represented as already included in the shared room. Dump is not an export contract.

## Data boundaries

The user supplied243 days and23,328 complete15-minute clearing observations forJanuary–August2026. Their volume definition is MWh per interval. The file's geography, coverage and aggregation are not independently established. Its mean7,633.394 MWh per point converts to30,533.576 MW for that covered interval, not a proven provincial load figure. Do not multiply modeled demand by4 or by a ratio to that dataset as a purported calibration.

Observed price-floor80 frequency is54.40% overall and98.78% duringhours10–17; evening18–23 average317 yuan/MWh. These are useful regime targets, but an October synthetic month is not a season-matched replication. Raw private observations remain outside Git.

## Next bounded implementation decision

Define versioned physical quantities before changing NPC quotes or sizes. A configurable synthetic common-scale transformation must cover generation/minimum/ramp, industrial and resident load, self-generation, import/network capacity, hydro inventory/inflow/energy budget, storage power/energy, contract quantities and quantity limits. Keep prices, efficiencies, probabilities and time dimensions unchanged. Such a transformation preserves an existing synthetic regime; it is not itself a realistic province or enterprise distribution.

For a heterogeneous enterprise roster, choose explicit documented synthetic capacities by sector, then rebalance physical supply and delivery constraints. Do not label guessed proportions empirical. Do not inflate declarations beyond actor-private forecast exposure merely to create visually large orders.

Acceptance needs pointwise energy conservation, forecast/actual/contract unit agreement, retail customer single-counting, physically feasible large-entity declarations within action budgets, and price-regime checks. Flexible production must remain constrained by each factory's actual process. A scalar applied only to order quantities is unacceptable.

## Final-month hourly outcome check

Read-only restoration of the verified archive confirms that noon and evening cannot be described using only the overall fusion-price average. At12:00, modeled RT mean114.8yuan/MWh, floor share82.3%, DA mean93.0 and fusion VWAP101.4; at16:00 RT269.0, floor share0%, DA195.0 and fusion196.6. At17:00 RT426.5, DA301.9 and fusion258.0. At18:00 RT427.2, DA400.6, yet fusion209.2. Forward fusion contracts precede their realized delivery, so such spreads are not proof of an irrational individual trade, but aggregate performance needs risk- and forecast-aware investigation.

The user's Jan–Aug floor observations therefore cannot be claimed as matched: the synthetic October low-price window ends much earlier. This is a diagnosed regime mismatch, with seasonality and uncertain data coverage explicitly unresolved. The exact24-hour breakdown and archive hash are in evidence/arrival-hourly-prices-20261014.json. The reproducible diagnostic only reads a completed isolated synthetic archive and preserves its checksum.

## Implemented opt-in common quantity experiment, 2026-10-14 05:46 UTC

New rooms may explicitly set roster_settings.physical_quantity_multiplier from1 through100. Default1 preserves existing quantities. This is a synthetic quantity experiment, not inferred provincial or sector capacity. Fresh physical assets, ramp/energy/water budgets, self-generation, network, imports, residents, storage and order quantity caps scale together. Prices, time, weather, failure probabilities and action counts do not. Network base MVA scales with capacities, preserving DC angles. Existing absolute snapshots are restored once and are bound to matching multiplier metadata; partial or relabeled snapshots are rejected. No existing room is migrated.

Runtime fingerprint b82cc6ff228b08dc47b4584c51def6209fe48cc2e306237cda2b173a4c28279c is a NEW candidate. Old finished archives still require their original engine. This change does not inherit the preceding runtime's whole-month or browser acceptance.

21 focused/shared-physical/receipt checks passed in15.455s, including scaled water/storage/forecasts, real dispatch, fresh archive replay and metadata rejection. The first test attempts exposed test-fixture room-ID length and four/six-decimal quantization mismatches; fixture IDs and precision-aware comparison bounds were corrected without loosening production balance enforcement.

Independent full-roster paired experiment:1350 subjects,96 physical points, same seed, multipliers1 and30, NPC disabled. Maximum demand deviation from exact30x was0.004973MW from existing rounding; maximum RT price difference1.14e-13yuan/MWh; maximum scaled meter-balance residual1.79e-10MWh. Completed in21.53s. Largest gross factory capability307.545MW includesOctober seasonal factor; largest buyer hourly forecast539.4127MWh is a retail portfolio, not a single factory. Single-order cap1500MWh remains a limit, not a demand target. Exact result and reproducible script are committed.

This establishes a coherent experimental quantity mechanism. It does not calibrate real enterprise shares, implement export schedules, repair the low-price-window mismatch, prove all NPC strategies rational, or complete final UI/full-month acceptance.
