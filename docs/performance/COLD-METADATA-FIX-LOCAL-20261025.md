# 加载轮询无用解析：候选修复与严格兼容阻塞

上一轮没有工具、审批或auto-review拒绝修复；只交提案是基线阶段边界。本轮在独立工作树 `fix/cold-metadata-parse-local` 应用最小修复，原性能分支与所有旧档、基线证据不变。

`world_api.resolve` 只在未分配成员确实需要核对历史join/token时读取并解析档案。管理员、已分配room_id或room_assignments成员直接使用已有排队路径。已加载房间仍执行原identity检查。没有新权限、权限缓存、模型/交易/账务改动。

## 测试先行

- 新增12项冷准入用例：原代码运行12项，4项失败（管理员、超级管理员及两种已分配成员仍读取未使用档案）；其余8项通过。
- 应用两行移动后12/12通过，0.003秒。
- 现有HTTP冷恢复/重复并发轮询/失败与队列边界/管理撤权回归12/12通过，47.823秒。
- 禁用管理员重启后拒绝、指纹不兼容且不覆盖档案：2/2通过，5.291秒。
- 修复后合计26项定向测试通过。未跑完整416项、JS、Windows或真实LAN；没有声称业务规模性能已改善。

## 实际执行的原档加载及阻塞

原31天档案全体输入文件复制到独立测试存储，大小与SHA256逐项匹配。原JSON SHA256为 `42d16dd948d851ee6326bb5b470014c6dc18cfbb32401a2285d263fbded95775`，加载尝试前后不变。

实际调用候选源码的 `server.load_room`，0.010510秒被既有 `require_compatible` 拒绝：

> saved simulation uses a different engine; retain the archive and open it with its original code version

原因是 `engine_version._fingerprint` 对全部arena Python源码（包括world_api服务代码）做内容指纹：

- 原档/旧引擎：`9757f0fe409acf839940d58bd8d164a5782a488a57bd2671f0d479d8783eaf07`
- 两行修复后的引擎：`c3e08332722d590c9737d96896bcc73c7160f6c9cb2f27ed36b0bf94f5022efe`

没有修改指纹算法、兼容判断或原档头，没有白名单、指纹替换、自动迁移、运行时移植函数或隐藏绕过。这个耗时是拒绝耗时，不是恢复测量。无法同时满足“新源码直接加载同一旧原档”与当前“严格全部源码指纹一致”的约束；需要父会话明确对照协议取舍。依赖该加载的31天首次可用HTTP/CPU内存/账务与审计/终场推进前后对照未运行，不借旧基线冒充通过。

建议保留严格校验与旧原件匹配源码，使用固定输入分别生成两个版本的兼容档案做匹配工作量对照；这会改变“完全相同原档”条件，故本轮没有自行执行。另一条路是单独设计和审查版本化恢复协议，范围更大，不属于本轮两行修复。

## 浏览器

使用frontend-testing-debugging技能。Browser插件未提供；已有Playwright和系统Chromium151，因此尝试 `chromium.launch({executablePath:'/usr/bin/chromium',headless:true,chromiumSandbox:true})`。浏览器在打开页面前自行中止：SUID sandbox helper配置不正确。未关闭沙箱、未chmod/chown、未修改安全设置或扩容。桌面/窄屏页面、截图、console及交互均未运行；该失败是浏览器环境技术错误，不是auto-review拒绝。现有真实HTTP回归通过不能替代浏览器QA。

## 保存及下一步

候选代码与12项新用例本地提交；主分支 `perf/multiuser-persistence` 保持 `32140b1cd83f2c883677871900780000de8154ab`。证据在原工作区 `tmp/cold-metadata-fix-20261025/`，含红/绿/HTTP/拒绝日志、原档独立副本、清单及包含全部本地提交的累计bundle。

当前阻塞是明确的指纹/对照要求冲突，以及浏览器沙箱配置；没有申请或获得新的兼容例外或安全权限。Actions/rerun/push/付费资源/PR20正文/合并发布全部未执行。待父会话确定对照协议后继续性能与业务等价验证。
