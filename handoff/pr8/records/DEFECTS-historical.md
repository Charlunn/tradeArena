# 缺陷与复验记录

## 当前26037ab新增及遗留项索引（未完成集中修复）

- D21 集中竞价休市按钮仍可提交，server400保护/机会不变但UI失败：round4/D21-remaining-auction-closed.md。
- D37 新手误把可买限额当需求，真实超计划.358：round4/D37-quantity-limit-confusion.md。
- D38 日期越界400后内容隐藏、输入不可恢复，管理页重入可恢复：round4/D38-invalid-date-recovery.md。
- D39 快速电量/价格标签未与输入关联，实际getByLabel不能定位：round4/D39-quick-input-labels.md。
- D40 favicon实际404：round4/D40-favicon-resource.md。
- D41 未知申报结果仍有可用确认、缺就地核查，尚未实际制造重复POST：round4/D41-unknown-result-reconfirm.md。
- D42 实际约187秒教师档案生成等待仅按钮变灰、无处理提示：round4/D42-teacher-export-feedback.md。
- D43 本人交易信息原生水平滚动把筛选/查询/底部关闭卷出视口，顶部×可用：round4/D43-my-trades-scroll-controls.md。
- D44 独立教师把普通新房当同题练习，关联/原局复盘入口未完成；协调者真实关联创建与开赛成功不能覆盖盲用失败：round4/D44-teacher-practice-discovery.md。
- D23首次基线archive约187秒才HTTP200，工具180秒先超时、POST0，不能判并发通过；保留旧工具/错误，新工具600秒预算基于具体时序诊断，详round4/export-recovery-tools/D23-FIRST-TIMEOUT.md。

上述非阻塞问题均等待原局/练习及完整范围收集后集中修复。历史条目状态必须按对应版本解释；最终新提交仍需干净全流程和全量复验。

## D30 暂停与连续撮合语义不易理解（UX，集中待修）
- 新独立售电练习首窗报告认为暂停时钟下不能验证撮合；实际同一40/768、0/20暂停窗口，新独立发电卖11点.200@200与先前用电11点存续买单真实全成交。盘口为空不能归因于暂停，不能把用户判断记为引擎事实。
- 预期：就近说明暂停只冻结时间，合法合约窗口的连续竞价仍可按有效对手盘实时撮合；集中竞价则需教师统一出清。保留源式密集表格，不堆仿真警示。最终新盲用/暂停实际成交与集中竞价前不成交后出清复验。

## T13 计划选择工具错误未解释，原生键盘可用
- 练习load实际select `-s=r3-practice-load select f5e44 '避峰排产'`，21:24:28，Timeout5000ms/option being selected is not enabled/CLI exit1。原现场保存，不记保存成功。
- root先怀疑CLI仅支持value，现查当前coreBundle.js:62043与65801字符串实际valueOrLabel，支持value或label；该先前判断已明确纠正，不能以中文参数判根因。
- 新单SDK两宽真实DOM均select/3options disabled=false，普通Home/ArrowDown/Enter/Tab选择avoid_peak，草稿经过3500ms轮询仍保留；reload回normal，无计划POST。86402明确exit0/errors[]，plan-native-diagnostic/结果与截图。证明普通键盘选择可用，未保存、不是原CLI根因证实，不修改原失败为通过。最终计划保存及全race用例仍须实际执行。

## T14 venue补充审计工具字段假设错误
- audit_trade_venue.py假设教师ZIP存在orders.jsonl，实际KeyError/exit1，原script和trade-venue-file-assumption-error.txt保留，未重复该调用。ZIP只有order_outcomes.jsonl，schema没有market_type。
- 三成员实际浏览器读取原房own.orders已成功exit0/source7143，但初捕获白名单漏掉真实seat_id；后续audit_trade_venue_ui.py误用agent_id而KeyError/exit1。实际API字段是seat_id，根于schema映射假设，业务数据不改。
- ui_fix_design正按已实查schema在新v2目录补采与关联，原文件/失败不覆盖；没有venue结论之前保持证据不足，不以字段名不存在直接推断不能关联。

## T12 教师练习采集脚本错误地只接受HTTP200
- 原局768成功后，独立教师盲测未完成目标，保存的实际加载截图只证实约16秒且早于HTTP200；时间边界已纠正，不能据此判定练习接口失效。
- root单进程普通UI通过管理页真实链接进入组织者页，7.308秒加载原局完整状态，点击同题练习一次。服务器实际HTTP201创建6a1508eb6e42；脚本错误assert.equal(status,200)导致exit1并关闭。不是创建失败，也未重试创建。
- 原脚本/完整失败与截图保留 round3/coordinator/create-practice.cjs、practice-creation/results.json、failure.png、round3-audit/practice-creation-coordinator.log/status。后续仅进入已生成练习，原失败不改PASS。
- 初步源码提示retry后可能保留原局最后交割日参数；待新独立教师/交易者实际进入核查，未确认前不作为业务缺陷定案。
- practice_load_blind第一次spawn返回原始 `collab spawn failed: agent thread limit reached`；当时root/physical audit/teacher/gen四槽在运行。属于并发槽上限，待槽释放再准备独立用电/售电测试者，不把改口吻当独立测试。

## D01 教师摘要显示HTML标签（非阻塞，待集中修复）
- SHA：bd7b7f0f7309a7d4a890e20d3a3c16b52e690c0f。
- 复现：教师真实UI建房→组织者世界管理→组织者世界状态。
- 预期：初始合同/月末调整分段说明；实际：`<br><strong>`等直接显示在摘要，破坏可读性。
- 证据：teacher/world-room-prestart.png。
- 根因：static/world.js 的 renderOrganizer 将带HTML的模板交给 textContent。
- 修复/回归：待本轮完整收集后处理。

