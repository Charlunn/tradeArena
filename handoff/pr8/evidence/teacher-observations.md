# R5教师盲用阶段记录

## 完成情况

- 访问唯一给定地址 `http://127.0.0.1:18778/login`。以合成helper在Node进程内提供的密码完成 `r5final_teacher` 首次超级管理员创建与登录；不记录密码。
- 创建并启动房间 `3540be05ea15`。管理页显示训练范围 `2026-10-29` 至 `2026-11-05`、正常供需、NPC关闭、手动单步、1350个合成主体。建房前表单截图可见随机种子73和自定义截止日；房间卡显示当前交割日为 `2026-10-31`。
- 成员均为正常状态且由管理方指定主体：`r5final_gen` 发电交易员 -> 水电站001（仿真），下拉项ID `gen_hydro_001`；`r5final_load` 用电交易员 -> 电解铝003（仿真），ID `load_electrolytic_aluminum_003`；`r5final_retail` 售电交易员 -> 售电公司001（仿真），ID `retailer_001`。
- “开赛”只提交一次。初始反馈为“计算尚未完成，请保留本页，勿重复提交”；保留页面等待后收到开赛成功反馈及 `POST /api/manage/start` HTTP 200。开赛后和移动端刷新后均显示“比赛进行中”，手动单步 `0/20`、仿真时间 `10:00`。未推进时间、未结束阶段、未运行AI。
- 开赛前房间卡显示 `0/96` 点；开赛及刷新后显示 `40/96` 点，同时仍是手动单步 `0/20`、`10:00`。记录页面原文，不推断点数变化原因。

## 真实页面摩擦与工具问题

- 首次成员创建因显示姓名未进入表单而被浏览器原生校验拦截，没有发出成员创建请求；补填显示姓名并确认表单有效后成功创建。操作时逐条等待，避免异步填表相互覆盖。
- 移动端登录页原生截图可见窗口底部横向滚动条。管理页成员表在390px视口中有内部横向滚动（表宽约820px、可见宽约297px）；初始视图只见账号和姓名，须横向滑动才能看主体、状态和操作列。管理页观测 `innerWidth=390`、`documentElement.scrollWidth=375`；`documentElement.clientWidth` 与 `body.scrollWidth` 未单独读取，登录页根宽度数值未测。已关闭浏览器，不为补数重新进入；以截图分别记录页面原生滚动条和表格内部滚动。管理页的卡片/表单横向落在视口内，内容需纵向滚动。
- 首版采集器曾把password input value写入工具输出；发现后关闭进程并修正为统一脱敏，后续日志与证据不含密码。该问题属于测试工具，不是业务流程结论。
- 本次浏览器监听没有观察到console error、pageerror或requestfailed。

## 关键HTTP结果

- `POST /api/manage/bootstrap` 201
- `POST /api/manage/login` 200（桌面及移动端）
- `POST /api/manage/room` 201
- `POST /api/manage/member` 201（三名成员各一次）
- `POST /api/manage/assign` 200（三名成员各一次）
- `POST /api/manage/start` 200；随后 `GET /api/manage/overview` 200

## 证据截图

- `desktop-login.png`、`desktop-manage-initial.png`
- `desktop-room-configured-before-create.png`、`desktop-gen-subject-selected.png`、`desktop-load-subject-selected.png`、`desktop-retail-subject-selected.png`
- `desktop-member-setup.png`、`desktop-members-assigned.png`、`desktop-after-start.png`
- `mobile-login-initial.png`、`mobile-manage-top.png`、`mobile-members-rows.png`、`mobile-members-rows-right.png`、`mobile-manage-after-refresh.png`

## 未执行（交由后续协调）

- 三名成员独立登录及交易；原局时间推进、完整结算、下载与复盘；关联练习创建和对比复盘。
- 业务提交前的低内存停止条件未触发；本阶段结束时已正常关闭Playwright浏览器进程与桌面、移动上下文。



## 事后静态核对：成员初始密码

- 自写driver只从 `../../round4/coordinator/main-resume-prepared/synthetic-fixture-login.cjs` `require` 一个进程内字符串；当时只观察到类型为string、长度15。driver自身未读取或设置环境变量覆盖。helper文件内部未检查，因此helper是否有内部覆盖来源未知。
- driver的 `fillSecretId` 使用该字符串填充页面DOM字段 `#member-password`；该字段在页面控件盘点中为 `type=password`。三名成员最终提交前的表单 `checkValidity()` 均观测为true，成员创建各收到HTTP 201。
- readline每收到一行就异步启动handler，没有串行队列。把多条填表命令放在同一次stdin写入时，确实观察到表单异步竞争：姓名或账号一度为空/串接；发现后逐条发送并等待，最终表单校验为true才点击提交。
- driver没有在执行前统一脱敏所有 `c.value` 参数；`fillId`/`fillPlaceholder`按操作命令值填普通账号、姓名或筛选字段。成员密码命令仅包含操作名与DOM id，不含password参数；helper值在Node进程内由 `fillSecretId` handler `await locator.fill(password)`直接填入。没有任何命令把 `[REDACTED]` 填进密码框；`[REDACTED]`只用于修正后的控件日志展示。
- driver只记录HTTP方法、状态和URL，没有捕获请求体或postData；脱敏业务记录也没有请求体。因此实际POST序列化后的密码属性名、值长度和类型不可核实。命令调度记录显示提交前没有后续显式操作清空或覆盖 `#member-password`；不据此推断服务端请求体内容。没有重试或改密。
