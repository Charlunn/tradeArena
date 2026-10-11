# D39 快速申报量价输入缺关联标签（待集中修复）

实际source26037abbdabb7dd382d6bc7398325ec2042b9bbb，root独立协调只读审计；qa4_fixed，当前同房39660ecd66e0，11/4 h7正常快速弹窗，1440/390。只普通登录和打开/关闭弹窗，0业务POST，没有force或更改DOM数据。

实际visibleLabelText为“申报电量：”“申报价格：”，但两个input.labels均[]，aria-label/aria-labelledby均null；getByLabel对应文字匹配0。相邻label位于quick-line，没有for也未包裹input。数量和价格输入因此缺少程序化可访问名称，不是只凭某盲测者误用textbox role推断。

预期：可见量价标签与唯一输入正确绑定，辅助技术和按真实标签操作能区分MWh数量与元/MWh价格；两宽不依赖易变input序号。视觉层级、字段顺序、交易规则和源式模态保持。

实际无障碍关联FAIL；捕获工具exit0只说明实际审计完整。证据quick-label-audit/results.json、两宽quick-fields截图与quick-label-audit-26037ab.log/status；源码候选static/room.js快速表单label未设置for。后续集中只需绑定现有id或等价语义，不能把自选量价改为自动正确答案。

盲测的错误role、固定300ms过早检查、模糊名称匹配等另属工具错误，不能全部归为该缺陷。此问题非阻塞，先完成原局和练习收集，再修复与实际两宽回归，并让新手继续自主经营。
