# 非市场部分：续跑、性能、界面、培训

## 恢复、归档与重复申报

- 旧版 `scripts/check_process_cold_continuation.py`（`3cfd4a2`）使用不停机对照、检查点恢复继续、独立重放三条路径。核对订单、成交、账本、原始审计与房间状态；保存前后原档字节不变；不是在同一进程再加载一次就宣称冷恢复。关联 [多用户持久化](../performance/MULTIUSER-PERSISTENCE.md) 和 [恢复说明](../npc-v2/RECOVERY.md)。
- 旧 1,350 主体、三天、288 点的隔离证据：续一步的 653 笔交易一致（不是一步新增 653 笔）。12/10 独立小夹具完整恢复原始记录并推进一格；只拷旧房间 JSON 少 1,520 条归档决策的既有反例用于防错误备份。新版 PG 不应照抄旧目录；用空白隔离目标恢复事件、决策、批注和关联 ID，然后正常入口提交下一笔并核对数据库/回执/账单。
- 12/16 备份 v3 候选的 11 项隔离校验覆盖失败不产生半成品、锁保护、升级备份失败阻断启动；未推，不能当作已交付代码。12/18 Windows RC3 的 `Backup.cmd` 用独立目录和虚拟文件验证 ZIP 解压/hash 一致；只证明文件可还原，不是 Windows 打包整房继续。12/19 Linux 源验证原始批注与修订；12/20 用 1,200 条合成记录并跨 400-ID 分块反复回放，混合冲突批次全部回滚，新记录只增加一次。这些是小范围验证；12/21 整房测试开跑前连接断开。没有对打包版郑重宣告性能或续跑通过。
- 迁移验收：在相同初始输入下做正常完成、已提交而应答丢失、换进程恢复、归档独立恢复、故意缺一条记录/坏修订链一并对照。记录已受理订单 ID 和实际状态，不能拿成功提示替代。原始决策/批注在主业务一致之外也必须独立比对。

## 资源与性能

- [冷恢复分解](../performance/STARTUP-DECOMPOSITION-20261023.md)、[同档对照](../performance/SAME-ARCHIVE-20261023.md)、[可控线程及破损拒绝](../performance/CONTROLLED-THREADS-AND-REJECTION-20261106.md)。区分解包/校验、读取、索引恢复、HTTP 首次可用、界面首次可操作与实际下一单受理；精确版本、相同输入、分阶段时间和内存分别记录。新进程冷不等于磁盘缓存冷。
- [Shadow 合约](../performance/SHADOW-RECOVERY-CONTRACT-20261026.md)、[前缀工作量](../performance/SHADOW-PREFIX-COST-20261026.md) 与 `scripts/shadow_experiment/` 为离线原型。前缀回放减少不代表总恢复更快；极端尺寸、截断、坏记录、并发写入、写到半途失败必须 fail closed。不要复制旧优化、放宽预算或换成生产默认。

## 界面与主持培训

- [旧 PR #4](https://github.com/Charlunn/tradeArena/pull/4) 和 [UI 回归](../UI_STATE_REGRESSION.md)：主持人控模拟节奏；暂停、单步、跨阶段、刷新重连，纯计时变化不应误拒正在填且仍合法的单。真正变更订单、阶段关闭和时段无效时仍要校验。旧 60 秒快速演示不等于新人可靠完成；300 秒有人在熟悉流程后完成过，并非首次学员样本。
- 大屏须只投公开信息，未来未发布点留空，房间/席位离开后迟到响应不得覆盖；区分自动跟随与固定日期、显式刷新与事件推送。保留真实浏览器回归与假 DOM 回归的证据边界。12/14 交接中的旧 display v2 只是未推 mock 候选，不搬 JS。
- 新版近期先走两席主持课：同一虚拟场，入席→看敞口→交易或有理由等待→核一笔部分成交和撤余量→交割/对账→不看提示讲清为什么还有 4 MWh 未覆盖。主持靠确认，不代替学员点击。员工正式开课、部署、生产与真实交易不是本交接内容。
- 新版读代码入口：`products/arena/simulation/npc/{arrivals,beliefs,controller,schedule}.py`、`simulation/engine/`、`simulation/replay/`，后端 `backend/src/arena/domains/{room_queries,rooms}/`、`backend/tests/test_room_{recovery,transaction}_pg.py`、前端 `ui/frozen/room/src/{fusion-board,transport,room-recovery}.ts`。存在模块不等于线上房间在调用它，先追从真实房间到策略和撮合。逐点账单、摘要 CSV、复盘 JSON 和赛前 Excel 是不同出口，先验业务一致。
- 赛前竞价/零售/逐点物理、菜单及集成细则可从 [总索引](LEGACY-RESEARCH-INDEX-20261221.md) 找源。首课不依赖 1,350 主体、优秀的月末性能或新版已具备自助 NPC；串席、未来价泄露、错日期、重复成交、账本对不上、恢复不能续一步则是硬阻断。

## 本轮交付边界

没有在新版重跑旧经济回归，没有把资料 PR 当作修复；不移植旧安装器或旧存档格式，不碰新版本地未提交文件。日报停后，后续工作应以新版可复现缺陷为准。
