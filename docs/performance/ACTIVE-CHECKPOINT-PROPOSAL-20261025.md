# 进行中一致状态检查点：仅方案审查

审查基线a68e53f65627132a3c3178376fa7adf1c4a0cb70。只读源码/既有报告和测试；未运行新测试或长测，未实现新缓存/迁移/恢复路径。保留29个本地提交、全部原档和指纹规则。

## 已核实事实与收益假设

当前server.load_room读权威JSON，严格require_compatible，从构造器重放全部commands；校验日前原件和clock_cursor，恢复时钟为暂停，再恢复当前权威pending_decisions并补入派生SQLite。既有1350主体31天约14分钟样本主要CPU在命令重放/NPC评分，非单纯读JSON：旧报告MATCHED-COLD-METADATA-20261025记录B1 stock tick822.671s、arrival drain475.752s、physical propose61.657s，包含嵌套计时，不能相加；这是旧版本诊断，不是本轮新测速。

finished_checkpoint仅对finished且显式开关true生效，按完整权威档案字节SHA命名，schema/引擎/内容footer计数校验，受限JSON/gzip及单条展开上限。已有JsonCheckpointRecord懒解码物理历史与账单，可复用。write先写临时文件、flush/fsync文件再原子rename；不是已完成电源断电/目录持久化保证。读取失败必须丢弃整个候选，重新构造全重放，不能继续用部分填充状态。

终场恢复仍用Market.replay完整市场事件重建撮合状态；从全部权威join重建授权、从全部request_receipt命令重建成功回执。当前没有可直接服务的进行中检查点。缓存校验哈希只检测错配/损坏，不防可写缓存者恶意篡改；保持仅服务端本地派生缓存，绝不新增导入API或权限。

预期减少的是前缀物理调度、NPC风险/排产评分、已完成日结/月结和重复历史packing，而非跳过业务校验。读历史/解码/索引校验/Market.replay和尾部命令仍要工作，写检查点本身也有复制/编码成本；不承诺具体秒数或倍率。

## 必须覆盖的状态合同

|类别|必须保存或从权威前缀明确重建|不能偷省的边界|
|---|---|---|
|版本/场景|schema、引擎指纹、配置/规则/模板/起止日/种子摘要、命令前缀长度与哈希、经济cursor、历史记录计数/内容hash|当前终场整档hash在尾部增长后必变，不能直接充当前缀身份|
|库存/生产|水库水量/入流累计/放水弃水、火电on/previous/ramp/repair等状态、储能SOC/功率设点/效率、生产task/remaining/produced、排产/补产目标/压减与_daily_tasks|只存表计或余额不足以继续下一点；所有量须同一提交边界|
|市场/合同|完整已提交事件、订单/成交/状态/机会计数/方向约束、ID/成交ID/sequence后继、初始合同账本/manifest、已有及未来交割义务、交易日|第一切片继续Market.replay前缀事件，不直接序列化itertools.count或改撮合器；故撮合重放成本仍保留|
|账务/历史|物理原行/interval_ledger/日账原件/月调整/清算池、finalized_months及参考cutoff、final账单缓存或明确可验证重建规则、日前冻结结果/public_spot|月关账不等于全费用已定；前缀原件不能由尾部未来交易重新定价；不可丢弃历史仅留汇总|
|NPC/事件|EnterpriseState全部字段：attempted_maturities/accepted_intents/revisions/production_assessments等；ai_ordered/last_ai_point/ai_rounds；到场queue pending完整payload、cursor/sealed_through/last_key/seen、预算、全局arrival_cursor|终场ROOM_FIELDS只含arrival_cursor，不含活动queue/budgets；不能只重置NPC或重新生成已经准备的报价|
|随机/预测|物理cloud/wind、step、seed、所有确定性输入；冷却冻结批次/开关与已发时点、weather publication/日前baseline|当前天气/故障/工业扰动/到场多为种子+step/标识派生Random，不是一个通用PRNG流；禁止统一“重置seed即足够”。未来若引入持久PRNG必须版本化getstate恢复|
|时钟/版本|current_point/trading_day、经济cursor、clock phase/trade_step/剩余秒数/模式/error、commands及market.events完整长度|revision=len(commands)+len(events)，不能用尾部长度重置；不恢复旧墙钟anchor，继续现有暂停恢复规则|
|幂等/授权|前缀join/令牌绑定从权威命令重建、合法receipt前缀及请求digest/原回执；尾部按现有规则续用|终场reader遍历全部join在中局会提前施加未来授权，不能照搬；缓存不能制造账号、成功回执或分配|
|outbox/索引|当前权威JSON的pending原件及ID/顺序/归属、SQLite同ID内容一致性、索引延后状态|SQLite仍派生，checkpoint不能取代权威outbox；尾部经济重放禁用重新采集审计，最后装入当前档案pending并exact补入一次|
|临时状态|缓存失效键/状态版本；生产模型scenario绑定、cooling.world对象绑定、历史日索引；活动preseason/auction/混合主体状态若支持|丢弃可重建计算缓存，不能丢当时冻结信息；初期不支持的情景明确拒用checkpoint并全重放，不能静默降级业务|