## D02 公开页模型边界文案与实际能力不一致（待浏览器确认）
- 静态发现：static/world.html 最后说明“无…机组启停”，WORLD_PILOT与物理引擎描述包含最小启停、爬坡。
- 用户影响：交易者可能误判机组可用变化机制；需要浏览器看到文案与物理证据后确认。
- 修复/回归：待确认及集中处理。

## H01 历史400/403记录差异（已核实，不是业务缺陷）
- 小验证最初叙述400不准确；实际console-a.log与console-b.log均HTTP403 Forbidden。
- final-results.md已纠正403；本轮不将历史负向登录当无错误或新测试结果。

## D03 发电快速交易缺口使用错误符号（已确认，待集中修复）
- 独立发电盲测发现：预测4.661 MWh、持仓-2.797 MWh时，快速申报显示缺口7.458；企业工作台计划未覆盖量为-1.864，含义难以核对。
- 证据：generator/invalid-order-390.png、generator/findings.md；源static/room.js openRoomTrade。
- 根因：所有角色统一 forecast-position；对发电负持仓应扣去已卖出的覆盖量，不能把它加到预测。
- 预期：明确区分正预测、正买负卖持仓、发电未覆盖量/用电基准缺口；不改变服务端仓位或限额。
- 关联摩擦：单独价格越界点击后无持久可见文本提示，模态留在原处；generator/invalid-price-only-390.png。
- 修复/回归：待集中处理，需独立正/负仓位例及真实浏览器错误反馈复验。

## D04 暂结说明提前称“最终”，最终零调整又称“暂计”（已确认，待集中修复）
- 复现：原局交易阶段0/20、已实现40/288点，发电账号企业工作台付款拆分。
- 实际：尚未月底，拆分段落直接写“原账+调整=最终”；证据D04-provisional-before.png。
- 根因：static/world.js 总额使用adjustments.length推断终态，拆分/账表/CSV列硬编码最终；实际已有own.financial_status.phase/calendar_month_finalized可用。
- 预期：按服务端final/provisional/pending_reference状态显示；已知小计不能冒充完整最终金额，零调整的final不能写暂计。
- 修复/回归：待集中处理；需暂结、月底零调整、非零调整、缺失参考四状态浏览器及下载复验。

## D05 因果证据内版本常量陈旧（已确认，待集中修复）
- 本轮25项脚本实际运行在bd7b7f0，但results.json report.baseline_commit常量写5d57b5b。
- 脚本scripts/validate_unified_world.py硬编码，易让复核者误认版本；本轮environment.json及调用分别标明实际SHA。
- 预期：实际运行提交与历史比较基准分开输出；不篡改历史证据。

## D06 生产/机组计划生效范围标签不准确（已确认，待集中修复）
- generator/findings.md：交割日10/31的可用容量变更，按钮称“保存下一时点计划”，交易员无法判断10/29下一点还是10/31的后续点。
- 根因：所有主体复用一个固定按钮；服务端发电与工厂计划均按所选delivery_day保存，限D+2至本月终；储能功率从下一未实现区间生效。旧描述“工厂下一点”不准确，已按源码实查纠正。
- 预期：按钮及邻近说明区分所选交割日生产/发电计划和下一物理区间储能计划，不改已实现记录；不可修改的历史交割日禁用并说明。

## D07 窄屏表格横滑不可发现（确认操作摩擦，待集中修复）
- 两位独立交易员在390px认为批量/撤销/成交表右侧量价和状态被裁切，改用桌面才能完成批量。
- 证据：load/batch-modal-mobile.png、retailer/cancel-dialog-390.png、各自阶段报告。
- 根因：表格保留原列序/min-width，内部确有overflow:auto，但没有就近横滑提示；主表已有提示，模态未继承。
- 预期：保留原表/列序、桌面580px与70vw比例，移动端就近显示左右滑动提示，实际横滑后能操作右侧输入并核对撤销量价；不能只改文案未复验。

## D08 轮询覆盖未保存的生产计划（阻塞，已最小修复）
- 盲测load/load-window-report.md 首次选择避峰后控件恢复正常生产。
- 协调真实键盘复现：immediately=avoid_peak，4200ms后afterPoll=normal；D08-plan-poll-before.png。
- 根因：world.js 每次render直接把server mode赋回select，没有保留本地未提交草稿；已有在途GET也可能发布旧响应。
- 修复：草稿按room/actor/delivery_day隔离，成功保存才清除，轮询不覆盖；mutating serial丢弃旧GET响应。
- 回归：tests/browser_plan_regression.js 通过真实键盘选值→离焦→轮询→保存→reload，draft_preserved_across_poll=true、saved_plan_survives_reload=true。截图D08-plan-saved-after.png。
- 工具限制：Playwright selectOption两次报“option being selected is not enabled”，只读DOM实际select/三options disabled均false，未改浏览器库或强制选项。改为普通键盘操作后完成；原始错误留证。
- 这是原局中途允许的阻塞修复；原局后续证据需标明新提交，干净数据全流程复测仍必须做。

