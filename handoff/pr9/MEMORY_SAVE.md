# PR9：流式保存与日界峰值对照

本轮冻结范围：同目录 tmp 流式 `json.dump` 后原子 replace；成员表主体列宽；订单/撤单表独立横向滚动和固定可见按钮区域；保留蓝红 `＋/−` 图标并加“申报/撤单”文字。快速申报仍为580px，撤单仍为70vw，原表列序保留。附针对性失败测试及单日界采样脚本。没有改变市场机制、主体规模、经济计算、逐点记录、候选发布、权限或凭据机制。

## 9742 原生现场与源码约束

原候选 `9742d69f58596a7e95eab0727061a6ffff94c23b` 保留。以下是父线程另一台云电脑的原生现场证据，本执行环境没有直接访问其房间、账号或浏览器 profile：

- 房间 `2721a0cbc131`，1350主体、三个成员交易；结束交易日后只点击一次下一天，随后一次只读核查。
- 权威JSON 15,183,062字节，mtime 18:31:44.9798，Oct12/point60，33命令、advance=0。
- tmp 0字节，mtime 18:32:48.469173；已保留备份，不提升为权威。
- Edge GPU exit_code9/network service crash 约18:32:48，之后页面Error9；服务原生终端 Killed/exit137，进程及8776监听消失。
- 普通权限缺少内核/cgroup OOM证据，没有提权。仅能确认SIGKILL风格终止，OOM、发信号者和浏览器根因均未证明。

旧代码的 `pending.write_text(json.dumps(payload), encoding='utf-8')` 必须先完成 dumps 再打开/截断tmp。若上述新mtime来自本次请求，候选推进、记录prepare、payload构造和dumps已经返回，窗口更接近UTF-8编码/写入。权威JSON仍为旧游标符合“替换成功才提交”的语义，不能据旧档判断候选没有计算完。

`/manage` 核查使用 `/api/manage/overview`；9742没有 `/clock-status` API。教师没有常态网络轮询；helper每秒更新本地小型游标缓存，恢复中202每2秒读overview，成员管理页可见时每5秒读取。overview不调用完整经济snapshot/export；管理员的1040条主体metadata约127,410 UTF-8字节（数组投影，不是现场抓包/浏览器堆）。其他world/room页面的3秒轮询应按实际URL分别调查，不能归到教师管理页。

推进仍保留live和private candidate，避免失败发布。已封存immutable/PackedValue共享，不可用稳态RSS直接乘2。point60到次日point40在一个事务内增加76个物理点；首日1040个非零售客户主体产生1040×96=99,840条原始账单点，在prepare边界前集中存活。JSON archive存config/commands/pending AI证据而非完整账单，但旧dumps字符串及UTF-8字节仍叠加于候选内存上。

## 本次保存变化与失败边界

流式编码保留原payload、ensure_ascii=False、默认分隔符、字段插入顺序及数值语义。tmp关闭成功后才replace，随后才做AI证据幂等索引，save返回后才发布候选。写入/关闭/编码/replace失败保留旧权威档案且不发布候选；索引失败保留已提交archive和pending证据。tmp仍不是恢复来源。没有新增原实现不存在的fsync承诺。

严格fingerprint兼容门槛保留：9742为 `1c322d6af96347fc20f692915881253d3d7b7386bd8dd0ff0ec7a1c4007e8f0f`；本轮引擎为 `923a455d311cf14a111fbb2f03fea0dcc8a6318624712503ace07b27b09ec930`。即使经济代码未变，server.py变化仍进入现有指纹。原9742数据保留在旧版本；新候选必须使用新的隔离合成数据目录，不能改指纹、覆盖旧档或声称无迁移即可续用旧房间。

`tests/test_room_stream_save.py` 验证真实归档的旧编码字节完全一致、四类失败、未提交候选隔离、以及索引顺序/证据保留。现有clock/progress/integrity检查分别提供原子性、合法窗口、权限、数值与原记录约束；它们不能证明Error9解决。

## 一组受控对照（结果待本次执行填写）

仅依次各运行一次：9742固定工作树与新候选，在同一Linux容器，无浏览器/全套测试并发，各自新建合成数据。不读取或继续推进原现场归档，不修改fingerprint门槛，不跑完整月份。

固定输入：1350主体，正常供需，NPC开启，seed73，2026-10-12开始，horizon_days=1（到2026-10-14），手动时钟，三种成员身份、delayed telemetry，12时段两笔小额买入/一笔卖出。使用现有20个tick达到point60，然后仅一次正常日界advance。它是可复现资源对照，不是原现场33命令的精确重现。

采样脚本：`scripts/benchmark_day_boundary.py`。按clone、剩余36点、日账单、次日40点、prepare、metadata payload、JSON编码/写入、replace、AI索引记录RSS，10ms采样，补充进程VmHWM/ru_maxrss。Python allocator和native NumPy/SciPy分配包含在RSS内；RSS不等于物体独占大小，阶段差值不能单独认定因果。

复现命令（必须全新输出目录，两个命令依次运行）：

```sh
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python scripts/benchmark_day_boundary.py --source-root /tmp/tradearena-pr9/baseline-9742 --output-dir /tmp/tradearena-pr9/day-boundary-9742
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python scripts/benchmark_day_boundary.py --source-root /workspace/tradeArena --output-dir /tmp/tradearena-pr9/day-boundary-stream
```

采样结束后才做完整逐点经济digest、原记录不变、归档旧编码字节比较与独立replay，以免验证额外分配混入推进峰值。两个版本分别创建自身fingerprint的归档；不篡改旧档版本。原始合成归档/SQLite/采样留/tmp，仓库只保存脱敏数值结果与方法。

## GUI与通过范围

Browser插件不可用；Playwright已安装，但保持sandbox的Chromium启动因SUID sandbox配置错误退出。没有关闭sandbox或改安全配置。两份现有browser组件检查同样在启动阶段阻塞，未产生成功交互或截图。针对性Node逻辑测试与HTTP资产检查不计作UI验收。

本轮布局改动需要父线程原生Edge单浏览器串行复测：桌面和窄屏成员表长名称；申报表与撤单表左右滚动、确认按钮；三种成员完成申报/撤单与核对记录。随后新参与者仅获得身份和目标，各自给锚定UI/UX评分与具体混淆/错误/结果证据。完整自动套件与大浏览器会话分开。

当前 Error9/exit137 原因和独立人机验收保持开放，不以原9742的206 tests/OK作为本次新代码或GUI的通过证据。
