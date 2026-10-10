# Generator UI regression — room 16ebf9cefd0a

Run: isolated service at http://127.0.0.1:8766, signed-in virtual member pr8gen / water station 001. This was a guided UI regression, not a fresh blind-use test. All actions were performed from visible UI screenshots; no source/API/database/scripts were used. Simulation stayed at 2026-10-29 10:00 (manual, no auto-time), 0/20 steps.

## Visible decision basis
- Continuous-auction delivery period: 2026-10-31 10:00–11:00.
- Form showed forecast 5.827 MWh, net contracts 0.000 MWh, benchmark uncovered 5.827 MWh, sellable cap 8.740 MWh, legal ask range 80.0–284.0 yuan/MWh, and no public offers for that interval.
- Submitted a full-forecast sell offer of 5.827 MWh at 216.692 yuan/MWh, within the allowed band. It remained unfilled.

## Order/cancel/re-submit
1. First submit succeeded; use counter moved from 0/700 to 1/700 (699 remaining). The 10:00–11:00 row showed sell 216.692 / 5.827.
2. At actual DevTools device-emulated viewport 390×677, opened “我的交易信息”. It says horizontally swipe to inspect amount/status and that the operation column stays fixed on the right. The red cancel button was visible. After horizontal scroll, the pending order showed executed 0.000, canceled 0.000, unfilled 5.827; submission “申报成功”, execution “未成交”, with cancel still fixed at the right edge.
3. Tapped cancel at 390×677. UI reported “委托已撤销”; after horizontal scroll the record showed executed 0.000, canceled 5.827, unfilled 0.000, submission “已撤销”, execution “未成交”; the action cell became a dash. Use counter became 2/700 (698 remaining).
4. At 390×677, re-submitted the same 10:00–11:00 sell 5.827 MWh at 216.692 yuan/MWh. It succeeded; counter became 3/700 (697 remaining). Main row displayed sell 216.692 / 5.827 and remaining sellable 2.913 MWh. The “我的交易信息” list contained the new active order (cancel button visible) and prior canceled order (no action).
5. A 09:00–10:00 form was opened accidentally while aiming for the adjacent row, then closed without submission. It did not change the order/use counter.

## Closeout
- DevTools was closed and the page returned to normal desktop layout. The active 10:00–11:00 offer and 3/700 counter were visible. No simulation time was advanced.
- Left one unfilled order for the other roles.

## Screenshots
- `02-room16ebf9-order-submitted.jpg` — initial desktop submit and 1/700 count
- `03-room16ebf9-390-orders-active-canceled.jpg` — 390×677 trade list after re-submit, showing active pending row, canceled row, sticky action, and their visible status/quantity columns
- `04-room16ebf9-390-final-pending.jpg` — 390×677 main row and 3/700 count
- `05-room16ebf9-desktop-final-pending.jpg` — restored desktop view with active row and 3/700 count