## D09 跨日历史读取误用交易窗口，持仓显示假0（已独立HTTP复现，待集中修复）
- 原局跨日后 /api/rooms/b780a3d9c4c3?delivery_day=2026-10-31 每3秒400，fallback无日期200，记录server-after-restart.log。
- 独立临时HTTP：交易日10/30显式读10/31返回400；fallback positions=[]，企业页真实合同0.288672 MWh。d09-repro.log、d09-root-cause.md。
- 根因：TrainingRoom.snapshot把读取日期限制为当前D+2可交易窗口；无可交易日时默认target=None，room.js重新选month_end且fmt空值为0。
- 预期：已配置训练范围的日期可只读本人历史合同，场外日期拒绝；写入仍受D+2、关窗、月份、角色约束；历史可买卖容量为0，各页同日期同合同。
- d09-proposed.patch及d09-test-draft.py已准备但尚未应用，不迁移旧存档。

## D10 读取中显示“尚无房间”（已发现界面摩擦，待集中修复）
- 新独立发电盲用，首次/再次跨页时短暂显示“尚无可进入的训练房间”，随后业务数据才到达；generator-review/mobile-world-midgame.png及报告。
- 根因：HTML初始空态直接说无房间，尚未等首次读取结果；不是已经查明的身份丢失证据。
- 预期：首次加载明确“正在读取”，真实无房间/403/404完成读取后才显示相应结果；不能靠无房间截图宣称身份隔离通过。

## T01 财务组件测试工具异步路由冲突（已定位并解决，不是业务修复）
- CLI及初版独立进程均出现 route.fulfill: Route is already handled!，原文finance-states-before.log与工具输出保留。
- 原因是夹具unroute与在途route.fetch生命周期重叠，最初归因CLI层不够准确。改为先读一次实际本人响应、同步本地夹具fulfill，unrouteAll behavior=wait；未更改浏览器保护。
- 单进程Lenovo、ChromiumSandbox true、仅127.0.0.1:18768网络；before-captured4状态UI/CSV结果：暂结、最终零调整、缺参待定失败，最终非零调整通过；console/pageerror=[]。
- 证据finance-component-before-captured.json、finance-before-captured-*.png/csv，均标记组件夹具，不冒充原局/练习业务通过。

## D11 初次同步前“我的交易”可点击，构造假空记录（协调真实浏览器复现，待集中修复）
- 独立售电盲测看到原4笔申报变“暂无交易申报/共0条”，工作台初态说无房间。retailer/ongoing-trades-*.png。
- 协调独立账号上下文复现：等待可见按钮并4秒后点我的交易得到共0条；真实响应随后actor=retailer_001/orders=4；企业页待6秒后正常有4笔和暂计34654.81元。inspect-read-only.log、D09-retail-coordinator-orders.png、D10-retail-coordinator-enterprise.png。
- 原记录没有丢失；交易页先解除room-screen隐藏，按钮默认可点，state.room尚未到达时openMyTrades把undefined转为空数组，之后不更新已开模态。与D09回退读取延时叠加。
- 预期：首次同步前按钮禁用且明确加载；已载入本人数据后再允许查看，不能把未载入当真实0条；保留错误原文，不伪称身份丢失。

## D12 结算查询/明细/下载同样提前使用最终金额（D04扩大受影响范围，待集中修复）
- 用电盲测跨日结算查询看到10/29暂计1458.01、10/30暂计1443.28，均最终金额同暂计但状态仍暂计；load/crossday-*-settlement截图及报告。
- 根因：room-pages.js列表、明细、CSV/JSON也硬编码最终；不能只修企业工作台。
- 预期：未封账/缺参列留空或null，另存已知小计；状态和原账/调整不丢失；每个月独立封账后的日账才可最终。

## D13 所选交割日计划请求未传日期（源码定位，待真实UI复现/回归）
- world.js generator plan/world orders请求未传所选delivery_day；后端默认earliest_delivery，多交割日选择后可错写到最早交割日。
- 预期：所有日计划和world订单明确传所选日期；电池即时功率仍下一未实现点，不改历史；最终跨月多日UI用11/4、11/5区分。
- 修复提案已保存；源码发现尚不当作已完成真实浏览器复验。

## F01 同房连续跨月（用户新增必修，实施中）
- 用户已明确不能用单月边界/另房开局代替。独立candidate-core工作树实现中，未触碰初轮运行仓库或旧存档。
- 必须同物理世界连续库存/生产/天气，分月交易窗口、机会、有限初始合同和结算参考样本；10月封账不被11月改写，11月未到月底保持暂结。
- 最终UI拟首交割10/31、结束11/5，同房跨月之后真实11/2交易与11/4/5交割，原局及练习都需终场；未执行之前不计通过。

## D15 复盘读取不存在字段，参考价/汇总显示破折号且付款变化正负不清（盲用发现，待集中修复）
- load/original-final/original-final-report.md及复盘截图：实现参考价/全日敞口显示“—”，付款变化正负不清；交易影响数值本身存在。
- 根因：world.js读取review.exposure与impact.reference_price_yuan_per_mwh，当前统一API没有这两字段；真实own.totals.realized_spot_mwh、own.hourly.uncovered和own.ledger逐点价均已有。
- 预期：明确训练累计范围与所选日计划量；该笔小时4个实现点参考价等权均价可独立核对，缺点仍待定；显示交割日及净付款变化正负说明，不把固定物理账单对照说成市场反事实或最优策略。
- 回归须真实本人复盘截图及按带符号合同量、成交价、4点均价与回收差独立核算effect，不调用被测settlement函数生答案。

