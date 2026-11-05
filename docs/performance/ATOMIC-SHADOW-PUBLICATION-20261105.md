# 影子检查点发布完整性：临时文件冲突修复与冷恢复复测

## 本轮范围

从干净本地 `ee39ee5fe808bde97388819fc8f2c99819eac77a` 继续，先验证 11 月 4 日完整 bundle，保留全部旧提交、证据与合成夹具。该基线比远端 PR20 多 45 个本地提交。本轮只改离线实验 writer 和验证脚本，不改变正常 `arena` 服务、reader 的经济恢复逻辑、存档格式、资源预算、引擎兼容性或交易算法，影子恢复仍未接入正常服务。

当前 shell 每次执行有独立 PID 命名空间，不能从 `ps` 推断共享机器无其他工作。只读查询的历史线程为 completed，没有创建或续跑云任务；本轮自己的测试和性能阶段串行执行。

## 复现的缺陷与最小修复

旧 writer 用 `target.with_suffix('.tmp')` 作为固定临时名，有三个实际风险：

1. 目标本身以 `.tmp` 结尾时，临时文件就是目标。`wb` 会先截断旧检查点，随后 fsync 失败也无法保住旧文件。
2. `shadow.json` 与 `shadow.backup` 共用 `shadow.tmp`；同目标和同干名不同目标的并发写入可能串用文件。在此次确定性交错中，一个 replace 抛出 FileNotFoundError，并可能发布另一写入者的内容。
3. 固定临时名可能碰到已有无关成果或权威存档，且没有直接目标与权威存档别名检查。

现在拒绝目标与权威存档的相同路径、符号链接和硬链接别名。每次发布通过同目录独占创建的随机临时文件写入，flush、文件 fsync、关闭后才 replace；finally 只清理本次拥有的临时文件。不扫描或清理其他历史临时文件，不改变既有成果。

初始 7 个测试中 6 个方法出现共 8 次失败断言，另 1 个成功路径测试原本通过；保留 `publication-red.log`，不是把原本通过的测试算成红转绿。修复后 7/7，通过扩充后为 8/8：

- `.tmp` 目标在注入 fsync 失败后旧字节保持。
- 已有同干名临时成果不被覆盖或消费。
- 权威存档的直接路径、符号链接、硬链接别名拒绝且原字节不变。
- 两线程在 replace 前 rendezvous，验证同干名不同目标各自内容准确、同目标最终内容为其中一个完整文档、无 FileNotFoundError。
- 注入部分 write、flush、KeyboardInterrupt、replace 故障，以及底层 close 成功后 context-manager 退出时报错，旧目标与原存档保持；不将后一项等同于所有真实 close 故障。在本机可正常清理临时文件的条件下没有残留。
- replace 前只可见完整旧目标，待发布文件完整；replace 后是完整新目标。

这里证明的是文件发布原子性及所测异常隔离，不是同一个可变 room 的并发快照一致性、最新版本优先、恶意路径竞态防护或断电持久性。没有目录 fsync；文件系统本身拒绝清理时，unlink 也可能报错。本机 Linux 符号链接测试通过，不冒充 Windows 权限/文件语义验收。

## 冷恢复复测

重用 11 月 3 日两类合同的原隔离合成夹具，每类 8 主体、8 天。每合同运行 3 个插桩样本和 6 个无插桩样本，共 18 个新进程。顺序仍为 `P-full, P-old, P-new, U-full, U-old, U-new, U-new, U-old, U-full`。旧扫描臂为 49e0133 的 retained reader 加原扫描器，新扫描臂为 ee39ee5 的扫描器和本轮只改 writer 的模块；本轮没有再次改 scanner。

每次复制存档和虚拟账号，使用独立空索引；完整经济 oracle、审计全文及后续操作在 READY 后，不计入恢复时间。未清 OS 页缓存，所以是进程冷启动而不是文件冷缓存。自己的回归在 18 个样本全部结束后才启动。共享机器负载不可控，不跨日期池化样本，不将观察差异归因为本轮 writer 修复。

无插桩每臂每合同仅 2 次，以下为样本范围而非置信区间：

|合同|路径|spawn 到 READY 秒|进程 CPU 秒|VmHWM KiB|
|---|---|---:|---:|---:|
|成本加成|全重放|10.576–12.210|12.436–14.002|81,696|
|成本加成|旧扫描影子|6.250–7.774|7.789–9.284|144,832–145,000|
|成本加成|新扫描影子|6.536–9.754|8.100–11.544|144,776–145,024|
|固定价|全重放|9.433–10.244|10.983–12.096|81,480–81,520|
|固定价|旧扫描影子|8.756–10.318|10.392–11.855|144,724–144,740|
|固定价|新扫描影子|5.973–6.643|7.499–8.110|144,696–144,820|

