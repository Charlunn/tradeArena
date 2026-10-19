# Subject allocation and mixed generation work in progress

## Implemented allocation
Members and individual organizer assignments select kind, category/industry and size; server allocates an unoccupied matching actor while holding room/account locks. Bulk organizer assignment uses the same categories and previews concrete assignments. Current page room ID is sent and checked. Fresh overview is required after submission; failed bulk preview is discarded. Existing explicit actor-ID API remains supported.

Windows real-browser run 38843553001 at 4302f0642c18e6657e4b86289612839091d1560b passed member desktop/390px choice, simultaneous same-category allocation with distinct actors, refresh persistence, individual organizer industrial assignment and bulk wind assignment. Follow-up removed obsolete truncation text and unused renderer; latest run still requires verification.

## Not implemented: mixed generation
One economic actor must own several physical components. Current Participant has one archetype and PhysicalWorld uses actor ID as a single asset/state key. A mixed label alone is invalid.

Required invariant: orders, contract position, action count and settlement actor remain singular. Component meters must not also be inserted as duplicate actor meters into physical balance. Actor forecast and metered energy aggregate components. Each component retains its own weather sensitivity, ramping, maintenance and fault state.

Required paths: roster snapshot and room configuration; physical asset/state generation; day-ahead generator plans keyed by asset owner; actor forecast and initial contract construction; continuous and preseason volume limits; NPC observation; settlement/reference grouping; own-resource display and exports; restoration and authoritative replay.

Capacity proportions mean installed MW, not realized energy. Component capacities and their derivation must be explicit. Do not silently normalize separate technologies in a way that changes requested proportions. Do not add mixed assets on top of an unchanged fleet and accidentally double provincial capacity. Pure configurations must preserve prior behavior exactly.

Same-node portfolios permit existing actor nodal settlement. Cross-node portfolios require explicit aggregation/settlement design. Hydro exemption cannot apply to an entire mixed portfolio merely because it contains some hydro, nor can the hydro component's treatment be silently discarded. This is a rule-design prerequisite, not a cosmetic dropdown change.

## Existing atomicity limitation
Assignment changes live room then writes room and management separately. Normal locking prevents duplicate seats, but persistence-failure recovery needs additional attention; current browser pass is not a full failure-atomicity certification.

## Other open work
Cold-start contract construction and synchronous SQLite evidence indexing delays remain separate performance work. Published portable release remains rc.2; PR15 merged into develop separately. No allocation or mixed-generation release has been issued.

## Official-rule clarification (2026-10-16)
The proposed single economic/settlement actor must not be treated as a universal mixed-plant rule. Qinghai 2026 medium/long-term rules Article140 require separating output of units sharing a meter where separate settlement is required. Articles154–155 preserve aggregation-resource and import/export settlement distinctions. National metering/settlement rules Article23 require metering or agreed allocation for the minimum settlement unit. Registration eligibility alone does not imply consolidated settlement.

Sources:
- https://xbj.nea.gov.cn/dtyw/tzgg/202602/P020260228725127988554.pdf (Articles21,140,154–155)
- https://hbj.nea.gov.cn/xxgk/zcfg/202411/P020241129460077162324.pdf (Article7)
- https://www.nea.gov.cn/20250808/7f95f94550d64fa7bb428972a5b237e4/202508087f95f94550d64fa7bb428972a5b237e4_25df7a7e0fa5bd47e0a35a4bad2199bd96.pdf (Articles8,23)

Revised engineering direction: one user-facing enterprise portfolio with explicit component-to-trading-unit and component-to-settlement-unit mappings. Forecast and realized energy may be aggregated for display; calculate unit-level contract/recovery/settlement first and then aggregate portfolio financial results. Do not invent a mixed reference-price pool or proportionally apply hydro exemptions without the applicable spot-rule basis. No mixed-plant economic implementation has been enabled.
