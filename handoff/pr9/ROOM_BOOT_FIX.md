# f08融合交易初始化阻断：缺少页面依赖

基线 `f08bca581a270768e1eb643eaf923ec54900b971`。本批产品代码仅在 `static/room.html` 的 `room.js` 前增加已登记的 `training-operation.js`，同样使用defer。不改JS业务行为、后端、缓存策略、认证、引擎或数据。

## 真实失败与根因

父线程已验证原生8777服务实际提供f08静态文件，并继续相同引擎/合成fixture。新独立售电角色在 `/room?room=06e9a68b9dc3&hour=0&delivery_day=2026-10-14` 只见空盘口、通用账号与禁用的本人订单/批量入口；20:41:27–20:44:50一次可见刷新仍没有数据或错误提示，没有业务提交。工作台/登录成功不能代替融合交易初始化通过。

20:48:10父线程原生Console终于重绘，约150错误中明确出现：

```text
Uncaught (in promise) TypeError: Cannot read properties of undefined (reading 'isLeaving')
isLeaving                    room.js:5:46
restoreRoomSession           room.js:551:6
                             room.js:591:1
```

同一错误来自定时器 `room.js:592:38`、手动刷新 `room.js:336:7 → HTMLButtonElement room.js:413:63`。父线程原生PNG为 `/workspace/shared/pr9-stream-ui/diagnostics/f08b-devtools-chooser-2048.png`；它在父线程机器，本执行环境没有该文件，未读取其像素。先前Console“空白/No issues”为陈旧重绘，不能作为JS已运行或无错误的证据。

确定根因是f08增加 `window.TrainingOperation.isLeaving()` 调用，而融合交易HTML没有加载该脚本。初始化在首个账号GET和try/catch之前调用它，故未获取账号、未显示失败提示；轮询及刷新也再次报错。`training-operation.js` 的路由本已存在，其他入口也已能返回200，所以不是helper404。旧HTTP测试只验证各页面引用资产的并集，未核对每页依赖；注入helper的局部状态测试也未捕获真实页面遗漏。这是本轮引入的产品阻断，不能归于宿主压力。

宿主I/O压力仍可并存：20:47回传bi约1,482,088/1,976,348、iowait7/12%、steal9/7%、可用1271MiB、无swap；Edge主进程/renderer major faults为122262/102823，Console重绘需约35秒。这些现象没有被本批修复或解释，不能把必要的JS依赖修复称为宿主问题的解决。

## 最小修复与检查边界

页面脚本顺序变为 `room-recovery.js → training-operation.js → room.js → room-pages.js`。原HTML其他字节保留。`/world/trade` 的真实HTTP302保留房间/小时/交割日并进入 `/room`，同样获得修复。登录、管理、世界公共/企业/组织者视图原有helper次序正确；真实HTTP检查现在逐页核对7个训练入口的helper存在、先于消费者及defer。

失败前新增检查确实为红：实际初始化函数在任何fetch前抛相同TypeError；实际HTTP `/room` 和 `/world/trade` 缺少helper，2个subtest失败。原始日志：[初始化失败](evidence/room-boot-node-before.log)、[HTTP依赖失败](evidence/room-boot-http-before.log)。

修复后针对性结果均exit0：

- Node **2 pass / 0 fail**。第一项依据真实HTML声明加载真实helper并执行实际初始化；第二项按未经修改的HTML脚本顺序执行所有完整生产脚本（包括内联入口、room及room-pages），不注入或替换helper接口，验证真实helper方法、账号GET启动、合成403后的可读失败提示，以及定时/手动刷新不再抛该错误。DOM/传输使用隔离适配器，不能称为原生UI验收。
- Python `tests.test_static_http` **3 tests / OK，1.657s**。实际服务8页面/22资产字节与MIME、7入口独立依赖顺序及首次bootstrap/空房接口；使用临时合成数据。没有运行全套或大数据场景。
- `git diff --check` 通过，`arena/`、`worldpilot/` 相对f08无差异。引擎指纹继续为 `923a455d311cf14a111fbb2f03fea0dcc8a6318624712503ace07b27b09ec930`，无需迁移或改写原fixture。

最终源码/日志哈希及时间：[元数据](evidence/room-boot-checks.json)、[Node](evidence/room-boot-node.log)、[HTTP](evidence/room-boot-http.log)。整页测试适配器最初补齐了document事件注册与容器查询接口后通过；这些测试桩缺项未归为产品缺陷。

## 接续原生验收

保留f08失败记录、旧源码、原合成fixture和原始角色评分，不以自选/重入4/4表示本次售电交易通过；本轮阻断尚未收到新UI/UX评分。正常停止旧服务后用修正提交启动同一隔离数据目录，仅一个服务写该目录。刷新/重新导航原房间，核对实际HTML包含helper、该脚本200且先于room，Console无上述错误、账号/交易主体/盘口和订单入口真实出现；再让角色按原身份/目标继续。宿主压力若阻碍观察，记录为验收工具边界，不能宣布界面通过。

沿用[静态修复交接](STATIC_UX_BATCH.md)和[盲测协议](BLIND_TEST.md)完成桌面/390px撤单/滚动/退出、售电实际交易、教师结算复盘，以及未见修复说明的新独立角色各自UI/UX评分。保持draft，不合并、发布或部署。