## D16 工业追赶进度拒绝只显示英文容量错误（练习盲用发现，待集中修复）
- load/practice/practice-window-report.md：选择追赶进度保存，收到 `recovery exceeds available production capacity`；普通生产可保存，拒绝不新增计划或扣交易机会。
- 根因：此模式受主体可恢复产能约束，接口拒绝原文未经页面解释。约束拒绝本身不是放宽产能的理由。
- 修复：保留服务端约束与原始错误日志，页面解释所需产能超过可用产能、计划未保存及可选择其他生产模式。最终真实 UI 复验拒绝反馈与原计划不变。

## T02 PowerShell stderr 包装与实际测试终态不一致
- calendar-projection-candidate.log：Python unittest 实际终态 `Ran 2 tests in 24.799s / OK`，PowerShell Tee 包装的外层 exit_code=1，首条 stderr 被标 NativeCommandError。
- 不伪造子进程退出码。最终检查改用 run_check.py 持续捕获 stdout/stderr、保存子进程实际 exit_code 与 complete 标记；所有最终检查仍须执行到明确终态。

## D17 固定负荷主体的生产模式可保存却无变化，页面未说明可移峰能力
- 原/练习独立实际 ZIP 比较发现工业硅004 normal 与 avoid_peak 的288点表计及产出完全相同；未将保存成功冒称物理变化。证据 financial-audit/original-practice-actual-comparison.json。
- 根因：工业硅工艺 flex_hours=24、fixed_share=.84，弹性段占满24小时，无法移动；可恢复产能也为0。页面只显示通用模式选择，未说明主体差异。
- 修复提案通过权威本人 plan 投影可移动时段与可恢复产能，解释削峰无效并禁用不适用模式的新选择。保留历史已保存模式与工艺约束，不制造计划效果。最终用此固定主体回归解释，并以水泥等有弹性的工业主体真实操作验证计划传到物理与结算。

## T03 多个 CLI context 共享默认下载目录，通用日结文件出现覆盖疑点
- retailer 练习终场页面10/31显示14626.19元，复制的通用日结JSON却为1457.62元（工业练习当日量级），CSV首行与页面不一致。原始文件/截图保留 retailer/practice-final；不认定业务串账，不算下载一致通过。
- 可定位差异：成员 CLI context 实际身份/daemon一致但 browser.config.json 的 outputDir 相同；通用日结建议文件名不含主体/房间，两个正常下载可写到同一路径。浏览器 context 隔离不保证外部下载路径隔离。
- 已停止复制共享通用文件，不读取他人快照；采用每个context本次download事件对象直接saveAs至各角色独有路径，并核对主体、日期、量价与账本。角色专名个人CSV/复盘JSON另行逐字段核对。
- 最终 round2 每角色 config 使用独有 outputDir，且下载均直接saveAs；修复前通用日结文件全部降为来源待定，需重新实际下载复验后方可通过。此工具问题不通过修改业务权限或浏览器安全设置解决。

## D18 日金额与累计金额的1分钱展示差未说明
- 发电练习3日显示 -26751.21、-27326.07、-24862.59，显示值相加 -78939.87，累计显示 -78939.86。
- 独立 Decimal 重算真实CSV得到原始累计 -78939.863123107283648；先汇总后舍入正确为 -78939.86，三日先舍入再相加为 -78939.87，0.01差已解释。financial-audit/practice-generator-display-rounding.json。不修改金融账本。
- 修复提案在工作台及日结明细明确展示金额分别舍入、汇总先累加原始金额再舍入，导出原始精度用于对账。最终真实页面复验说明与独立数字。

## D19 通用日结下载文件缺少房间/主体标识，归属难以核对
- T03暴露了通用建议文件名及日结JSON只有日期而没有room/actor，复制后的归属不易验证；工具目录碰撞已另行纠正。
- 修复提案将查询下载建议文件名加房间及本主体ID，日结JSON增加room_id与actor_id；原有表格列次序、金融金额与导出精度不变。
- 最终每角色真实下载核对文件名/JSON标识及逐点账本，不能以文件名正确代替内容审计。

## D20 管理页首个建房流程缺少连续跨月与情景设置（阻塞）
- 版本 d1a8be8410ad9da30deb9038f3947bfb7075e40b；独立 Luna 教师普通操作复现：登录管理→设置10/29→创建房间→分配4名成员。实际 room52d19d33b544 只有10/29–10/31、normal、NPC启用；预期同房间至11/05、outage、NPC关闭。
- 证据 round2/teacher/teacher-blind-report.md、manage-assigned-desktop.png。教师未开赛，未用接口绕过；旧数据保留。
- 根因：连续跨月后端已实现，管理主页创建表单仍仅发送起始日/种子/时钟；另一个世界页面创建入口在已有未完房间时不可用。
- 修复：主建房入口增加训练范围、截止日、合成情景、NPC设置；概览显示实际配置；后端校验情景/布尔值/交割范围；提交期间防重复。真实HTTP回归与全新独立教师复验待完成。
- 全量 final-unittest-d1a8be8.log 因此阻塞主动中断，没有终态，不计通过。候选服务88060已正常停止。

## T04 并行CLI调用的共享日志文件锁
- round3_load_unseen初次open后截图调用在wrapper Add-Content invocations.jsonl处失败：文件被另一进程占用；发生于CLI执行前，不能算截图成功。
- 根因：独立浏览器session仍共用一个审计日志文件，PowerShell Add-Content没有并发共享写入保障。
- 修复仅测试helper：按-s会话名分别写invocations-r3-load.jsonl等；不改身份、cwd、PWTEST_DAEMON_SESSION_DIR、沙箱或浏览器配置。原invocations.jsonl保留。
- 用电测试者已补拍实际截图并正常继续。其他角色后续各自日志核验；原始异常保留本人报告。业务代码及本地SHA不变。

