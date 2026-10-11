# Teacher archive inspection (supplemental, not GUI directory browsing)

The teacher downloaded training-16ebf9cefd0a.zip through the normal UI. The native desktop had no archive viewer, so GUI browsing of its directory was not claimed. The file was copied with the graphical file manager to the shared evidence directory without moving/deleting the original.

A coordinator then inspected that actual downloaded file using standard read-only `file`, `unzip -l`, `unzip -p`, and `unzip -tq` commands; no new test program was written and the application was not controlled by API.

- Compressed bytes: 134955564
- SHA256: ea7b06eca7333e10e2bb91dfb0611f5121143be77265585c2d3c13ed76a725a3
- 16 ZIP entries, total uncompressed bytes 1960581782
- Full compressed-data integrity check returned exit 0: no errors detected
- manifest room_id 16ebf9cefd0a; physical_rows 768; trades 2; decision_rowid 9; pending_decisions 0
- trades.jsonl records the observed human fills: load_electrolytic_aluminum_003 bought0.325MWh at0.216692yuan/kWh; retailer_001 bought1.0MWh at0.216696yuan/kWh; both fromgen_hydro_001 forOct31 hour10
- Entries include configuration, commands, market_events, physical_rows, interval_ledger, initial_contracts, settlement_adjustments, monthly_adjustment_ledger, final_settlements, trades, decisions, expert_annotations, subject_analysis, order_outcomes and settlements

This establishes an intact real export with corresponding room/trade metadata. It does not establish independent full financial/physical reconciliation or successful replay, and does not substitute for the original UI export workflow.
