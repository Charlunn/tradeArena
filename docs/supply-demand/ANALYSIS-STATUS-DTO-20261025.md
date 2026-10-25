# 管理统计金额状态兼容切片

基线 d4e068dfdd4f083a5147e3d25384b72bb39ffff2，保留此前24提交。仅新增只读逐主体状态，不修改采购、零售收入、毛利、费率、账务、权限或旧数值。没有真实校准输入。

## 接口契约

subject_analysis每行新增 `settlement_financial_status`，原simulated_settlement_yuan、settlement_rounding_scope等字段保持语义和数值：**仅已出日账累计+已有日级调整，不含尚未出日账金额**。

- schema_version=1；amount_scope=closed_daily_statements_plus_existing_adjustments。
- phase：not_billed（无已出账）、provisional（已出账、相应月份未关账且无已知待参考）、pending_reference、final_modeled（仅该已出账模型范围已关账且无待参考）、unknown（摘要或修正证据缺失/无法核验）。final_modeled不是整房已实现费用或正式全口径结清。
- pending_reference_points为该已出账范围内剩余点数；无法可靠判定则null，不填0。known_amount_only同样可为null。原金额即使为0，也不能据此判断结清。
- billed_day_count、realized_unbilled_day_count分别说明已出账与仍未出账的日期数；calendar_months_closed仅针对金额涉及月份。
- coverage始终partial；full_costs_final始终false；uncovered_fee_status=not_modeled_or_not_calibrated。列明输配电、税、基金、跨主体回收分摊、省间调整与计量尾差等未覆盖类别，**不是这些费用金额为零**；profit_scope=not_company_net_profit。

状态依据来自已存在不可变日账摘要及追加月末修正。初始摘要pending计数只对实际原账为pending且追加点状态明确final/not_required的点消减，按日/点去重；仅触及有修正的原账解码以核对原pending标记，不重新计价、不读全物理历史、不依赖可丢弃final缓存。未知摘要/不认识的点状态/孤立修正保守返回unknown。日历关账本身不清除pending。

API管理decision-report、decision-export与ZIP subject_analysis.jsonl共用同一只读函数，状态一致。新增字段为加法兼容；旧调用方仍可读取旧数值。管理摘要显示状态和待参考点数，旧服务响应缺字段时显示“状态未知”；无论何种phase都提示部分费用覆盖。成员仍禁止读取管理报告/JSON/ZIP。

## 测试与结果

先新增跨月及无账状态用例，在旧代码复现KeyError(settlement_financial_status)，保留red.log；新增后通过。

- 新状态/真实HTTP5项：无账、跨月非零追补与原账不可变、剩余点数对照既有逐点账务、缺失/未知证据、模型范围final与legacy摘要缺字段、真实管理员HTTP三种返回一致、成员三接口403、旧数值保留。
- 月末调整4项通过（7.723秒），含生产进程恢复及JSON/ZIP等价。
- 导出传输/管理/零售19项通过（49.393秒），含两合同、重启、已有调用方及原审计。
- 全部JS11文件65项通过；呈现9项包含新字段及缺字段旧响应的状态文本。manage.js语法与diff检查通过。
- 共28项不同Python测试通过；定向重复验证不重复计数。未重跑不相关全量/整月，不能用此前433项旧源码全量当作本HEAD全量通过。

生产Python新增模块使严格引擎指纹变化；旧档保留原代码才能按其版本恢复，未修改旧档/放宽指纹。适用回归在当前源码完成。此前所有档案/证据/累计bundle保留。

实际浏览器/桌面与窄屏仍未验收：Browser插件缺失，既有Chromium SUID沙箱问题不绕过；合成DOM脚本不等于截图或实际视觉验收。Windows、办公室LAN、远端CI未运行。无Actions、push、远端重跑、付费、PR20正文、合并发布、安全或真实数据变化。历史冷恢复异常仍未解释；本切片不声称性能改善。

证据 `/workspace/tradeArena/tmp/analysis-status-20261025` 含红/绿灯、HTTP原日志、影响范围回归、源码副本、manifest及含全部本地提交的bundle。
