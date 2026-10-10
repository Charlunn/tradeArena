# Retailer UI regression, 2026-10-10

Scope: post-fix regression in isolated practice room `16ebf9cefd0a`, not a new blind test. Account `pr8retailer` / retailer entity 001. No time advancement; target delivery interval remained 2026-10-31 10:00–11:00.

Before trading, the visible order modal showed forecast 3.263 MWh, net contract 2.089 MWh, baseline gap 1.174 MWh, max buyable 2.806 MWh, max sellable 0.000 MWh, and compliant price range 80.0–284.0 yuan/MWh. The retailer could buy but not sell. The visible public offer was hydro plant 001, 5.502 MWh at 216.7 yuan/MWh. I chose to buy 1.000 MWh at 216.7, partly covering the gap while matching the available offer.

Observed result: transaction query ID 2, buyer retailer 001, seller hydro plant 001, 1.000 MWh, execution price 216.696 yuan/MWh, transaction amount 216.70 yuan. The order query showed posted 1.000 / filled 1.000 / cancelled 0.000 / unfilled 0.000; submission status successful; trade status fully filled; operation column was a dash (no cancel action). Trade screen showed holding increased to 3.089 MWh, remaining public offer 4.502 MWh, and action counter 1/700 used (699 remaining).

Regression: refreshed the book (visible “盘口已刷新” toast), navigated to trading-info and transaction-info queries, then returned to the order book; order/fill and 3.089 MWh holding remained visible. The 10:00–11:00 delivery interval and simulated time did not advance. Actual screenshots are available in the contemporaneous CUA tool receipts; no image file was exported by the UI tool.

Follow-up evidence capture at 10:08 UTC: three original screenshot byte arrays were exported from native Edge without editing to this directory: `16ebf9cefd0a-order-book.png`, `16ebf9cefd0a-transaction-execution.png`, and `16ebf9cefd0a-order-status.png`. This supersedes the earlier statement that no image file was exported. No further trade or time advancement occurred.