成本加成新扫描的无插桩样本更慢，固定价更快；与上一天合同方向也不同，仍不能证明稳定总恢复收益。影子 RSS 显著高于全重放。插桩单次 wrapper 读取/预算/解析旧→新分别为 0.794→0.394s、1.307→0.580s；body 阶段分别 1.927→1.665s、4.112→4.554s。局部热点有证据，但不能把一处加速推演为总收益；嵌套 inclusive 阶段不能相加。

18/18 完整状态 hash、33 条原审计 ID/顺序/全文、3 个虚拟账号认证、同键不同意图拒绝、异主体回执隔离、重复索引恰好一次、终场拒绝且状态不变通过。两合同新旧影子经济调用数一致：224 tick、344 propose/commit、4 日结算、12 npc assess；没有少执行尾段。原始夹具、reader、量测文件及额外单列的当前/旧 scanner hash 在量测前后均保持。

## 回归与证据

已通过：36 项 focused，144.258 秒（含 8 项发布测试、active-prefix 有效经营/保存/再次恢复）；两合同各 13 项、合计 26 项负例/outbox；JavaScript 65/65、0 失败/取消/跳过；app.js/room.js 语法检查、改动 Python 的 compileall 和 git diff --check。

**最终完整 Python：442/442，2209.267 秒，OK、exit 0。** 01:04:15 UTC 启动，所有性能样本先结束；期间未修改测试所用源码。当前共享环境慢于前两天，保留完整日志，不用历史结果代替这次验证。此次没有 UI 改动，也没有把 JavaScript 控制流测试冒充浏览器验收。

负例脚本补充失败副作用断言：每个拒绝后、正常全重放前，检查权威存档字节保持且没有创建 SQLite 索引。它仅覆盖这些拒绝路径的文件副作用，没有覆盖已有索引的拒绝前后保持或尾段完成后的晚期拒绝，不代表全部失败或并发边界已封闭。

仓库同级 `atomic-publication-20261105/` 保留旧 writer、红/绿故障测试日志、18 组冷恢复 metrics/verification、conditions 和输入/源码 hash、远端只读结果、环境与各回归日志。原始虚拟账号及 SQLite 留在隔离证据目录，不作为清洁报告附件。此前所有 bundle 的 SHA256 在结束前再次核对。

## 远端和边界

2026-11-05 00:49 UTC 只读核对：PR19/20 仍草稿未合并；PR20 head `8fbcb9a0d70c2b04eae7d69622a31dfcc3ec2747`，六项检查为 10 月 23 日运行 [39961475937](https://github.com/Charlunn/tradeArena/actions/runs/39961475937) 的 success。这不是当前 45 个本地提交或本轮代码的 CI。便利 API 返回空后，使用支持的只读 GET 查看 check-runs/按 SHA 的 push run，没有触发 Actions。

没有权限拒绝，也没有绕过限制。未 push、写 PR、触发/重跑 Actions、合并或发布，未用真实账号、交易、资金或生产数据，未创建/扩大持久访问或改变安全设置。读到旧历史任务后没有向其发送任何继续开发消息。

来源可信性、通用尾段覆盖、并发 room 快照/发布顺序、Windows、1350 主体整月、真实多人/办公室 LAN 和断电恢复仍开放。下一步应优先设计受控负载的重复进程样本及更完整系统量测，再判断扫描的局部收益；不要把实验 reader 接入服务或声称月级性能问题已解决。

## 复现

```sh
python -m unittest scripts.shadow_experiment.test_publication -v
python -m unittest scripts.shadow_experiment.test_publication scripts.shadow_experiment.test_string_scan scripts.shadow_experiment.test_resources scripts.shadow_experiment.test_encoded_document scripts.shadow_experiment.test_history_restore scripts.shadow_experiment.test_service_contract scripts.shadow_experiment.prefix_cost.test_preflight scripts.shadow_experiment.prefix_cost.test_history_profile -v
PYTHONHASHSEED=0 python scripts/shadow_experiment/prefix_cost/compare_history.py --fixtures ../history-cost-20261103/fixtures --retained-reader ../json-scan-20261104/checkpoint-before.py --output ../atomic-publication-20261105/new-comparison
python scripts/shadow_experiment/negative.py ../history-cost-20261103/fixtures/cost_plus ../atomic-publication-20261105/new-negative-cost-plus
python scripts/shadow_experiment/negative.py ../history-cost-20261103/fixtures/fixed_price ../atomic-publication-20261105/new-negative-fixed-price
node --test tests/test_*.cjs
python -m unittest discover -s tests -v
```

重跑使用新输出目录，保留旧结果。当天停点为完成本次完整性修复、回归与可恢复本地备份，不无限扩展优化。
