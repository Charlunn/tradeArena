# Retailer trade history (reconstructed)

This note is reconstructed from contemporaneous CUA screenshot observations and tool receipts. It is not the original observation log, original screenshots, or a re-execution. No image or hash is represented as recovered.

## Room 0ba6608ca703: first trade and month-boundary bill

- Account/entity: pr8retailer / 售电公司001（仿真）. Trading date Oct 29; delivery date Oct 31; manual room.
- Oct 31, 10:00–11:00 baseline: forecast 3.263 MWh, existing contract 2.089 MWh, gap about 1.174–1.175 MWh, maximum buy 2.806 MWh.
- Submitted a buy for 1.000 MWh at 216.700 yuan/MWh against a visible hydro offer. Trade query showed ID 2, seller 水电站001（仿真）, execution price 216.696 yuan/MWh, amount 216.70 yuan.
- After the trade, contract volume was 3.089 MWh, uncovered gap 0.175 MWh, remaining reportable 1.806 MWh.
- After teacher advanced the room through Oct 31, the settlement query listed Oct 29, Oct 30 and Oct 31 statements, all marked final. Oct 31: temporary amount 15,109.91 yuan, month-end adjustment 0.00, final amount 15,109.91 yuan.
- The workbench showed realized points from Oct 29 through Nov 1 (328 points): October finalized and November provisional. Its 51,434.79 yuan net payable was cumulative across both statuses, not an Oct-only or Nov-only subtotal. The summary also showed original bill 51,434.79, month-end adjustment 0.00, physical amount 57,273.52, contract impact -6,276.90, rule recovery 438.18, and meter volume 265.730268 MWh.
- The Oct 31 10:00 quarter-hour row showed actual 0.834815 MWh, contract 0.772128 MWh, weighted contract price 202.073430 yuan/MWh, reference 90.000000, contract cash 156.026553 yuan, deviation charge 5.641830, recovery 0, and final interval amount 161.668383 yuan with 0 adjustment.
- The realized-settlement CSV download appeared in Edge Downloads as `world-0ba6608ca703-retailer_001.csv`; opening it did not show contents in Edge, so the CSV itself was not read.

## Room 9daf78bff1ca: retest and terminal-state check

- Isolated same-source practice room; UI said the original room record was preserved and this retest did not count as a public competition result.
- Repeated the Oct 31 10:00–11:00 buy: 1.000 MWh at 216.700 yuan/MWh; trade ID 2 executed at 216.696 yuan/MWh for 216.70 yuan. Pre-trade gap was 1.174 MWh; afterward contract volume 3.089 MWh, gap 0.175 MWh, remaining reportable 1.806 MWh.
- My Trading Information showed 1.000 MWh posted, 1.000 filled, 0 cancelled, 0 unfilled; application status 申报成功 and trade status 全部成交. Refresh/navigation preserved the room, order and exposure.
- At the later terminal check, manage showed the exercise ended; the room screen showed Nov 5, 20/20 steps, simulated 15:00, and trade query still showed the Oct 31 1.000 MWh buy.
- The final settlement/workbench comparison was not verified: opening settlement query hung and the CUA transport disconnected. After reset, the original Edge window was unavailable and only a blank Chromium tab appeared in the inventory; no other browser was used. Thus no ended-room month status, original-room comparison, or CSV contents are claimed here.