现有ArrivalQueue已有export，尚无可直接信任的验证恢复入口；需显式校验policy/seed/day、heap顺序、seen/密封边界和prepared payload。进程内IngressGate票据、锁、连接、线程、在途HTTP不做checkpoint；恢复只接受新请求，经当前权威回执判断未知结果，不能重放未提交入站工作。临时观察版本不伪造为用户已读。

## 最小可实施切片（建议，未授权实施）

1. **先仅影子捕获/恢复**：显式开关、一个隔离测试房间。在已成功提交的顶层命令边界，限定非终场、手动时钟/无准备期、current_point=40、enterprise_arrivals启用、queue与room游标=0、无prepared submit预算、preseason关闭。选择日初，而不是_tick内部半个结算/半个开盘；当前_tick跨日会结算/必要月结/advance/_open_day，随后顶层命令才追加，必须等完整提交后捕获。其他边界一律走旧恢复。
2. 复用终场受限JSON、懒历史、footer与失败隔离机制；**新schema/路径**，不修改旧finished格式语义。冻结同一私有候选的索引/小状态，在现有提交边界外异步编码，严禁线程读取仍可变的live room。影子结果不发布给HTTP，不改变成功回执/保存成败。
3. header绑定不变配置摘要、引擎、权威commands[:k]规范内容hash和cursor；读取当前档案必须验证前缀确实相同，当前commands至少k项且历史前缀未改。未获完整命令前缀的检查点不可用。不能补写/放宽旧指纹。第一阶段仍读当前完整JSON；以后日志分段是独立更大改造，不列入此最小切片。
4. 新候选用权威配置构造；只重建前缀授权；恢复检查点原始历史/库存/明确队列，Market.replay前缀事件，重建前缀合法receipt。执行现有commands[k:]同一分派器，不另写一套业务解释器；尾部不重采原审计。最后必须通过与当前档案相同的日前/clock检查，装载当前权威outbox及现有索引恢复规则，时钟暂停。
5. **小样本影子等价先行**：全重放为oracle，证明未来继续经营同样报价/成交/库存/账务/审计/回执/排队后，再单独审查是否接入正常load_room；首切片不把它上线、自动全房开启或做高频快照。完整性与收益不成立就保留诊断，不进入服务。

日初约束减少任意微秒队列/准备报价的恢复组合，但仍必须序列化并验证队列，不能仅凭“看起来未开始”猜测。终场的全市场event replay是可接受的第一阶段残余工作；直接保存订单索引/counter可另立优化，不在首片一起做。

## 提交/故障协议

权威JSON先按现有成功提交；可选检查点随后写独立临时文件、完整footer/fsync/rename。检查点失败不能把已提交请求回成失败；未完成临时文件不选用。记录prefix k而非“最新文件名”猜测，崩溃留旧检查点只能在验证prefix仍匹配时用于更多tail；不删除旧档或悄悄清理审计。旧检查点无效/截断/错误版本/错房间/错prefix/错游标/错误计数/懒记录失败，全部丢弃候选、从新构造器全重放；原件和拒用原因保留。

lazy压缩记录的body与summary不能仅各自合法就认为继续经营可信：影子测试须核对所有原件；正常接管前要明确可信本地写入及完整一致性校验开销，不能用“哈希不相等则回退”掩盖不一致数据没被检查。不要承诺本方案具备当前存档协议尚未验证的断电持久性。

## 可证伪验收（全部计划，未运行）

- 7主体两合同、冷却/天气批次/向前证据开关，固定输入，选月界前/后日初checkpoint；比较不中断、全重放、checkpoint+tail三路径的全部原始业务/审计及后续至少一天真实NPC决策。独立进程、档案不改字节。
- 已成交未来义务、水/储能库存耗尽/充满、生产任务欠产补产、未关账/待参考/非零追补，逐点守恒、原账不改写。任何一项差异否证正确性，不放宽容差。
- queue/cursor/seal/seen/budget、next order/trade/sequence/机会计数、重复幂等键/不同键冲突、同账号多页/HTTP未知回应窗口；新进程恢复后首个请求不重做旧交易。无活动queue边界或preseason等未支持场景必须确定全重放。
- 临时文件截断/无footer/summary与body错配/错schema/错引擎/错prefix与后续前缀编辑、同ID审计冲突、索引延后；模拟仅测试子进程在权威提交前、提交后缓存前、缓存rename前后退出，核对每种落点不错误成功、不授予访问、不丢原件。进程退出不是电源断电。
- 影子前缀与加载后新join/撤销分配分开核对；checkpoint中篡改seat或receipt不能授予未来权限；缺引用返回unknown，不用当前预测回填历史。
- 记录跳过前缀的tick/solver/风险/日结调用数，实际尾部调用数必须符合命令范围；同工作量对照墙钟/CPU/首可用HTTP、峰内存、存储、生成快照时的请求尾延迟及校验成本。先小场景，再用已有可比档案的一次代表性规模验证；未证实收益不堆更多性能代码。不得只减加载墙钟却把成本转嫁首次交互。

## 范围结论

属于既有恢复可靠性/性能主线，但**已超出重复解析的局部修复**：新增进行中状态序列化合同、prefix绑定、尾部恢复与队列验证，需方案审查和分阶段验收。首个可实施工作应是日初影子checkpoint与全重放oracle，不是直接启用生产增量恢复。这里停在方案审查点；无新功能/迁移/长测/远端动作。
