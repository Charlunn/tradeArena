# Terminal settlement and CSV review — 2026-10-10

Scope: visible-UI review of completed room `16ebf9cefd0a` as retailer 001, after teacher completion. No room changes, time advancement, new practice room, or re-trading.

## End state and retained trade

- Manage page showed the room as ended. The room showed delivery range 2026-10-29–2026-11-05, 96/96 points for Nov 5, 768/768 total points, and 20/20 manual trading steps; simulated physical time was 2026-11-06 00:00 (+08:00).
- Transaction query retained ID 2: 2026-10-31 10:00–11:00, retailer 001 bought 1.000 MWh from hydro plant 001 at 216.696 yuan/MWh, total 216.70 yuan.

## Settlement and month boundary

- Settlement list showed Oct 29, 30, and 31 as `已最终结算`; Nov 1–5 as `暂计`. Thus the visible cross-month cumulative summary combines final October days and provisional November days; it is not an October-only final total.
- Oct 31 daily bill: original 15,109.91 yuan + month-end adjustment 0.00 yuan = final 15,109.91 yuan; recovery fee 129.34 yuan.
- In the Oct 31 detail, the 10:00 quarter-hour row was `无需调整`: meter 0.834815 MWh, spot/reference price 90 yuan/MWh, net contract energy 0.772128 MWh, contract reference price 0.2020734298 yuan/kWh. Visible cash components were spot fee 5.64183 + contract settlement 156.026553216 + recovery fee 0; original/final 161.668383216 and adjustment 0.
- The details UI warns that displayed values are individually rounded and totals are calculated by summing unrounded point values before rounding, so rounded daily amounts should not be summed as an exact ledger. It also says to distinguish pending recovery fees from complete recovery; reference prices and sources are traceable.

## Enterprise workbench

- The summary explicitly marked October final and November provisional. Cross-month current provisional net payable was 125,359.30 yuan (positive means payable; negative means receivable), original 125,359.30, adjustment 0.00; physical pricing 145,731.86 yuan, contract impact -21,218.80 yuan, rule recovery 846.25 yuan, meter energy 623.639089 MWh.
- This is a settlement payable summary, not profit. The workbench's Oct 31 10:00 contract impact row showed the 1 MWh purchase at 216.696, realized four-quarter-hour average 116.25, payment change +49.75 yuan, and the counterfactual no-contract full-day net payment 15,060.16 yuan.

## CSVs opened in the UI

- Settlement detail CSV was downloaded from the Oct 31 detail dialog (96 point rows; Edge showed `结算明细-2026-10-31-16ebf9cefd0a-retailer_001.csv`, 22.1 KB). Edge Downloads `Open file` opened Mousepad; its raw CSV view was readable. Mousepad Find located `10:00`; the row showed original 161.668383216, adjustment 0, final 161.668383216.
- Trade CSV was downloaded from the transaction query. Edge Downloads showed `成交信息查询-16ebf9cefd0a-retailer_001.csv` (313 bytes); opening via the UI's file dialog in Mousepad displayed the header and the single ID 2 row with date, interval, buyer/seller, 1.000 MWh, 216.696, and 216.70 yuan. A retry also produced a duplicate `(1).csv`; the original was opened and read.

## Screenshot evidence

All are original screenshot byte arrays captured from the visible Edge/Mousepad UI and saved without editing:

- `/workspace/shared/pr8-ui-observations/retailer/16ebf9cefd0a-room-ended-entry.png`
- `/workspace/shared/pr8-ui-observations/retailer/16ebf9cefd0a-ended-room-state.png`
- `/workspace/shared/pr8-ui-observations/retailer/16ebf9cefd0a-ended-transaction.png`
- `/workspace/shared/pr8-ui-observations/retailer/16ebf9cefd0a-month-boundary-status.png`
- `/workspace/shared/pr8-ui-observations/retailer/16ebf9cefd0a-oct31-detail-cash.png`
- `/workspace/shared/pr8-ui-observations/retailer/16ebf9cefd0a-oct31-csv-open-10am.png`
- `/workspace/shared/pr8-ui-observations/retailer/16ebf9cefd0a-enterprise-final-and-contract-impact.png`
- `/workspace/shared/pr8-ui-observations/retailer/16ebf9cefd0a-trades-csv-open.png`
