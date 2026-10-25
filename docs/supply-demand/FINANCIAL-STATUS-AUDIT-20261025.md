# 待参考与已知金额口径审计

基线 ea808e2a54e5a3de447e0c92d28f0285fbc55005。本轮不改生产Python、费率、结算规则或账务，只修正三个界面文本；保留原23个本地提交。

## 已核实链路

- `arena/room.py financial_months/world_snapshot/statement_totals`：日历关账与待参考点分离，存在缺样本时phase=pending_reference；提供known_amount_only与pending_reference_points；带已实现区间的账单总额只在final时提供非空final_total_yuan。未传区间的统计调用刻意保持已出日账范围，不包含未出日账，不能混用作全量金额。
- `arena/retail_contracts.py statement`：当前已实现表计分摊采购费。成本加成收入=当前已知分摊采购成本+服务费；固定价收入=实际表计×合同价。两者的电能毛差=客户应收投影−当前已知批发电能成本，不是企业净利润。状态固定as_of_provisional，scope为published_intervals_energy_only_not_company_net_profit，待参考点另列；保守状态不把完整已知误称全面正式结清。
- `world_api`与训练导出保留financial_status；训练导出说明原账不可变、月末追补追加，关账不生成缺失样本。工作台零售说明区分固定价与成本加成；固定价客户公式不因采购侧待参考而改变，成本加成客户应收会受后续补差影响。
- 管理统计/subject_analysis的simulated_settlement_yuan是已出日账+已有日级调整，settlement_rounding_scope已声明范围，但该独立统计DTO没有逐主体完整phase/pending字段。**不能据该数值推断最终性**，本轮只澄清界面消费口径，未扩展API或重复全历史解码。需要机器判断最终性时应使用主体财务快照；独立统计未来可另做有界状态元数据切片。

## 复现与修正

1. 跨月工作台根据calendar_month_finalized布尔值把已关账月称为“已最终结算月份”，未检查pending_reference。新增整页脚本测试构造已关账但120点待参考的十月+未关账十一月，修复前失败。改为“日历已关账/尚未关账；金额是否最终确认以各月结算状态为准”。金额主状态仍显示已知小计、120点待参考，未改数字。
2. 旧单人app仅凭finished称“本月已结算”。改为“训练已结束，金额状态见对账单”，不再由比赛完成推断财务最终性。
3. 管理分析表原“模拟结算 元”未写清仅已出日账。现为“已出日账累计 元”，并明确待参考费用可能未齐、不代表全口径结清或企业净利润。新增实际管理页加载报告的脚本测试，金额123.45保持原样。

另有探索性测试错误把未传accounts的statement_totals当作全区间DTO读取顶层pending_reference_points，触发KeyError。已保存探针和失败日志，确认是调用范围错误，未将其算作生产缺陷，也未据此修改API/断言。正式红灯为跨月文案断言，另存red.log。

## 验证与限制

- 最终本地JavaScript 11文件65项通过，新增2项呈现回归；目标呈现文件9项通过。
- Python零售追补与真实HTTP月末边界8项通过，34.700秒；未改生产Python，复用之前同生产源码433项完整证据，不重复无关长测。
- app.js/world.js/manage.js语法检查与git diff --check通过。
- 这些是整页脚本/合成DOM和实际本地HTTP证据，**不是实际浏览器截图或视觉验收**。Browser插件未提供；既有本机Chromium SUID沙箱启动问题仍未解决，不禁用沙箱、不改安全设置。桌面/窄屏、Windows、办公室LAN与远端CI未验收。
- 未推送、Actions、远端重跑、付费、PR20正文更新、合并发布或真实数据操作。历史冷恢复异常未解决。

## 仍未建模/缺少正式依据

零售电能合同不含输配电、税费、政府性基金附加；训练对账还明确缺少正式跨主体收益回收月度分摊、省间分摊和追退补、月度计量尾差及真实节点出清价格。缺失费用既不是零也不是已结清；不能把已建模小计叫正式全口径账单。计量、费率、适用日期、主体范围和业务验收均须授权来源，当前没有用户提供的校准数据。温敏参数来源及IT/冷却缺电优先级仍待确认，不在此轮臆定。

证据目录：`/workspace/tradeArena/tmp/financial-status-audit-20261025`，含原始红/绿灯、Python与JS日志、脚本探针、manifest、累计bundle和源码副本。
