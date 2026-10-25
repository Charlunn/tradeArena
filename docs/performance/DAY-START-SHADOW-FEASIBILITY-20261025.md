# 日初影子检查点第一阶段可行性

实验分支 `experiment/day-start-shadow`，工作树 `/workspace/tradeArena-shadow-checkpoint`，从30提交基线efc627c41199db7dc51a5e791a02eb7cb4b9f906分出。仅新增scripts/shadow_experiment脚本和本报告；arena/static/tests及正常save_room/load_room原封不动，不在正常保存时写新格式，不接管服务。不做性能承诺。

## 结论

在明确受限的小样本边界下**可行**：两类合同各8主体8天（10月29日至11月5日），11月2日周一10:00已提交边界，424个物理点、12条权威前缀命令、6个待处理attention事件。影子恢复后的日初完整比较和同样225条尾部命令后状态，与原完整237条命令重放及未中断原始运行一致。每房33条原始审计全内容/ID/顺序一致，outbox补入一次；账户角色、本人令牌及幂等回执隔离通过。

这不是任意中局恢复、线上切换或性能验收。实验JSON各8264721/8234443字节，相比权威命令档412857/407292字节明显膨胀；这是展开历史、双层JSON的小样本可行性表示，**不能推广到1350主体整月**。必须先审查流式/懒历史表示与生成复制成本，再讨论接管。没有用测试通过掩盖存储风险。

## 白名单与完整性

`checkpoint.py`固定ROOM_KNOWN/PHYSICAL_KNOWN/MARKET_KNOWN/MODEL_KNOWN/CLOCK_KNOWN，未知对象字段拒绝；固定ROOM_FIELDS/PHYSICAL_FIELDS和库存子字段、生产/NPC字段、actor列表/记录计数manifest缺失拒绝。静态资产/线路/机组配置摘要必须与权威构造器相同。边界必须manual、无准备期、started非finished、point40、enterprise_arrivals、游标0、无预算、仅initial attention队列、preseason关闭。当前不支持的情景/命令明确拒绝，不猜测恢复。

- 原始物理行、日账、日级/月级调整、清算池、月关账参考cutoff、final账单及日前冻结原件完整保留；水库/火电状态、生产任务/剩余/产量、储能SOC和设点恢复。样本储能真实充电后SOC=11.728000000000065MWh，后续改放电；水电有正放水，日初库容616871.2267044946m³；生产有实际产出，非只比较闲置资产。
- 生产plans/recovery_targets/curtailments，EnterpriseState全部字段；队列用已有push规则从受限数据恢复并完整比较export的seen/tie/seal/cursor/pending；不重置已准备报价（本阶段禁止该边界）。原代码的随机性为种子/step/标识派生；保存step/cloud/wind、全部配置与种子，非通用PRNG重置。
- 市场前缀仍调用原Market.replay验证事件，重建订单/成交/机会、ID/tradeID/sequence后继。比较器检查计数器数值，不把其对象序列化到文件。角色不存入检查点，账号管理读取隔离权威文件；join与成功receipt仅按权威命令前缀恢复，再执行尾部。未来授权不提前施加。
- clock保存/校验phase、trade_step、剩余时间，恢复暂停；revision按完整命令+市场事件计数保持。配置/源码指纹/命令前缀hash绑定，prefix不是“最新文件名”猜测。可重算缓存丢弃，物理scenario/cooling绑定保留新构造器对象，不复制线程/连接/Ingress票据或声称恢复人类已读信息。
- 原outbox在权威JSON内：日初9条未入索引原件，最终33条原件；经济尾部禁止重采审计，最后从当前权威档案装入原pending并走既有索引恢复。检查点prefix_outbox_ids只作边界元数据，不制造/覆盖原始审计。两条已索引及完全不可用两种情况均验证恰好补入一次，不截断审计。

## 文件与恢复边界

仅服务端隔离本地实验格式，固定schema=day-start-shadow-1；复用finished_checkpoint受限encode/decode，32MiB数据上限、固定标签/字段、内容checksum、状态manifest、引擎/配置/权威命令前缀校验。无pickle输入、类名/模块名反序列化或来自文件的回调。历史恢复采用现有JsonCheckpointRecord受限JSON载荷；原引擎内部可信对象的packing不是外部可执行反序列化。

实验文件临时写入、flush/fsync文件后rename；不是电源断电持久化证明。检查点hash仍只是损坏/错配检测，不对有本地写权限的攻击者提供真实性保证；实验不提供导入API。新候选不能直接发布到ROOMS。

`tail`只分派本实验实际使用的tick/advance/计划/submit/receipts/arrivals到原业务方法；未知类型拒绝。**尚未抽取/证明生产load_room所有分支的通用共享分派器**，这正是后续审查点之一，不能把本脚本当生产替代实现。

## 已执行检查

- 最终两个正向场景：独立子进程同一源码，先完整重放、再影子恢复；恢复瞬间prefix完整比较（包括身份、队列、账务缓存、模型状态、库存、时钟、计数器），之后225条相同尾部命令完整比较；原档字节不变。结果final-positive-cost/result.json、final-positive-fixed/result.json。
- **13项拒用/outbox/禁用检查**：错引擎、错prefix、缺库存、缺NPC actor、缺NPC字段、坏队列seen、伪造权限字段、未知room字段、截断、坏checksum；均拒绝影子后另建候选走原全重放并精确相等。另有部分索引、索引不可用后补入原件一次、禁用时只调用旧全重放。无在线开关或服务自动回退实现。
- 旧权威加载代码字节与30提交基线一致，未放宽兼容/权限/回执校验。仅脚本级实验，不把它称unittest全量、Windows、浏览器或生产并发通过。

## 保留的失败与范围修正

初始夹具误用submit返回dict及receipt接口，随后白名单漏列market/preseason/interval_ledger，队列恢复早于市场交易日导致校验拒绝，均保留原日志并修实验，没有改生产规则或减弱断言。早期4天场景月末无合法D+2，队列为空，清空seen变成无操作，负例因此失败；改为要求真实待处理事件。11月1日为休市日仍无队列，再移到周一11月2日，最终8天场景才覆盖活动队列。早期空队列正向结果不是最终结论。所有attempt目录保留。

## 下一审查点（停在此处）

本阶段只证明受限日初、小规模、同源码的状态合同能够等价；尚不批准正常恢复接管。下一轮先审查：8.2MB原型的流式压缩/历史索引方案及freeze成本；完整状态版本化与校验强度；生产命令共享分派器及未支持类型；运行中任意微秒/已准备报价、定时clock/Ingress边界；当前索引同ID内容冲突及进程退出落点的更完整矩阵。先确定小切片再实施，不能自动扩到全天任意点。

未测：1350主体/月级、墙钟/CPU收益、真实HTTP线上接管、真人并发、Windows/浏览器/LAN、断电/磁盘故障、远端CI。原历史慢样本未解释，不声称整体性能已解决。无push/Actions/付费/PR20正文/合并发布/真实数据/安全设置或持久访问变化。