## T06 首窗口导出被误用完整日结审计
- root对真实40/768首窗口ZIP调用完整日结audit_complete，first-window-arithmetic.json保留FAIL80errors/41602evidence_gaps，真实进程exit0（脚本FAIL仍return0，不能以退出码算PASS）。未将此快照称完整终场。
- ZIP当前没有completed-day settlements/final_settlements；物理/interval40行有记录。零结算行使审计预期池为0，实际已实现回收池非0。原因还需独立partial_export_audit_scope检查，不直接定业务错误，也不删原失败。
- 真实已完成日/终场导出仍需独立原账核算；当前首窗口仅采证与未来原始物理不变对照。

## D21 月末无合法D+2交割日仍提示允许申报（非阻塞）
- 候选a12945b、原局1ee002155da2，普通组织者UI结束10/29交易并完成当天交割后，物理累计136/768、当前10/30 10:00。当前交易月10月截止10/31，D+2=11/1，earliest_delivery=None。
- 实际世界页仍显示“合约交易中”，world-clock-help称“暂停冻结全场进度但仍允许申报”；同页日期帮助却提示“本交易日没有可申报交割日”。预期应明确无合法交割日，申报/撤单按服务端规则禁用，物理训练可继续，不能展示互相矛盾的开市说明。
- 根因：world_api.closed仅检查clock.phase及星期，遗漏无合法交割日；world.js阶段与clock-help只看交易日布尔值，未看earliest_delivery。底层容量/交割日期校验仍拒绝越界，不说明物理能源制造或跨月交割已放开。
- 初证 advance-stage-2.log、original-stage-136-390.png，补当前无窗口说明截图与成员实际按钮/错误测试。非阻塞先完整收集，集中修复后最终代码干净数据全流程复测；现a12945b各专项只为该候选，不冒充最终修复验收。

