# PR8最终覆盖跟踪表（静态映射，未验收关闭）

依据round5/ACTIVE-CHECKPOINT.md、round4/SCOPE-FREEZE-20261009.md、RISK_MATRIX.md及指定接续记录。按2026-10-10用户新顺序：先修复回归，再补冻结范围与最终全流程；旧范围审计的“收集后再修”仅是历史顺序，不能覆盖新指令。本文没有执行测试、服务或业务，不读取management/auth/session存储。

源版本：H260=`26037abbdabb7dd382d6bc7398325ec2042b9bbb`；B45=`be5a1014b8f00d2102be10951174cbd33645faf6`；C336=`336c2e8d23f42321e4b708a21b3ac5de46d40f5a`，FP=`285b306d63688167010cc5f1e071b05b7bf7d83f122fc02794136cd274f336ef`。最终SHA尚未冻结：D21历史竞价日期不可纠正、D38手工year0000待真实复现及候选修复。全部R01–R13均仍OPEN，以下局部PASS不等于整项关闭。

## 本轮限定回归的真实来源

- HTTP3：B45+未提交diff `f831ac1927e29c9006f60ccf72c2bc40ef8f714ae435fd42b0af326a418c5efe`，实际exit0/source unchanged；隐式本人房、显式他房拒绝、教师/未领主体与cold202目标/公有身份。证据http-member-captured.log/status.json。
- pending18逻辑+按钮几何/文本：B45+diff `b9d1154ffc5fb43922c93ac55842cc1b46cd3e08cff8f7a5472b071ef5975d84`，实际exit0；首次390裁切原图保留，不能称首次视觉通过。
- corrected ui-state4及accepted组件：B45+diff `ccbb4bb9c68b3e0c3894b1c50f620e92fe3a80c2080c3ba8c01da2991f5b22d0`，实际exit0/source unchanged。accepted资源8个离散样本：自有同时WS最高.529GiB/private.370GiB、system minfree4.297GiB；非连续峰值、非大型运行预算。
- 这些进程不是clean C336；C336收纳修复不改变测试实际来源。PRECOMMIT-TO-COMMIT-FILE-HASH-HINTS.json只给3个新增文件字节对应：favicon与共享fixture匹配，pending组件字节不同，不推断语义、不为标签重跑、不覆盖旧PASS。
- C336全unit由root唯一heavy运行，ACTIVE称session18873尚未结束；本文不轮询、不推断终态。OSError/OperationalError可能为预期注入，不按字符串判失败；只认最终unittest与runner完整退出/源码状态。
- live-regression-tools/18777两房7主体尚为NOT_RUN准备；只能证明实际缺陷短回归，不能替代1350规模/盲用/完整业务矩阵。

## R01–R13逐项映射

路径均相对证据根`output/playwright/pr8-full-20261008`。历史摘要中的PASS只保留原SHA/范围；当前恢复点必须先经正常UI只读核对，不据旧文件mtime重复POST。

