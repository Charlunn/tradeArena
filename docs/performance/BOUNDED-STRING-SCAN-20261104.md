# 有界 JSON 字符串扫描：局部加速，总恢复收益仍有限

## 范围与改动

从本地 `49e01331ae6eeaa4fdf3a65235607d30a66d425f` 干净工作树继续；未发现本地已运行的恢复/测试进程。保留所有旧成果和夹具。仅修改离线实验 `scripts/shadow_experiment/json_budget.py`，影子 reader 未接入正常服务，无交易算法、存档格式、预算或信任根改变。

此前字符串扫描在 Python 中逐字节检查普通内容。现在使用预编译 bytes 正则搜索下一处引号、反斜杠或控制字符，普通字节跨度在 C 层跳过；遇到转义仍走原验证逻辑。搜索上界为 `min(n, start + limit + 1)`，允许恰好位于预算边界的结束引号，不把超限内容交给 stdlib parser。原字节/深度/节点/键/数字/容器预算、重复键、非有限数值、文件类型/增长保护和兼容性/摘要检查保持不变。

这是热点优化，不是绕过预算的“快速解析”。未证明稳定总收益，不据此扩大支持规模或接入服务。

## 实验与结果

复用 11 月 3 日隔离生成的两个合成夹具，均为 8 主体/8 天；不重新生成、不改写原始输入。旧实验 reader 是 49e0133 的原文件，末尾仅增加对同版本原扫描器的装载适配，确保旧臂不误用当前扫描器。保留的原扫描器已与 `git show 49e0133:scripts/shadow_experiment/json_budget.py` 逐字节核对。

每合同串行运行 `P-full, P-old, P-new, U-full, U-old, U-new, U-new, U-old, U-full`，18 次独立进程。P 为插桩，U 为无插桩。每次先复制存档/虚拟账号，使用新索引目录；oracle/审计/后续操作在 READY 后完成，不计恢复时间。未清除 OS 页缓存，不能称文件冷缓存恢复。没有同期启动本任务其他测试负载，但共享机器调度/系统负载不受控；同日总时长波动明显，不跨日期比较。

无插桩每合同每臂仅 2 次，以下是样本范围，不是统计置信区间：

|合同|路径|spawn→READY 秒|进程 CPU 秒|VmHWM KiB|
|---|---|---:|---:|---:|
|成本加成|正常全重放|5.477–5.831|6.873–7.318|81,692–81,696|
|成本加成|旧影子|6.026–6.368|7.513–7.865|145,020–145,056|
|成本加成|新影子|4.183–5.560|5.541–6.970|144,952|
|固定价|正常全重放|5.541–6.240|6.929–7.752|81,484–81,504|
|固定价|旧影子|5.691–7.826|7.018–9.350|144,732–144,860|
|固定价|新影子|6.167–7.110|7.579–8.464|144,544–144,672|

成本加成样本较快，固定价范围重叠且没有一致 CPU 收益。影子 RSS 仍显著高于全重放，没有稳定全面胜出。

插桩阶段（每格只有一个样本；嵌套 inclusive 时间不能相加）：

|阶段 秒|成本加成旧→新|固定价旧→新|
|---|---:|---:|
|wrapper 读取/预算/解析|0.688→0.360|0.790→0.311|
|body 预算/解析|1.772→1.553|1.888→1.172|
|尾段业务|2.532→2.461|2.055→2.046|

新旧尾段经济计数每合同相同：tick 224、physical propose/commit 各 344、日结算 4、npc assess 12。没有靠少执行尾段换速度。

## 完整性与验证

- 18/18 恢复完整经济状态 hash 与独立 expected 相同，原审计 ID/顺序/全文相同，重复索引恰好一次；同键不同意图拒绝、异主体回执隔离、3 个虚拟账号认证、终场拒绝后状态不变通过。
- 40,000 例固定种子差分比较旧/新 scanner 的接受/拒绝以及成功时字节/节点数：全部一致。包括任意 bytes、合法/变异 JSON、Unicode/转义及不同预算；不是完备证明。
- 新增 5 项测试覆盖全部单字节字符串内容、长字符串、各转义附近精确预算、长跨度后的控制字节/坏转义、大字符串提前拒绝及键预算；原 9 项资源测试保持通过。
- JavaScript 65/65，0 失败/取消/跳过；app.js/room.js 语法检查通过。未改 UI，不冒充浏览器验收。

- focused 28/28，80.220 秒，包含 active-prefix 有效新计划/推进、审计捕获、保存/再次恢复与独立全重放一致。
- 两合同各 13 项、共 26 项负例/outbox/禁用路径通过。注入 OSError 的 deferred 日志是预期行为，原 outbox 保留并可补入一次。
- **完整 Python 442/442，1391.071 秒，OK，exit 0**。完整日志保留；全量在性能样本全部结束后启动。
- AST 与 `git diff --check` 通过。40,000 例差分比较拒绝类型，不比较错误消息文字；旧版也通过新增语义测试，这不是虚构的红转绿缺陷修复。

当前执行环境 Python 3.12.14 / Linux；HTTP 日志本机时区是 PST，报告日期按 UTC 11 月 4 日，详见 environment.json。

## 证据与限制

仓库同级 `json-scan-20261104/` 保存原扫描器/reader 适配、40,000 例差分脚本与结果、18 组原始 metrics/verification、conditions、源码 SHA256 与测试日志。比较器逐次前后检查夹具和已列出的 reader/量测源码 hash；扫描器本身的最终 SHA256 另存 `scanner-source-sha256.json`，比较期间未编辑它，不将该补记描述为比较器开跑前的自动检查。

来源真实性、通用尾段覆盖、失败副作用/并发发布等既有门槛仍开放；未建立新信任根。未进行 Windows、办公室 LAN/真实多人、1350 主体整月、断电恢复验收。全部为隔离合成数据，没有真实资金/交易/生产数据、远端 push、Actions 触发、PR 写入、合并发布、凭据/持久权限或安全设置变更。


## 复现与停点

```sh
python -m unittest scripts.shadow_experiment.test_string_scan scripts.shadow_experiment.test_resources scripts.shadow_experiment.test_encoded_document scripts.shadow_experiment.test_history_restore scripts.shadow_experiment.test_service_contract scripts.shadow_experiment.prefix_cost.test_preflight scripts.shadow_experiment.prefix_cost.test_history_profile -v
PYTHONHASHSEED=0 python scripts/shadow_experiment/prefix_cost/compare_history.py --fixtures ../history-cost-20261103/fixtures --retained-reader ../json-scan-20261104/checkpoint-before.py --output ../json-scan-20261104/new-comparison
python -m unittest discover -s tests -v
node --test tests/test_*.cjs
```

本轮在完成有界扫描优化、完整回归和本地备份后停止扩展。下一步可先增加独立进程样本和控制负载，再判断扫描局部收益是否转化为总恢复收益；仍不应在没有全面证据时替换正常服务加载路径。
