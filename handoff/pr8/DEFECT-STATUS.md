# D21、D37–D46 最新状态

所有“局部通过”均不是最终4ab完整验收。复现和原截图详细路径见records/同名原记录，文件已随交接。

|ID/严重度|影响及复现|修复文件/提交|实际验证及缺口|
|---|---|---|---|
|D21 P2|历史/闭窗集中竞价仍可提交400；336历史日期输入随表单禁用无法纠正|room-pages.js 336+255（历史日期可改、合法门控即时更新）|336两宽FAIL；255普通日期同页改合法、按钮恢复PASS；最终闭窗再开窗/真正竞价清算未完成|
|D37 P2|新手把可买上限1.075当需求.717，真实多买.358|room.js 336就近区分上限/计划/缺口，保留自主合法策略|已应用；新独立新手复验NOT_RUN，不能称认知问题解决|
|D38 P2|越界GET400正文隐藏；year0000也误当断连|world.js/room.js 336+255，同目标日期纠正且拒绝year0|255两宽year0无非法请求并恢复合法日PASS；Nov6同页可见纠正证据不足，曾用正常URL恢复不替代|
|D39 P2|quick量价getByLabel不能定位|room.js 336明确label/id关联|255两宽真实可见填写/点击通过；最终角色完整回归未完成|
|D40 P3|favicon404|server.py/static/favicon.svg及页面link 336|已应用；最终浏览器完整资源errors检查未完成|
|D41 P1|未知申报可能再次确认，缺本人就地核查；390按钮裁切|room.js/room-reference.css 336 pending隔离锁定/核查/新空白草稿|组件18、实际255accepted200被工具drop后核查/刷新/跨页锁定局部通过；原toolTimeout保留；真实orders写OSError未触发，cancel/fill并发未完整|
|D42 P2|187秒ZIP等待只有灰按钮；RST失败提示不在当前viewport|world.js 336近按钮处理中/成功失败|已应用；最终实际大型ZIP/真正RST/两宽反馈复验NOT_RUN；旧260输运通过不等于UI通过|
|D43 P2|长交易表横滚把筛选和关闭卷走|room.js/room-reference.css 336表格独立滚动|255空表横滚/外部筛选关闭可用PASS；真实长表24多日操作NOT_RUN|
|D44 P2|教师把普通新房当同题练习，找不到关联入口|manage.js/manage.html 336终场原局关联入口|已应用；新teacher尚未终场/实践发现NOT_RUN|
|D45 P1|成员正常login后隐式overview选其他房403|server.py be5（含新增HTTP测试）|be5限定双房两宽/刷新/退出隔离PASS；255相同入口scopePASS但console403导致整体工具FAIL；4ab新GEN正常登录/本人房PASS，四角色最终NOT_RUN|
|D46 P2|390内部login容器scroll889，横滚499使card20→-479完全离屏|login.css 4ab，mobile overflow-x:hidden/overflow-y:auto|真实4ab原生横滚left0/card20及控件几何PASS；附带teacher冷恢复10秒timeout整体exit1保留；整体脚本不能写PASS|

H01最初错误登录记400是报告错误，历史原console实际403，已纠正文档；不是业务修复或本轮新结果。初始r5final_gen合成helper登录403原因UNKNOWN，用户授权仅3虚拟账号UI重置200，之后GEN200；未知密码衔接不能硬归认证bug，也不能称原因已解决。

其余D01–D36涉及财务终态、符号、跨月、生产标签、草稿race、等待反馈、历史交割日、原局返回、导出immutable/传输异常等，参见已提交代码REPAIR_NOTES及records/DEFECTS-historical；未逐项最终闭合的保持UNKNOWN，不以此交接阶段补测试或宣称全部修完。
