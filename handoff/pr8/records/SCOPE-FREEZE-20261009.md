# PR8 本轮范围冻结

依据：PAUSED-20261009-0258.md、../DEFECTS.md、PENDING-UI-DIAGNOSIS.md、SCOPE-AUDIT-QUEUE.md 和 D21、D37–D45 原始缺陷记录。暂停检查点优先于旧报告的进度数字。此次仅整理范围，没有启动服务、浏览器或测试，没有修改业务代码或提交。

实际仓库：C:/Users/Lenovo/Documents/ChatGPT/gamble/output/playwright/pr8-small-check-20261008/repo；分支 feature/unified-market-world；本次实际核对 HEAD 26037abbdabb7dd382d6bc7398325ec2042b9bbb，tracked clean，原有 untracked evidence/ 保留。远端 bd7b7f0f7309a7d4a890e20d3a3c16b52e690c0f 为上次只读核对结果，本步未重新访问远端。旧通过项属于各自 SHA，不构成最终版本通过。

## 严重程度与缺陷范围

P1：正常入口阻断，或未知提交结果下存在再次提交风险；P2：可绕回但影响业务理解、操作恢复、无障碍或必测工作流；P3：资源/外观问题，无已证实业务影响。此分级是本次验收优先级，不虚构实际损失。以下十项均待修复和最终版本复验。

| 缺陷 | 级别 | 影响、实际复现与证据 | 最小回归 / 风险 |
|---|---|---|---|
| D21 | P2 | 休市集中竞价仍允许点击申报；60/136/232 点实际400，订单和机会未增加。融合/世界页已有修复不能覆盖竞价页。D21-remaining-auction-closed.md、closed-auction-audit、stages-readonly-v2 | 既有竞价用例补开窗草稿→闭窗→再开窗，两宽申报/撤单门控及机会；R03/R05/R12 |
| D37 | P2 | 新手把上限1.075当需求，计划.717、实际买入1.075，超覆盖.358 MWh；合法策略，不是越限接受。D37-quantity-limit-confusion.md、load/results.md及其截图/CSV索引 | 新独立新手读懂上限/缺口，自主决策；合法超基准仍可提交，超上限仍拒绝；R03/R07/R12 |
| D38 | P2 | 原生日期填Nov6越界后GET400被当断连，正文隐藏、日期不可纠正；管理重入可恢复。D38-invalid-date-recovery.md、date-recovery-audit/run-20261009-1320/audit.json及两宽invalid/legal截图 | 既有日期恢复用例补同页纠正、手工越界URL；保留403/404/202/真实断网分型；R05/R11/R12 |
| D39 | P2 | 快速量价可见标签无程序关联，两宽input.labels为空/getByLabel为0。D39-quick-input-labels.md、quick-label-audit/results.json与截图 | 标签点击焦点、准确定位并实际填写提交；不新增镜像属性单测；R03/R12 |
| D40 | P3 | 独立发电浏览器favicon.ico实际404；不能将所有404归此。D40-favicon-resource.md及November发电控制台索引 | 合成图标精确路由/MIME/allowlist，两宽页面与控制台；未知路径仍404；R12/R13 |
| D41 | P1 | 已接受200的响应丢失后，原草稿“确定”仍可用，缺就地核查；没有再次POST，未证实重复单或损失。D41-unknown-result-reconfirm.md、export-recovery-tools/d29-{1440,390}/unknown-ui.json与截图；真实socket证据另见real-socket-tools | 既有丢响应/真实断连用例补重复点击、Enter、关开、轮询不得重新提交；正常GET核查与新空白申报；R03/R04/R05 |
| D42 | P2 | 实际约187秒ZIP等待仅按钮灰；真实RST失败文字在视口外。D42-teacher-export-feedback.md、export-recovery-tools/d23-1440/teacher-failure-1440.png、real-socket-tools-v4/archive-1440-firstcollect-v4/archive-failure.png | 既有真实大型导出与RST用例检查近按钮开始/持续/成功/失败反馈、单请求和档案完整性；R05/R10/R12 |
| D43 | P2 | 390原生水平轮后scrollLeft550，筛选/查询/底部关闭卷出视口；顶部×仍可关闭。D43-my-trades-scroll-controls.md、my-trades-native-scroll/results.json及before/after-wheel-390.png | 既有本人交易用例仅表格横滚，筛选/关闭仍可见可用；兼查快速撤销与长表；R03/R12 |
| D44 | P2 | 独立教师创建普通房26febf70efa9，未完成关联练习/原局复盘目标；协调者201创建60c29ee47904不抵消盲用失败。D44-teacher-practice-discovery.md、practice-teacher/creation-after-original768/result.txt与截图、linked-practice-create、linked-start60c29 | 新独立教师通过可见入口一次创建关联练习、核对原局、往返、分配并开赛；两宽、原局不变；R01/R08/R10/R12 |
| D45 | P1 | 仅属于B房的成员正确login200→manage→隐式overview选默认A房403。储能B468332d6dc5a/A63f9a7ce5b84、合同B89f124e0dbf3/A30fdef50f3ba两处实证。D45-member-default-room-overview.md及对应handoff/服务日志；诊断PNG在错误前，不能称错误截图 | 补足已承诺隔离覆盖：fresh不相交双房成员正常登录→可见入口→本人房，两宽/刷新/退出互不影响；显式另一房仍403；R01/R02/R11 |