## D22 D19候选下载归属修复使用了错误房间字段（非阻塞，回归失败）
- a12945b三个角色实际10/29日结JSON审计 identity_fields_present只有actor_id，没有room_id。room-pages.js下载建议文件名使用state.room.id，JSON也使用state.room.id；原融合API snapshot没有id，房间ID位于state.session.id。
- 实际文件建议名含undefined而非房间ID；JSON序列化时省略undefined的room_id。D19未达到预期，不能凭修复提交认定通过。独立内容金额/量字段3178+3082+3178项已与teacher原账对上，归属元数据仍失败。
- 证据round3/*/day1-check的真实直接下载JSON、各独有browser-artifacts建议文件；root正确PR8源码static/room-pages.js:30-33/173与static/room.js:141-146。
- 集中修复应从已认证当前房间上下文state.session.id取房间ID，并补真实UI下载文件名/JSON归属assert，保留原无字段文件，不改它们伪造通过。非阻塞继续完整收集后应用修复。

## T07 封账后ZIP下载被协调者同会话导航中断
- 19:31:03调用真实下载328点ZIP，事件等待尚未结束，root19:31:41在同一r3-coordinator导航公开页。下载实现先fetch+blob再在原页触发下载；导航发生在blob完成前。服务日志19:32:32该decision-archive HTTP200，最终调用20346明确exit1：TimeoutError: page.waitForEvent: Timeout 180000ms exceeded while waiting for event "download"。没有328文件，不记通过。
- 原始错误保留本轮工具记录；没有业务POST重发。修正编排：等待每次下载明确完成后才导航，不并行同一浏览器会话；可在同一暂停328点重新独立采证一次，保留失败记录。公开页第一次history waitFor 30000ms hidden超时，其后正常读取已实现2026-11-01 09:45记录，截图november-public-after-wait-390.png，root实际查看。

## D23 教师ZIP导出持有全局房间和管理锁，阻塞正常页面读取（非阻塞流程摩擦）
- a12945b、328点跨月封账后真实导出时，root公开页导航19:31:42后一直“正在读取训练房间”；history可见等待30秒超时，首public API直到19:32:33 HTTP200，界面随后才可用。下载19:31:03发起、archive19:32:32 HTTP200。原服务器日志及T07导航/超时保留；T07下载丢失由协调者导航造成，不能用来断定archive业务失败。
- 根因实查正确repo arena/server.py:805-833，ROOM_LOCK和MANAGEMENT_LOCK覆盖write_training_archive构建、ZIP压缩及整个网络传输；archive重算日账。不同正常浏览器会话的读取与交易也依赖这些锁。预期教师导出一致快照应允许成员继续读取，慢传输不长期占全局锁；需要并发导出读取回归，不能随意移锁导致不一致档案。
- 非阻塞先完整收集后集中修复；328串行导出已成功，文件SHA55ADFAC606AF1380AD2489CE34CB250EC6F0679C293B4935BF7DA3799D269424，不将本次成功掩盖页面阻塞。

## D24 融合详情/统计仍把已开赛一律写成交易中
- 独立Luna qa3_fixed周日11/1、328点真实普通UI：主状态休市/按钮禁用，但详情“交易日2026-11-01 交易中”。static/room.js:167/168仅room.started判断交易中，不使用clock.phase/日历/交割窗口。与D21同类但独立页面，截图round3/fixed-capability/room-initial-1440x900.png等保留。
- 预期所有同房状态投影一致，休市/物理交割/无日期窗口/终场均准确。集中修复并覆盖对应真实页面回归，尚未通过。

## D25 中断/冷恢复202被错误渲染成无房间并丢失显示身份
- 原服务35742正常Ctrl+C结束exit1；r3-coordinator普通刷新实际net::ERR_CONNECTION_REFUSED/Failed to fetch，recovery-down.log及service-interruption-390.png保留root已查看。正常同身份Python3.12.14/同a12945b/data-round3重启34152，server-round3-recovery.log实际GET202。
- 202被world.js api当普通成功payload，load data=payload，render无room时显示“尚无可进入训练房间”，教师身份暂变默认“训练成员”，保留旧Failed to fetch。recovery-loading-390.png及snapshot实证已查看。预期明确房间正在恢复、保留可信身份上下文、禁用业务动作，恢复成功后清除网络提示；网络错误应给可理解重连说明。不得当恢复失败删除房间/重开房。
- 非阻塞收集，等待首次恢复完成后验证同ID/日期/点/手动暂停/无离线自动推进，后续集中修复202投影与网络反馈并实际冷恢复复验。

## T08 协调者按预期新会话名误判售电测试无调用
- 新Luna November售电实际使用r3-retail（不是要求的r3-retail-november），19:50等真实日志保存在invocations-r3-retail.jsonl。root只查*-november日志误以为未操作，19:49左右中断其回合后followup。其实际已有盲用/直接日结下载，不能因日志名不同把真实材料抹成未执行。
- 已实查日志身份Lenovo/outer cwd/helper daemon目录完全一致；agent外层PowerShell env空但helper子进程设置目录，不是另一个用户或不共享daemon的证据。真实会话沿用正常r3-retail，要求按实际名close、保留协调中断，未重开/修改安全。root停止按同名推断，改以日志、实际配置、业务11/2/424、下载对象证据核对。已saved新文件不覆盖重下。

## T09 November售电累计CSV与单日CSV保存路径重叠
- 新盲测者download-oct31.js先把“下载本人结算CSV”写到settlement-2026-10-31-retailer.csv，之后download-oct31-detail.js同路径单日CSV覆盖。实际最终97行含表头/JSON10/31 final，不能称同文件兼为424点累计CSV。
- agent明确承认覆盖，随后已普通UI第二次导出本人当前账到新唯一current-ledger-through-2026-11-02-0945-retailer.csv(124869bytes)。末行11/2 09:45暂计，默认world-1ee002155da2-retailer-001.csv最新事件亦留存。新文件仅算第二次直接下载，不能冒称首次原件恢复。两个脚本与原始记录保留；不改现有文件伪造。

## D26 快速申报弹窗公开盘口与主表不一致（待事件次序定位，不先定撮合错误）
- 新独立gen November盲用11/4h0，弹窗可见水泥002公开买.356@195，本人普通UI卖.356@195后未成交；本人交易信息0成交/余.356，而主表买档为空；后续本人撤销，不再降价重试。该观察不证明两个有效订单同时在簿上，需终场events核实买单是否已先撤。
- 正确repo实查room.snapshot book仅continuous(open)，core._match同日同小时有效反向穿价即时撮合；未发现凭源码可确认的撮合错误。quick弹窗bookRows仅openRoomQuick时从state.room渲染，3秒poll更新主表没有更新弹窗盘口，可展示已撤/已成交旧委托而无快照时点提示，属于待修信息摩擦。
- 预期弹窗报价明确当前/快照时点并能更新公开盘口/可用量，保留输入草稿，不能以旧报价保证成交。等成员报告和终场真实事件排序定位根因再集中修复；需两个独立context正常申报/撤单→另一context已打开弹窗更新回归。原始截图/等待/未成交状态保留round3/generator/november-check。

## D27 切换交割日被旧轮询覆盖（阻塞，已最小修复待完整最终复测）
- 独立retail点击11/5后reload回11/4；root真实Playwright单进程/沙箱true在a12945b控制一个实际11/4 GET响应延迟，正常点11/5，全部GET仍11/4，无11/5请求；DOM/URL/reload都是11/4。首次80444 exit1/FAIL，results与两张桌面截图已root查看，round3/day-selection-race/，无申报/时钟操作。
- 根因：refresh在polling时直接return，选日改变state.selectedDay但未请求新日；原在途响应render把selectedDay覆盖回旧selected_delivery_day。现render已有replaceState，不是缺URL代码，不能引用outer main旧代码误判。
- 阻碍可靠选择业务交割日，按用户阻塞例外最小修复ea5e783db7b2ee34cfee70ad2a239229a5a627fa：合并在途读取并等待，discard不同日旧响应后取最新日；立即保留目标URL、切日阶段禁交易，正确日数据到达后恢复；失败刷新不虚报成功。仅static/room.js+真实浏览器回归，无Python/引擎变化。
- 本地提交第一次原错Author identity unknown/fatal unable auto-detect email已保留工具记录；下一次使用命令专用Codex PR8 QA/pr8-qa@example.invalid作者元数据成功，没有持久配置或安全更改。
- ea5e783桌面1440/390新context实测均exit0 PASS：读取期间交易disabled、真实新GET11/5 HTTP200、DOM/URL/reload均11/5、pageerrors[]，日志/status delivery-day-after-ea5e783-{1440,390}及round3/day-selection-after-*截图root已看。当前主HEAD ea5e783；a12945b全量不能冒称此修复版本全量。其余D21-D26仍集中待修，8日原局/练习尚未终场。

## D28 窄屏交割日期标签核心信息被截断（非阻塞）
- 新retail报告以及root390切日复测实际截图：每个日期按钮先重复很长的当前交易日期，真正交割日期在末尾被截断；11/4和11/5不易视觉区分。DOM能正常选不等于视觉清楚。round3/retailer/november-check/nov5-mobile.png和day-selection-after-ea5e783-390/after-reload.png保留。
- 预期390清晰显示目标交割日与选中状态，可保留完整桌面源式文字/无障碍名，移动端突出简短目标日。集中修复后真实普通移动操作视检，不以selector click成功代替可读性。

## T10 大响应读取与在途路由收尾的测试工具故障
- ea5e783 desktop affected regression exit1，initial loading通过，industrial阶段response.json Protocol error Network.getResponseBody: Request content was evicted from inspector cache/Read response.body before navigation；原failure/results保留race-after-ea5e783-1440，未称业务通过。
- 8bae537改为捕获真实room/world网络响应正文(不捕获登录/会话端点，不伪造payload)，首次重测工业POST等待15000ms超时，随后context关闭导致仍在途route.fetch Request context disposed，未处理异常堆栈带虚拟Bearer字段。Known log/failure/results认证值已脱敏，保留类别/栈/时序；run_check输出已加Bearer脱敏，后续catch及收尾修复a410de4，未改变Chromium沙箱。
- 服务实际计划POST到20:29:43才200，超过测试15秒；不是无申报或业务保证未执行。新的响应等待180秒基于实际时序，收尾await page.unrouteAll(wait)后关闭，不重复原失败调用或忽略错误。新1440回归正在运行，终态之前不计通过；务必读actual before/saved plan mode，恢复原11/4 avoid_peak策略，不能把未知提交当未执行。

## D29 客户端断开后的响应写入错误被误报提交失败（非阻塞，集中待修）
- SDK工业计划POST客户端15秒超时关闭后，服务20:29:43先记HTTP200，wfile.write ConnectionAbortedError WinError10053，再同请求记503并二次异常。原server-round3-recovery.log:4440附近堆栈保留。
- arena/server.py do_POST的except OSError捕获传输异常后发送clock_commit_failed/“推进未能保存”，实际请求是计划且事务已进入200响应。应区分连接断开与真实持久化失败，避免重复响应和错误未提交诊断；中断后必须刷新核实真实提交，不自动重发。等完整收集后补真实断连/重新进入回归。

## T15 练习November加载期禁用与CLI选择失败（待精确工具定位）
- 新独立用电Luna practice_load_november_blind 11/4、11/5 select各一次报 `option being selected is not enabled`；未保存计划、不force/不重复原调用。实际06-enterprise-after-login截图水泥002/6a1508eb6e42/424/11月4/保存可用、可移时说明及1.624MWh产能，不能据错误推断固定工艺。
- 同测试者初报全快速按钮disabled，root查看14:16:15快照仍“正在读取训练房间”。随后普通加载后新snapshot确认11/4按钮恢复，属于加载中状态；不列业务权限失败。root提供了加载证据核对的技术澄清，此后的同测试者部分不是完全无协助盲用，最终关键修复应交新独立测试者。
- CLI select根因尚未证实，保留两原始错误，计划保持normal，不能算计划保存通过。继续已授权其余交易工作流，时钟保持424。

## D31 融合申报/撤单等待期缺少就近处理中反馈（非阻塞，集中待修）
- 当前7143练习November，独立gen快速卖单点一次确定后只见按钮disabled、无可见确认/错误；独立load快速买单及交易信息撤单均在2–3秒页面未更新时误以为未响应，差点换入口。后来load普通查询明确提交/撤销成功，未重复请求，证明异步等待不能当失败。原证据各practice-*/november-window截图及消息时序保留，最终订单状态与早期等待截图区分。
- 源码static/room.js act设置state.busy但没有处理中notice；quick只disable确定，交易信息撤单按钮也没有等待文案。成功后才全局notice，慢请求期间模态附近无状态。即使busy guard阻止第二次POST，用户仍难判断是否接受点击、是否还在处理。
- 预期保持一次提交，在当前表单/交易信息就近显示“正在提交/撤销，请等待结果”，aria-live反馈；写控件临时禁用，保留草稿/正常只读与关闭行为，成功/拒绝/未知连接状态清楚且不自动重发。集中修复保护D27/D26，真实两宽延迟响应+重复点击回归，必须只一个POST/一次机会并正确反馈。不以加快服务或延长测试等待代替UI改进。

