# 房间状态与操作反馈回归

本批变更只修界面、状态投影和导出归属，不改经济计算、交易机会、权限或存档。市场状态按终场、待开赛、物理阶段、非交易日、无合法D+2交割日、开放的优先序展示；暂停合法交易窗口仍可连续撮合，集中竞价须组织者统一出清。

- 融合快速交易模态按固定交割日和小时刷新公开委托、容量和价格约束，保留量价方向草稿。旧日期未同步、恢复中或关窗时禁止提交。
- 提交/撤销就近显示处理中、服务拒绝或响应尚未确认；HTTP成功后同步失败明确已提交，不自动重发。恢复202保留可信显示上下文，禁写，成功读取只清同步错误。
- 融合日结文件名与JSON从已认证room_session取得room_id，不能使用融合快照不存在的id。
- 累计账单说明全部已实现日期范围与点数；选日不筛累计账单。交易信息在时段列显示交割日并按日期筛选，申报日期保留独立口径。
- 企业工作台同题入口独立于终场复盘，使用业务返回的parent/retry正常链接；终场原局保持只读，服务端授权照常校验。
- 工业计划label关联可见select，其他主体关联数值input；保留能力导致的真实disabled，不使用force或改浏览器库。
- 请求已接受后读取遇202，控件恢复使用busy前的真实disabled状态，不能保存busy造成的临时禁用；恢复200清理同步提示。browser_accepted_recovery_components.cjs专项同时比较按钮前后状态和固定工艺选项DOM disabled值。
- 世界页窄屏使用原sidebar-foot独立一行保留“仿真 · 非真实交易平台”，不增加badge或管理菜单。

## 针对性检查

使用本轮已验证venv（Python3.12.14）运行：

```powershell
& 'C:/Users/Lenovo/Documents/Codex/2026-10-05/task/pr8-acceptance/venv312/Scripts/python.exe' -B -X utf8 -m unittest tests.test_market_availability tests.test_world_views tests.test_world_web
```

新增browser_ui_state_components.cjs使用明确合成HTTP组件夹具、Chrome sandbox与两种宽度；输入synthetic token仅用于隔离夹具，不读取真实认证或旧数据。配置PR8_PLAYWRIGHT_PACKAGE后运行脚本并给新输出目录，已有证据拒绝覆盖。它覆盖label与计划poll/保存/重进、202身份/禁写/清错、快速盘口/草稿/容量、延迟操作反馈、日期筛选及日结下载归属。夹具不能证明真实撮合、冷恢复、服务持久化或最终金融闭环。

```powershell
node --check static/room.js
node --check static/world.js
node --check static/room-pages.js
node tests/browser_ui_state_components.cjs NEW_OUTPUT_DIRECTORY
git diff --check
```

本批修改文件规范为UTF8/LF。快速申报580px、撤销70vw/窄屏约束及参考列序保持；仅移动日期按钮改为短目标日期。D27在途合并/旧日响应丢弃与D08按房/主体/日期草稿规则保留。

## 最终真实验收仍由协调者执行

冻结最终合并源码后，以新干净data分别完成原局与同题练习768点跨月全流程、真实双成员盘口变化、集中竞价、真实服务202冷恢复、D27延迟旧日、D08旧GET/计划保存、成员结果链接往返权限、下载逐点账本核对、两宽截图视检及最终全量。组件通过不代替上述实际验收。