| ID与冻结目标 | 已有历史证据及SHA | 本轮实际限定回归 | 最终缺口（OPEN） | 现有工具与精确接续边界 |
|---|---|---|---|---|
| R01首次设置/账号/建房/分配自选/开赛 | H260 teacher/field-notes：1350、原局39660ecd66e0普通开赛；D44教师盲用误建26febf70efa9，不能计关联练习成功 | B45+diff HTTP正常成员登录，未证明新教师建房/盲用；C336 live入口未跑 | 最终新data独立教师普通UI完整生命周期；D44一次关联练习发现/分配/开赛 | teacher原报告；live-regression-tools/entry-ui.cjs仅小回归。旧普通误建房0不能替代practice；不重复原局或practice start |
| R02三主体身份/公私信息 | H260 permissions-firstcollect-v3及三角色窗口局部真实身份；public allowlist/发行时点未全闭合 | B45+diff HTTP本人默认房/教师/未领主体隔离局部通过 | 最终GEN/LOAD/RETAIL独立盲用、本人私有/公开发行范围及正确席位 | round4/permissions-ui-tools/permissions-readonly-v5.cjs已准备未跑；明确sourceSHA/room IDs/count/users，不沿默认[768,40] |
| R03快速/批量/集中竞价/撤单/持仓 | H260 auction-26037ab、action-budget-v3、live-modal双宽真实局部通过；D37合法超计划不等于越限 | B45+diff D41组件，不是真撮合；D21纠正待真实复现 | 最终三角色量价/方向/机会/成交/撤销/恢复，两宽与两venue完整闭环 | auction-ui-cycle-v3、action-budget-v3、live-regression-tools/supplement-ui.cjs。旧订单须先核实际order/fill/used，未知不得重复 |
| R04异常/双击/并发/撤单竞争 | H260 races双宽1POST、concurrent供给.020成交.020余.010、action-budget非法原子拒绝；cancel-first仍缺 | B45+diff pending18/accepted组件状态通过，非真实socket/业务唯一性 | 最终真实重复/Enter/跨页未知锁、双宽并发和cancel-vs-fill两实际分支 | round4/races-*、concurrent-*、cancel-fill-tools、real-socket-tools-v4；响应drop不可冒充真实TCP或orders写OSError |
| R05开关窗/暂停/跨日跨月/中断 | H260原局768、practice40→287→328→424、cold正常202→200/暂停恢复；D21闭窗缺陷保留 | B45+diff cold HTTP第三用例、组件恢复通过；真cold browser未跑 | 最终同房跨月库存/任务/合同/机会/封账与真实中断/日历，无旧SHA迁移 | main-resume-prepared/advance-room-ui-main-v4.cjs旧练习expected424/stop768；cold-restore-tools；D21外部候选只准备未apply |
| R06 weather/maintenance/plans -> physics/trading/settlement | H260 original seven rooms ALL768 (ACTIVE-1144); short four rooms ALL64 (BLOCKED-1350), not a completed causal closure | C336 has no actual final R06 run | Final paired independent causal coverage, short-room return64 recovery and288 final archive/full financial audit remain OPEN | physical-final-tools/counterfactual_ui.cjs and physical_oracle.py; r06-advance-prepared NEXT64->288 only after actual same-room GET and resource authorization; never repeat start/orders/41->60->64 |
| R07物理/金融分离、守恒、单位/符号 | H260原局全账26769728+跨月6247检查、三角色29194项对照；同输入物理和储能尚不完整 | 本轮未跑最终独立全账；组件无财务oracle含义 | 最终逐点能源/资金/池、合同不制造电量、负控，无缺证及未解释差异 | round3-audit/audit_crossmonth.py、physical_oracle.py及配对脚本；大型ZIP/全账只串行，不把self digest当独立金融预期 |
| R08原局+关联练习完整终场 | H260原局39660ecd66e0=768；practice60c29ee47904=424；协调者retry201不抵消D44教师盲用失败 | C336 D44导航代码已提交，真实独立教师发现未跑 | 最终原局768+practice768、三角色业务/复盘/往返，原局不可变 | round4/coordinator/MAIN-PRACTICE-RESUME-READONLY.md：旧practice424，LOAD November未完成；原局已768不可重start，误建26feb0不算练习 |
| R09 provisional/day/month settlement and missing-reference pending | H260 missingref3d88f6acff8a=287; nzref142dcdc17da0=50, two ACTUAL fills .01@.180 and .01@.284, order1/2 then3/4, both used2/orders2/rem698, GEN-.020/LOAD+.020; exact second50 HANDOFF read | No final actual nonzero monthly-adjustment PASS | Actual50->328->424->768, sealed settlement, Decimal adjustment and pending/null immutability remain OPEN | missing_reference_ui_18775_v3/oracle_v2:287->328->424->768; nzref resume current50 only, NO start/first/second/40->50 repeats. Independent two-fill mean.232 is NOT monthly adjustment |
| R10本人CSV/JSON/教师ZIP/复盘 | H260原局全ZIP/三角色一致；大ZIP/传输失败D42提示旧失败保留；storage four rooms ALL768; 1440A/B and390A exports/crossfile passed; only390B member exports/crossfile NOT_RUN; historical export failures retained, not a current missing1440A gap | B45+diff accepted组件仅小状态，C336大导出真实反馈未跑 | 最终每角色两宽真实下载/界面/原账一致，ZIP并发/实际断连与成员私有边界 | main-resume-prepared/capture-boundary-main-v2及collect-members-main-v2；export-recovery-tools、real-socket-tools-v4。下载guard在waiter前，单click、原首错不覆盖 |
| R11角色/房间/退出/重进 | H260 races/concurrent/logout隔离局部PASS；D45不相交房默认403真实FAIL；完整v5缺 | B45+diff HTTP3已修默认并保留显式他房403/cold公有身份；C336真实两房入口仍NOT_RUN | 最终普通login可见入口、两房/两宽/刷新/退出互不串用，未领/占座/公开白名单 | live-regression-tools/entry-ui.cjs新336小fixture；permissions-readonly-v5显式最终SHA及真实room/count；旧warm403不能覆盖cold全部路径 |
| R12发现性/新手判断/移动表格模态 | H260两宽首窗实查且D37–D44原缺陷；原MHTML仅17页结构提取 | B45+diff pending18几何/文本+root截图已有限通过；D39焦点/D43native/D44盲用未实跑 | 最终四独立盲用者，1440/390全部关键动作；D21/D38真实再现修复与视觉检查 | live-regression-tools/supplement-ui.cjs；my-trades-native-scroll、quick-label-audit既有用例。组件/selector不称像素或盲用PASS |
| R13最终受影响/全量/默认整月/新进程重放 | a12945b历史181/25因果、1350/2976/pending0/digest一致；H260历史不能继承 | C336全unit RUNNING未终态；B45+diff短组件有限PASS | 最终SHA固定后受影响+全量+独立因果/财务、1350 NPCtrue31日2976及fresh replay/decision完整性 | tools/resource_run.py已小组件实际运行；tools/r13-resumable/full_month.py/replay_month.py仅AST，逐日checkpoint/sameSHA全SQLite续接；旧硬编码full_month.py不可作最终源 |