## D32 累计账单范围与所选交割日不够清楚（非阻塞，集中待修）
- gen practice November盲用选历史10/29，看到10月final/11月provisional与暂计净付款-255299.93，并质疑范围。实际金额分项-291746.16+36446.23+0等于总额，无已证实算术差异；world.js own.totals是本房全部已实现点，选日影响计划而非总账，world-enterprise.html标题仅“我的交割与结算”，没有全训练累计范围。
- 预期就近明确累计已实现日期范围/点数，所选交割日不筛选该总账；分月final/provisional与混合累计状态清楚。保留账务规则，不以把November称final消除疑问。最终两宽切历史/当期后下载逐点独立核对累计口径。

## D33 我的交易信息不显示交割日，历史单与当前单易混淆（非阻塞，集中待修）
- root实际查看 practice-generator/november-window/my-trade-info-1440x900.png：11月4 h11新卖单与10月31 h11旧成交同时列出，只给小时与“申报日期”(11/2、10/29)，没有交割日。独立gen报告将旧成交叫10/29成交，实际此前首窗/真实账本交割日Oct31，不能把申报日当交割日。
- 根因room.js openMyTrades列所有本人orders，时段列仅小时，申报日期来源submitted_day，缺交割日/交割日过滤。预期保留参考原列序，在时段单元格明示交割日期或邻近清楚补列，提供交割日筛选/当前日默认，避免错撤其他日期。最终原+新月同小时订单普通UI清楚区分，下载日期一致，撤单仍按实际orderID正确且单次机会。

