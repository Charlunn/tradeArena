# Fresh isolated UI acceptance preparation

This is a new test run, not continuation of the earlier rooms 0ba6608ca703 or 9daf78bff1ca.

2026-10-10 09:22–09:26 UTC, native Microsoft Edge UI:
- Started parent-provided pr8-recovery-serve in a third native Terminal tab. Service reported http://127.0.0.1:8766. Old service and data left in place.
- Fresh data directory supplied by parent: /workspace/shared/projects/tradearena-pr8-recovery-20261010.ui-data.
- Created exactly one authorized synthetic administrator pr8teacher through first-start UI; creation led to manage page. Declined browser password saving.
- Created new room 16ebf9cefd0a once. Current state waiting / 等待开赛; trading day 2026-10-29; entered members 0.
- Confirmed UI: 1350 synthetic entities, training 2026-10-29 through 2026-11-05, normal supply-demand, seed 73 before submission, manual/no automatic timer, NPC off, waiting 0/96 points, step 0/20, simulated time 10:00.
- Room creation button was disabled during normal computation and then success appeared; no duplicate submission.
- No start or trade yet. Three approved member accounts not yet created at this timestamp.
- Screenshots: new-room-config-before-create.png; new-room-16eb-created-waiting.png.
- Passwords are transient memory only and excluded from notes.

2026-10-10 09:27–09:31 UTC update:
- Created exactly three authorized synthetic members through UI, with no additional administrator: pr8gen (pr8 generator), pr8consumer (pr8 consumer), pr8retailer (pr8 retailer).
- Assigned through the table's entity filter, dropdown and visible 指定 action: pr8gen → gen_hydro_001 / 水电站001（仿真）; pr8consumer → load_electrolytic_aluminum_003 / 电解铝003（仿真）; pr8retailer → retailer_001 / 售电公司001（仿真）. All were 管理方指定 and 正常; assigned checkboxes grey/disabled, names unobstructed.
- UI entity dropdown temporarily rendered unreadable native popup stripes. Selecting an option with Down/Return exposed legible selected text; each target was verified before assignment. Table had horizontal scrolling while unassigned action controls were present; after all assignments it fit cleanly.
- At 09:31 room summary still waiting, Oct29, entered/claimed members 3, 1350 entities, manual/no timer, NPC off, 0/96 points.
- Screenshots: new-room-16eb-three-members-unassigned.png; new-room-16eb-three-members-assigned.png; new-room-16eb-ready-waiting.png.
- Parent then requested this new room to start once. At 09:31:17 clicked 开赛 once; UI explicitly 正在开赛...正在计算和保存比赛，请等待结果, start button disabled. Result pending at this update; no repeated click.

2026-10-10 09:32–09:34 UTC latest confirmed state:
- Start completed normally. Teacher UI success: 比赛已开始，成员可进入交易房间. New room 16ebf9cefd0a 进行中, 2026-10-29, 40/96 points, step 0/20, simulated 10:00, manual/no automatic timer, NPC off, claimed/entered members 3, synthetic entities 1350. Settings preserved.
- Started once only; no advance or trading operation performed by this worker.
- Normally signed out teacher and signed in pr8gen using existing transient test credential. Declined password saving. Default member entrance displayed 比赛进行中 and 我的主体 水电站001（仿真）.
- Stopped at /manage default member entrance without entering trade/business screens and returned GUI to parent for independent generator role verification.
- Screenshots: new-room-16eb-started-oct29.png; new-room-16eb-gen-entry.png.
- Current Edge window 37748739, local test destination 127.0.0.1:8766, isolated profile recovery-profile-20261010/profile. Teacher/member credentials remain only in this worker's CUA runtime; none is stored or shared.