## 旧源恢复点索引（历史，不是当前live状态）

- H260/data-round4：原局39660ecd66e0已768；practice60c29ee47904已424/manual paused。LOAD新月份目标未完成；GEN/RETAIL已有11/5h0 .638成交不得重提。nov-load旧笔记active是原局39660，不记成practice业务。
- H260 original seven rooms ALL768 per ACTIVE-CHECKPOINT-20261009-1144.md; baseline30fdef50f3ba/contract89f124e0dbf3/hydro7541120ddb8b22/avoid_peakc698e43b8877/catch_upc8c7951922e1/cloudy915ce9635802/outage9083fa13e5aa. Earlier0/40 documents are superseded; do not restart or advance completed rooms. Final paired audit scope still requires its own evidence.
- H260 short four rooms solar_a=ce00818eade7/solar_b=b8fb29223009/thermal_a=a787880c6e8c/thermal_b=6cfacd727259 ALL64 per BLOCKED-1350, coordinator/r06-advance-prepared/actual-* and ROOT-EIGHT-STAGE-INDEX.json. NEXT64->288 only; physical0-63 does not prove return64 recovery or sealed settlement.
- H260 storage ALL four rooms768, including390 rooms8b81b2c8d275/726cbd596403. ACTIVE-1144 confirms9216 physical and26769728 finance checks per room,0errors/gaps, prefixes and four negative controls;1440A/B plus390A member crossfile29194 passed. ONLY390B member exports/crossfile remain NOT_RUN; do not repeat start/plan/advance. Source handoff: physical-final-tools/storage-ui/RESUME-SOURCE260-HANDOFF-20261009.md and INVENTORY.json.
- 新C336/18777小fixture尚NOT_RUN，不能混用以上数据。任一源FP不同不能强载旧房；旧源只用于保留/接续已接受历史，不替代最终fresh数据验收。

## 可低内存独立推进与必须留重型槽的项

可在源冻结且root许可的只读短流程：核HEAD/tracked状态、现有status/小handoff终态、补证据索引、对已列源码或工件做流式SHA256、外部脚本AST/node--check、准备参数/唯一输出、审权限/公开字段契约。本文这些是mapping，未自动执行新测试。已有文件原错误应保留。

实际HTTP小fixture/浏览器组件或7主体真实UI虽短，也可能首次引入SciPy/native/Chrome；不能凭“7主体”当零预算，仍等root唯一heavy槽及实测资源。大ZIP、独立全账、1350因果/储能、cold完整恢复、31日/replay不得并行挤入当前unit。1GiB业务guard/1.7GiB SDK admission不等于记录开启31日峰值足够。

只有D21/D38真复现后的最终新SHA、最终FP、新data/独立contexts可关闭完整R矩阵；安全静态准备、已确认的小范围原PASS不为改标签重复。若失败再改代码，更新最终候选并重跑受影响实际路径，不删R范围或强行凑成交/非零调整。

## Recovery-point correction: evidence read, not oral status

Read round3-audit/missing-reference/ui-firstcollect-tools/nonzero-second50-v1-20261009T1350/HANDOFF.json directly: source260/FPb232..., room142dcdc17da0 actual50/manualPaused/trading step10; first .01@.180 sell1/buy2, second .01@.284 sell3/buy4; two business POST200, SDKexit0. Both used2, orders2, remaining698; net GEN-.020/LOAD+.020. NEXT50->328->424->768 is NOT_RUN. Do not repeat start, either trade or the accepted40->50 ticks. Normal same-room read-only current-state verification precedes separately authorized continuation.

Latest BLOCKED-RESOURCES-20261009-1350.md overrides earlier initial/frozen50 NOT_RUN notes. ACTIVE-CHECKPOINT-20261009-1144.md directly confirms originalseven768 and storagefour768; REMAINING-EXECUTION-20261009-1338.md confirms shortfour64, practice424 and only390B member-file closure. Mean.232 and prior0/40 documents must not stand in for actual month-end adjustment or current recovery state. This correction executed no browser/service/test/business action.

## 20261010 01:35–01:38UTC 实际进度增量（优先于上方准备时状态）
C336 clean全unit196/1893.553s OK child0/sourceunchanged；资源wrapper1/completefalse，采样权限拒绝原错另存，不取消unitPASS也不称resourcePASS。live新fixture A5e4ccb874a17/Bddb6abcc5e23，各7主体40/0trades已实际构建（不是UI建房证据）；同identity18777正常listenerguard通过。首次auction-history定位hidden字段失败，0businessPOST；cold overview实际202→200；单次明确工具纠正处理中。全部R项仍OPEN。
