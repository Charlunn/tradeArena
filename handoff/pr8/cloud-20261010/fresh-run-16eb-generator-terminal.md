# Generator final-accounting UI check — room 16ebf9cefd0a

UI-only recheck in native Edge, signed in as pr8gen / hydropower station 001. The room is ended at 2026-11-05, 768/768 steps (96/96 for the day); no time was advanced. No source/API/database/test script was used.

## Orders and fills

- Trade information query for 2026-10-31 10:00–11:00 showed two sell orders of 5.827 MWh at 216.692: first 0 filled, cancelled; second 1.325 filled, 4.502 expired/unexecuted, status “已到期 未执行 4.502 MWh”. Thus 5.827 = 1.325 + 4.502; expired remainder is not an active cancelable order.
- Fill query showed buyer 电解铝003: 0.325 MWh @216.692, amount ¥70.42; buyer 售电公司001: 1.000 MWh @216.696, amount ¥216.70; total 1.325 MWh. Prices are distinct and match the enterprise post-game contract-impact rows.
- Enterprise contract-impact section: 0.325 MWh contract changed day net payment by -¥32.64 (no-contract day net -¥24,503.39); 1.000 MWh changed it by -¥100.44 (no-contract day net -¥24,435.59). Displayed combined impact is -¥133.08 by these row amounts; month-summary contract impact is -¥133.09, consistent with the page warning that displayed amounts are rounded while point-level totals accumulate before rounding.

## Settlement

- Settlement inquiry listed Oct 29, Oct 30, and Oct 31 as “已最终结算”; Nov 1–5 as “暂计”. Displayed daily totals: Oct 29 -¥28,455.28; Oct 30 -¥35,886.95; Oct 31 -¥24,536.03; Nov 1 -¥37,969.00; Nov 2 -¥54,428.54; Nov 3 -¥55,936.54; Nov 4 -¥62,276.86; Nov 5 -¥49,799.96. Oct total -¥88,878.26 and Nov 1–5 provisional total -¥260,410.90 are arithmetic sums of those visible daily entries.
- Oct 31 detail header explicitly says final: original -¥24,536.03 + month-end adjustment ¥0 = final -¥24,536.03; recovery fee ¥0.00.
- Enterprise “我的交割与结算” summary says Oct is final and Nov provisional; cumulative through Nov 5 is net payment -¥349,289.16, original -¥349,289.16, adjustment ¥0, physical settlement -¥349,156.08, contract impact -¥133.09, rule recovery ¥0.00, meter energy -1,556.139349 MWh. It explicitly says net payment >0 means paying and <0 means receiving. Separate contract section says actual metered energy minus filled net contracts is -1,554.814349 MWh (negative = net sale); currently configured plan-uncovered volume -139.841 MWh is only a plan assumption, not an unmet delivery obligation or risk estimate.

## CSV cross-check

- Exported the signed-in generator’s Oct 31 settlement detail from the bill detail modal. Edge Downloads showed `结算明细-2026-10-31-16ebf9cefd0a-gen_hydro_001.csv`; opened it using Downloads → Open file in Mousepad.
- Visually searched 10:00 in the CSV. The interval row shows no adjustment, meter -1.927470017133067 MWh, spot price 90, net contract -0.33125 MWh, contract reference price 0.21669501886792453 元/kWh, source 本人合同价, spot charge -143.659801..., contract settlement -71.780225, recovery 0, final -215.44002654197604 (the row is a 15-minute interval, not the full 10:00–11:00 hour).
- This agrees with the UI’s own settlement-detail columns and the matched 10:00–11:00 transaction rows; no CSV was opened via shell or script.

## Evidence screenshots

- `final16ebf9-fills.jpg` — actual fills and prices
- `final16ebf9-settlement-list.jpg`, `final16ebf9-settlement-status.jpg` — date/status list and Oct/Nov daily amounts
- `final16ebf9-oct31-detail.jpg` — Oct 31 final amount and 96 quarter-hour rows
- `final16ebf9-cumulative.jpg` — enterprise cumulative settlement and post-game summary
- `final16ebf9-transactions.jpg` — both contract-impact rows and own review/download section
- `final16ebf9-csv-header.jpg`, `final16ebf9-csv-left.jpg`, `final16ebf9-csv-right.jpg` — downloaded generator CSV header, 10:00 interval, and far-right settlement fields
- `final16ebf9-workbench.jpg` — ended-room status and selected enterprise workspace
