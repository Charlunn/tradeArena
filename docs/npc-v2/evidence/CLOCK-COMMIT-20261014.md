# Trading clock commit regression

Source: f62d05f1f0915b1ea54ce461719e3c7ad24c6931; tests:684b12b48265adeedf06a87cb5dc5803b2764870. Fingerprint:3fe0ebb226a54c6e2265d3f7d8f28d9fafdc692409d7bf9b870a8512fd55e4db.

Defect: every successful ordinary order reset the monotonic interval anchor without consuming elapsed time. Frequent trading could postpone the physical deadline. Correction retains the anchor across same-point commits; actual progression or start/resume still publishes a fresh information window after successful persistence.

Verification:
- Eight focused clock checks passed, including preserved deadline, slow physical commit and paused-remainder resume.
- Existing room/world clock regression suites:21tests,140.067s, passed. Fault-injected decision-index warnings were expected; authority archive retained pending records.
- Own-cloud Chrome, fresh1350-subject October28–31 fixture: synthetic administrator logged in and started timed300-second trading. The visible header advanced through10:45,11:00,11:15 and onward without reload.
- Synthetic member entered fusion trading, read displayed2.116MWh capacity for October30 hour12, submitted1MWh at80yuan/MWh and received accepted order4296. Remaining opportunity count700→699; working quantity0→1; available2.116→1.116.
- Member selected that exact order in the visible cancellation dialog and cancelled it. Confirmed receipt, opportunity699→698, working quantity1→0 and capacity1.116→2.116. Header continued through12:00,12:15 and12:45 without page refresh. Service was then stopped and the archive retained atpoint53 with17commands; one submit and one cancel_period command are present.

Browser observation establishes the live member workflow and automatic progression, not precise sub-second deadline timing. The focused checks establish the elapsed-anchor invariant. This is not whole-month economic acceptance of this newer fingerprint. Opening-arrival fairness is still pending; no merge/release.
