# f14f0a03资源预算改动：完整本地回归闭环

测试源码 **f14f0a03d4dd0d646f28adc3e13b70a556a2e7e0**，独立实验分支experiment/day-start-shadow。启动前工作树干净，无同类Python/Node测试进程；原两检查点SHA核对一致。整个回归期间源码与HEAD固定。没有修改正常服务arena/static/tests、原检查点、旧账或权限。

## 独立复核

重新读json_budget.py、checkpoint实际read/write入口与test_resources，未复现需要本轮修复的新缺陷：

- 实际读入口通过read_document执行fstat/有界read，再在json.loads之前预算预检；writer对内外最终序列化字节预算通过后才打开临时目标，读写同一外层上限。原schema/受限decode/引擎/配置/前缀/状态/权限/回执校验未放宽。
- 本轮显式运行9项资源单测；其余同源码真实入口边界证据逐一审阅并核验源码SHA完全相同，见independent-review.json及上一轮verified-writer/result.json：实际8,264,386字节恰好边界读写可用，少一字节均拒绝，原目标不改、reader不创建候选，新写副本尾部精确相等。**本轮未重复这组既有集成场景，不把复核说成新执行。**
- 字符串按编码字节、wrapper body framing例外与内层字段预算分开；转义、节点/深度/字段/容器、截断、重复键、非有限数和文件增长检查均有明确测试。写端可信状态构造/encoder中间对象仍在预算前分配，不能把文件上限说成整链路峰值内存上限；内部hash仍不是可信来源。

## 本轮实际通过

|检查|实际结果|
|---|---|
|仓库完整Python `python -m unittest discover -s tests -v`|**442项通过，1057.113秒，exit0，无skip**|
|实验资源 `python -m unittest scripts.shadow_experiment.test_resources -v`|**9项通过，0.057秒，exit0**；在scripts下，不属于上项442，单独列出|
|全部tests/test_*.cjs|**11文件65项通过，pass65/fail0**|
|全部已跟踪Python语法|**236文件**，按tokenize.open编码读取并ast.parse，通过|
|全部static/*.js `node --check`|**17文件通过**，包含README规定app.js/room.js|
|实际提交差异 `git diff --check fc478a1 f14f0a03`|exit0；另工作树diff检查通过|

完整Python覆盖两类合同、冷却/天气/预测证据、管理权限、跨月追补、原账不可变、HTTP未知回执、outbox/派生索引、恢复/导出等。故障注入日志中的预期400/403/503、索引暂缓与Python弃用提示保留，不是测试失败。本轮没有失败、断言放宽或代码修复。

这是当前提交的本地正确性结果，不能用全量测试时长推导恢复提速。未额外启动1350主体整月或重复此前手工长测。最终文档提交只增加本报告，arena/static/tests/scripts与测试源码f14f0a03相同。

## 保存与边界

证据 `/workspace/tradeArena/tmp/shadow-resource-full-20261025`：regression-conditions.json、原Python/JS日志与终态JSON、experimental-resources.log、语法/实际diff结果、独立复核与源码SHA、原检查点哈希、完整本地提交bundle/manifest/ZIP读回。

主开发分支仍为30提交efc627c，原实验69325ad、资源改动f14f0a03及全部旧证据/原档保留；本轮仅新增文档保存验证结果。没有正常服务接管、推送、Actions、PR正文、合并发布、付费、真实交易/生产数据、持久访问或安全设置变化。

**未运行/未验收**：流式writer峰值内存约束、来源真实性机制、全语义恶意状态验证、正常服务自动选择/回退、任意微秒prepared报价、Windows、真实浏览器桌面/窄屏、办公室LAN、1350/月级规模性能及断电。此前受限日初影子可行性与13项拒用/outbox实验属于各自原提交证据，不能宣称本轮上线或性能成功；历史冷恢复异常仍未解释。停在既有审查门槛，不自动扩展架构或功能。