## 剩余必测项与已有用例对应

| 必测范围 | 检查点现状 | 沿用用例 / 下一步 | 风险 |
|---|---|---|---|
| 原局与关联练习完整闭环 | 原局39660ecd66e0已768并有独立全账；练习60c29ee47904在424，November发电/售电成交，用电目标未完成 | coordinator的advance-room-ui-v3、capture-boundary、collect-members、auction-ui-cycle-v3；practice三角色窗口报告与独立财务/月界审计。完成练习768、三角色两宽复盘下载、练习后原局不可变对照；用电未完成不能补记通过 | R01–R05/R08–R12 |
| 七房单因素传导 | baseline30fdef50f3ba、contract89f124e0dbf3、hydro75 41120ddb8b22均768；仅baseline独立审计完成 | physical-final-tools/actual-seven-18773/PAUSED-HANDOFF-20261009T0256.json；现有counterfactual UI、actual_transmission/plan_math_oracle/audit-comparisons工具。合同不制造电量、检修/天气/排产→交易限额/成交/结算独立配对仍待执行 | R06/R07/R09/R10 |
| 七房其余四房 | avoid_peak c698e43b8877已40，未保存计划；catch_up c8c7951922e1、cloudy915ce9635802、outage9083fa13e5aa均0 | 沿用已建房及原七房设计；先只读点数，avoid_peak不得重复开赛；完成既定单因素修改、完整768与两宽截图、实际ZIP和独立传导核算 | R03/R05–R07/R09/R10 |
| 非零储能两宽 | 1440两房768，B物理9216检查/全账通过；A终场ZIP缺失、CSV审计旧字段失败。390两房8b81b2c8d275/726cbd596403均0 | storage-ui/ACTUAL-1440-HANDOFF.md和现有storage UI/独立SOC及财务用例；补A缺档与正确CSV核对，390完整充放电/库存边界/结算流程。保留首次600s超时，不盲重试 | R06/R07/R09/R10/R12 |
| 缺参考及封账不可变 | 3d88f6acff8a在287；首日5022独立检查通过；287采证因辅助端口错误未完成 | missing-reference/ui-firstcollect-tools既有v3 UI、advance-room-ui-18775、capture-boundary-18775-v2（仅准备）、missing_reference_oracle_v2；287采证→328封账→424合法November交易→768；缺参考保留pending/null，补齐不能回填已封账 | R05/R07/R09/R10 |
| 真正非零暂结后调整 | 142dcdc17da0在0，实际UI未执行 | 同目录既有NONZERO_CASE_NOT_RUN、nonzero-ui-driver-v4、nonzero_adjustment_oracle；按既定两次合法成交及独立公式核算，实际不满足绑定条件则报告阻塞，不能修改数据凑正值 | R03/R07/R09/R10 |
| 权限/公开信息/并发/恢复边界 | 当前260多个局部已通过，但公共字段白名单、未领主体/重复占座、完整隔离与cancel-first实际分支证据仍不完整；D45暴露不相交房间遗漏 | RISK_MATRIX、SCOPE-AUDIT-QUEUE既定权限及信息发行时点检查；permissions-readonly-v4、browser races/concurrency/action-budget/live-modal/modal-close/day-race/logout、cancel-vs-fill、cold-restore、real-socket既有用例。orders响应写OSError未触发仍未执行，不用archive RST代替 | R01–R05/R11/R12 |
| 集中修复与最终干净复测 | D21/D37–D45未修；本步不应用改动 | 收集完成后集中修复并本地清晰提交；仅阻塞后续业务者允许先修。最终SHA新数据/独立上下文重跑全部必测矩阵，两宽真实操作、未读解释的新盲测者复验关键UX；旧260结果仅历史 | R01–R13 |
| 最终全量/默认规模/月长/重放 | 最终版本尚不存在，因此未执行；旧版本31天记录不可继承 | 根目录run_check.py/run_check_outer.py、full_month.py、replay_month.py及项目全量检查；默认1350主体、31日2976点、commands-only恢复/重放、独立物理资金对账和负控。串行运行大档案与大审计，保存实际SHA/命令/时间/退出状态 | R07/R09/R13 |

## 冻结规则

冻结的是上述已承诺功能与风险边界，不删减用户要求。同一房间连续跨月是必测，不以新月份另开房替代。原局和练习均须真实浏览器完整闭环；接口、DOM存在、工具exit0或协调者成功不能替代视觉/盲用/独立账务通过。

允许新增用例仅限：D21/D37–D45修复的必要回归；现有矩阵明确缺口（尤其不相交房间、真实未知提交、非零调整、物理传导、公开信息隔离）的最小补充。不得添加新业务域、扩大模型功能、重新广泛探索或重建已完成证据。保留原错误、未执行和限定范围，后续新证据使用唯一目录不覆盖旧件。

恢复执行前核对源SHA、当前点数、已接受操作及已知服务身份；相同正常身份/工作目录、Python3.12.14完整路径、UTF-8、Chromium sandbox=true。大服务/导出/审计按内存预算串行，工具端口修正不算业务修复。不得重复avoid_peak开赛或未知已接受订单，不读取凭据/会话存储，不修改安全设置，不push/merge/deploy。

完成门槛不变：全部必测实际通过，范围内缺陷修复并复验，无未解释对账差异/阻塞，最终版本受影响回归及全量检查完成。目前未达到PR8可合并条件。