## D34 练习成员找不到返回原局的可见入口（非阻塞，集中待修）
- 独立gen与retail均完成练习窗口后报告成员可见UI未找到原局1ee002155da2结果入口，未回看。world.js active practice只有同题说明，comparison到终场才显示且parent_room_id是文本；直接知道URL可访问不等于业务可发现。
- 预期练习企业工作台就近有“查看原局结果”，原局有“返回同题练习”，用已授权业务parent/retry上下文构造正常链接；不放管理控件、不暴露陌生房间、不放宽权限。最终未看解释的新成员真实点击往返，两房身份/合同/状态隔离，原局只读保留。

## D35 企业生产模式标签关联到隐藏禁用的数值输入（非阻塞，集中待实际修复复验）
- 新只读SDK诊断两宽value/label各一次均optionnotenabled（4失败），真实DOM select/options.disabled=false、aria-disabled=null、业务can_shift_loadtrue；native键盘成功/poll保持/reloadnormal，业务POST0/allcontexts closed。诊断工具进程exit0仅表示完成采集，选择子案例FAIL，不能算表单全通过。证据round3-audit/plan-select-november-sdk-diagnostic。
- root源码链候选：world-enterprise.html label for=world-plan-value包含数值input与select；world.js工业隐藏并disable数值input，显示select却未改for。cachedPlaywright coreBundle injected elementState对option.enabled执行retarget(follow-label)，option跟到enclosingLabel.control即已disabled的数值input，因此报optionnotenabled。字符串valueOrLabel匹配支持value OR label，不能说CLI只认value；并非Windows身份/沙盒导致。
- 预期工业模式label正确关联world-plan-mode、非工业数值仍关联world-plan-value，保持视觉/草稿隔离；集中修复后实际桌面390按value/label/native选择并正常保存/重进，多日期与权限不变。不通过force或绕过enabled检查掩盖label错误。完整终场收集前不改业务。

## T16 集中UI focused测试误用解释器（已纠正，非业务阻塞）
- UI协调者先调用默认Python3.14，world deepcopy itertools.count报错；再用裸Python3.12运行缺numpy。两次均仅临时测试data，没有触碰旧data-round3，错误不计通过。原3.14tool输出及另一3.12 round4-ui-python312.log保留在其worktree证据，精确路径由agent交付。
- root15:08明确纠正只用 C:/Users/Lenovo/Documents/Codex/2026-10-05/task/pr8-acceptance/venv312/Scripts/python.exe -B -X utf8；该env已重复实查3.12.14、既有NumPy/SciPy。不得安装/换版本，后续该venv focused及最终同版本检查才作结果。

## D45 单房成员登录落地被系统默认另一房间阻断（当前26037ab，确认待修）
详 round4/D45-member-default-room-overview.md。两个独立控制测试者记录普通login200后management overview403，指定已授权企业页200不抵消正常管理入口失败。最终必须分离成员的fresh双房/两宽实测，保留显式越权403。

## D45 本地修复增量（be5a1014，历史结果保留）
两个 implicit 默认房间入口已改为成员本人房间；教师默认及显式越权拒绝保持原权限边界。两份新增 HTTP 用例、三份既有 HTTP 用例通过。新干净小 fixture 的双独立浏览器上下文在 1440×900/390×900 完成正常登录、本人入口、刷新、退出隔离与显式其他房间403；根已查看实际截图。证据：round4/D45-BLOCKER-FIX-RESULT.md、round4/d45-browser-be5-tools/actual-20261009T1240/。此为 D45 限定回归通过，非最终全矩阵或四角色盲验通过。历史26037ab正常入口失败记录不改写。

## D41 390px待核查弹窗回归布局缺陷（Round5限定修复）
应用剩余补丁后18项逻辑组件检查通过，但root实际查看round5-20261010/pending-components/cross-page-lock-390.png，发现四按钮单行收缩、长文字和关闭裁切（P2）。原因modal-actions无换行且固定32px。只限定pending-attempt内部加间距、wrap及高度自适应，原quick/cancel宽度保留。必要可见性回归所有按钮在viewport内且文本无裁切，round5-20261010/pending-components-layout-fix18cases实际通过/root已看390截图；真实socket和完整房间仍待验。原失败视觉证据不改写。

## D46 390px登录页内部水平滚动使登录卡完全离开视口（255，P2，待修）
复现：新390x900context正常GET/login，原生mousewheel horizontal650。document/body宽390正常不能代替内部容器检查；.login-page client390/scroll889/scrollLeft0→499，卡片x20→-479/right370→-129，所有登录控件随卡片离屏。root实际view before/afterPNG，HTTP静态200/无pageerror。根因候选：mobile .login-page overflow:auto允许850px绝对装饰背景水平扩展；待集中限定CSS修复，不热改当前server。证据round5-20261010/root-login-diagnostic255-actual/login-geometry.json及PNG，resource runner child0/wrapper0/complete/sourceunchanged。R12既定宽度与操作摩擦覆盖，不新增业务域。回归需原生横滚后卡/输入/按钮/提示仍在屏，保持纵向滚动与桌面源结构。

