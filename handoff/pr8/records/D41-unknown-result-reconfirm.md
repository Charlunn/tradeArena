# D41：未知申报结果时仍显示可确认按钮，缺少就地核查动作

状态：已验证 UI 摩擦/重复申报风险，待集中修复；没有用第二次POST制造重复订单。

版本26037abbdabb7dd382d6bc7398325ec2042b9bbb，room39660ecd66e0，424/manual暂停。真实D29两宽：Nov4/h8或h9，固定用电主体普通申报.001@200；工具只在route.fetch收到实际200后丢弃浏览器响应。页面显示“响应尚未确认，请刷新核对实际结果，不要重复提交。”，但截图的“确定”仍蓝色可用；原表单草稿仍在，弹窗没有就地刷新/核查按钮。移动端也是同一状态。

预期：未知结果时保留明确反馈，防止用户把同一草稿再次确认作为重试；提供可发现的正常核查入口，核查或明确结束未知尝试后才恢复新申报。不能仅靠红字要求用户不点仍可用的确认。普通成功/明确拒绝后可继续新申报的行为应保留。

证据：export-recovery-tools/d29-{1440,390}/fixed-unknown-response-*.png（root已查看）及unknown-ui.json、results.json；static/room.js 的updateQuickTradeForm仅按busy/ready/cap设置submit.disabled，catch显示未知提示后没有未知结果状态。

D29本次已有子项通过：恰好1真实POST、1单1机会；无自动重发；普通关闭弹窗、刷新、本人交易信息和reload核对恢复；原委托保持、时钟无假暂停；两宽exit0/source unchanged。工具自身限制第二POST，故该记录**不能证明应用阻止手动再次确认**。D41只依据实际可用控件与缺少核查入口，不声称已实际产生重复单。

控制台预期网络失败已保存并分类。realServerBrokenPipe仍未执行，不能由route.abort实验冒充真实socket断开分支。
