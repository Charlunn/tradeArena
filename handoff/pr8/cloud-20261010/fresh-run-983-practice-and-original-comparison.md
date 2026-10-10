# tradeArena consumer same-topic replay closure

Checked: 2026-10-10. Only native Microsoft Edge window 37748739 and visible screenshots/clicks were used; no source/API/DB/script access, no new order, no time advance. New practice `983dd5ea07e2`; original `16ebf9cefd0a`.

## Practice / same-topic comparison

Practice workbench showed `已结束`, 768/768 points, 2026-10-29 through 2026-11-05, practice marked same-topic, day 96/96, trade steps 20/20. It is explicitly marked not for fair competition. Its monthly status is Oct 2026 final, Nov 2026 provisional.

Practice settlement totals: net payment 34,601.28 yuan; original ledger 34,601.28; month-end adjustment 0.00; physical valuation 40,170.45; contract impact -5,920.33; rule recovery 351.16; meter quantity 172.613420 MWh. 40,170.45 - 5,920.33 + 351.16 = 34,601.28.

Same-topic panel identifies original room `16ebf9cefd0a` and says this round net payment is 21.97 yuan below the previous round. Comparison values (previous / practice): net payment 34,623.25 / 34,601.28; contract impact -5,887.68 / -5,920.33; actual meter 172.613420 / 172.613420 MWh; realized spot settlement quantity 61.438372 / 61.763372 MWh; tasks 173.209 / 173.209 units; delivered 172.613 / 172.613; remaining 0.596 / 0.596. Thus measured physical energy and the delivery/task state are equal, while realized spot-settlement quantity differs by 0.325 MWh, consistent with the original buy. Practice's `本人生成交易合同的影响` explicitly says no personal trade contracts; unfilled/cancelled applications do not count as contract income.

The practice hourly plan table showed 0.902 MWh forecast and plan/supply assumption, 0.577 MWh contracted, 0.325 MWh uncovered, zero residual and zero reportable quantity for each visible hour. The selected delivery date at the time was 2026-11-05; the date picker could not be changed with the native GUI, so this is not presented as the Oct 31 row.

## Original room and navigation

From practice, clicking `查看原局结果` opened original room `16ebf9cefd0a`; its page showed ended and 768/768 with a visible `返回同题练习` link. Clicking that link returned to practice `983dd5ea07e2`. Edge refresh once preserved the practice URL, ended status and 768/768 state.

Original workbench still displayed Oct final and Nov provisional, cumulative net payment 34,623.25, physical valuation 40,170.45, contract impact -5,887.68, rule recovery 340.48 and meter 172.613420 MWh. The current original-workbench visible contract-impact row retained the actual buy: 2026-10-31 10:00–11:00, 0.325000 MWh at 216.692000 yuan/MWh; realized four-quarter average 116.250000; contract net payment change +21.980000 yuan; without this contract full-day net payment 4,145.530000 yuan. The prior direct UI detail check in this same Edge session established 10/31 final amount 4,167.51 yuan with 0.00 month-end adjustment; its screenshot remains `consumer-16ebf9-oct31-1000-ledger.jpg`.

Aggregate comparison: original net payment is 21.97 yuan above practice, contract impact differs by +32.65 yuan and rule recovery by -10.68 yuan, summing to +21.97. The visible contract-impact row says +21.98 for the 10/31 single trade; the page explains totals are formed from unrounded point values before rounding, so the one-cent difference is consistent with rounding and not evidence of an accounting fault.

## Real screenshot evidence

- `consumer-983dd5-post-refresh.jpg` — practice ended status and return-to-original link after Edge refresh
- `consumer-983dd5-same-topic-comparison.jpg` — original/practice summary comparison and navigation link
- `consumer-983dd5-practice-settlement.jpg` — practice month states and settlement totals
- `consumer-983dd5-practice-no-contract.jpg` — explicit no-personal-contract statement and replay summary
- `consumer-983dd5-practice-hourly-plan.jpg` — practice hourly plan, selected date 2026-11-05
- `consumer-16ebf9-original-room-top.jpg` — original ended room and return-to-practice link
- `consumer-16ebf9-original-month-status.jpg` — original Oct final / Nov provisional and cumulative totals
- `consumer-16ebf9-original-contract-impact.jpg` — retained 0.325 @216.692 buy and +21.98 contract impact
- `consumer-16ebf9-oct31-1000-ledger.jpg` — prior direct UI screenshot of 10/31 final amount and 10:00 row

All screenshots are under `/workspace/shared/pr8-recovery/` and are unaltered captures.

Final browser state: native Edge returned to practice `983dd5ea07e2`, at its ended workbench after refresh. No further time advance or transactions.

## Date filter attempt / limit

On practice `983dd5ea07e2` at `/enterprise?room=983dd5ea07e2&hour=0&delivery_day=2026-11-05`, the `查看交割日` date field visibly read `11/05/2026`. I clicked the field around x340,y606, pressed Ctrl+A, typed `10/31/2026`, and pressed Enter. Ctrl+A selected page text rather than the date value; after the sequence, the field and URL still showed Nov 5. I then clicked the calendar icon around x418,y607; no calendar popup appeared and the value stayed `11/05/2026`. This is a limit of my normal GUI interaction with this native date field; I did not conclude that the product filter is defective. Screenshot `consumer-983dd5-date-filter-attempt.jpg` shows the unchanged field, without a popup.
