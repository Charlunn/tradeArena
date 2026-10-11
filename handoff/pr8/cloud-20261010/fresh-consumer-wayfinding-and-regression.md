# Fresh consumer UI observation

Date: 2026-10-10 UTC
Role: first-time virtual electricity-company learner (`pr8 consumer`, entity `电解铝003（仿真）`)
Browser: cloud native Microsoft Edge, window title `管理 · 融合交易模拟训练 - Profile 1 - Microsoft Edge`

## Outcome
- Independently identified the newly created same-topic practice on the enterprise workbench. The card explicitly said `同题练习：已见过本题，不作为公开比赛成绩`.
- The practice overview showed room `983dd5ea07e2`, delivery date `2026-10-31`, training range `2026-10-29 至 2026-11-05`, `待开赛`, manual single-step with no automatic timer, `0/20` trading steps, `0/96` daily points, `0/768` cumulative points, and `NPC策略参与者未启用`.
- Used `查看原局结果` to open the original room `16ebf9cefd0a`, which showed `已结束`, `96/96` daily points, `768/768` cumulative points, `20/20` steps, and physical time `2026-11-06T00:00:00+08:00`.
- Found personal settlement statements via the room's `结算管理 > 结算单查询` navigation. Eight records cover 2026-10-29 through 2026-11-05. 10/29, 10/30, and 10/31 were `已最终结算`; 11/01–11/05 were `暂计`. Amounts shown: 10/29 ¥4,261.49; 10/30 ¥4,143.64; 10/31 ¥4,167.51; 11/01 ¥4,250.59; 11/02 ¥4,299.12; 11/03 ¥4,304.00; 11/04 ¥4,540.82; 11/05 ¥4,656.08. All visible month-end adjustments were ¥0.00.
- Opened the 2026-10-31 statement: original ¥4,167.51 + month-end adjustment ¥0.00 = final ¥4,167.51; recovery fee ¥45.44. Detail table had 96 quarter-hour rows with metered energy, spot price, net contract energy, and contract reference price.
- Returned with `返回同题练习`, then opened the practice's `交易中心`. The page showed `待开赛 · 手动（无自动计时） · 0/20步 · 仿真10:00`; the declaration table has blue `+` and red `−` controls, but there is no prominent `开始` action or next-step guidance. Left the learner on this page with no trade submitted and no time advanced.

## Wayfinding and confusion
- Starting at `/manage`, the obvious `融合交易` item opened the order-entry page directly, before any explanation of the exercise. The practice description and `查看原局结果` link were lower in the left navigation under `企业工作台与公开信息`; discovering that route required scrolling the navigation.
- The initial `融合交易结果查询` page showed 24 hourly rows of zeros for the new room, which did not answer the question about prior personal results. The direct path to settlement was `结算管理 > 结算单查询` after opening the original room.
- The original-results link is useful and preserves the original room, but the score summary is at the top of the workbench while settlements are in a separate menu. The page's horizontal table scrollbar must be moved right to read final status and access `查看 / 下载`.
- On return, the status `待开赛` suggests waiting for the instructor, but the next action after the room starts is not explained. The blue/red per-hour controls are prominent and could be mistaken for a way to start; none were used.

## Screenshots
Raw CUA screenshot bytes are saved as JPEG files in this directory. Key screens:
- `01-start.jpg`: initial manage page
- `25-workbench.jpg`: new practice overview and same-topic notice
- `27-original-results-loaded.jpg`: original completed room and return link
- `32-original-settlement.jpg` / `35-settlement-right.jpg`: original statements and full details
- `36-open-oct31-statement.jpg`: 10/31 final settlement detail
- `40-return-same-topic.jpg`: returned to new practice
- `41-practice-trading-center.jpg`: current final page, no action taken

## Control check requested after the main pass
- On the returned new-practice page (`待开赛`, `0/20步`, operations `已用0/700`), clicked the first-row blue `+` once and first-row red `−` once. Neither click produced a visible dialog, toast, or explanation in the captured screens; the page remained `待开赛`, `0/20`, `已用0/700`. The controls still looked colored/available, so I cannot verify from the visible UI that they are disabled. No order was submitted or canceled.
- The initial `/manage` page showed only current match `等待开赛`, entity `电解铝003（仿真）`, and `进入融合交易房间`. It did not identify the match as a same-topic practice or say who would start it. Those clues appeared later on the enterprise workbench, including the `同题练习` warning; the start card still did not identify who starts it.
- Click receipts: `42-plus-click-result.jpg`, `43-minus-click-result.jpg`.

## Post-fix regression (not a blind pass)
- Revisited `/manage` in native Edge after a hard refresh. A directly visible `企业工作台` link was present on the manage page; selecting it opened the current practice workbench for room `983dd5ea07e2` (`52-manage-hard-refresh.jpg`, `53-manage-enterprise-workbench.jpg`).
- Hard-refreshed the practice trade page. The visible status text now says `待开赛 · 等待组织者开赛，开赛后可申报 · 手动（无自动计时）· 0/20 步 · 仿真10:00` (`59-trade-hard-refresh.jpg`). It clarifies who starts the room and that declarations are allowed after start; no exact start time is displayed.
- Clicked the first-row blue `+` once and red `−` once after refresh. Neither showed a visible explanation, modal, or disabled state. The room remained waiting with unchanged step/operation counts (`60-plus-after-refresh.jpg`, `61-minus-after-refresh.jpg`); no declaration or cancellation occurred. The visible evidence does not support claiming these controls are disabled.
- Desktop view was Edge window 1188×848 at 100% browser zoom; after the test, restored the Edge window to 1192×848 (native window inventory) and left it on `/manage`. The narrow check was a resized Edge window 804×848 at 100% zoom on a 1364×1024 desktop, not a 390px viewport/emulation. At that actual width, trade content collapsed to fewer columns and remained legible; the top/nav region showed some horizontal crowding. The workbench also collapsed into a compact layout and remained readable (`63-narrow-804-trade.jpg`, `64-narrow-manage.jpg`).

Coordinator note: corrected a transposed room-ID transcription in this text to 16ebf9cefd0a, consistent with the teacher and all three original-room records. Screenshot bytes remain unmodified. Source review independently confirms disabled attributes on pending-room trade controls; the blind-use finding concerns unclear visual affordance, not evidence of a working pre-start trade action.
