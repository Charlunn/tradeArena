# D42：大型教师档案下载等待期间缺少可见处理提示

非阻塞UX问题，待集中修复。版本26037ab，原局39660ecd66e0，424点。

实际普通教师UI点击下载后，archive请求于17:48:05Z开始，服务器约187秒后才发送HTTP200。在17:51:05Z工具超时时，teacher-failure-1440.png显示“下载完整教师 ZIP”仅变灰禁用，旁边无正在生成/请等待/保持本页提示；root已实际查看。页面看起来只是按钮不可用，无法辨认长时间处理与卡住。

源码static/world.js organizer-download处理仅button.disabled=true，完成后才message成功/失败，没有开始反馈；fetch及response.blob完成后才触发下载事件。未观察真实用户重复点击，不能冒称已因此发生重复导出或数据损失。

预期：下载等待期间有就近可见且可读的处理提示（不伪造百分比），解释完成后自动下载、当前需要保持此页；结束时显示成功/失败并恢复控件。保留正常重复点击保护、锁外编码与权限。最终新数据实际桌面/390点击、等待、下载保存及失败反馈需复验，不能用测试终端30秒进度代替产品页面反馈。

证据：export-recovery-tools/d23-1440/teacher-failure-1440.png、D23-FIRST-TIMEOUT.md及该case真实events/request时间；这是实际页面问题，180秒工具预算另行纠正，不混为业务导出永远失败。

## 同版本实际 ZIP 连接中断后的失败反馈

原局768点：real-socket-tools-v4/archive-1440-firstcollect-v4 通过正常教师按钮发起一次完整ZIP GET，真实200headers后TCP RST，服务器新增白名单 action=decision-archive 的ConnectionResetError。普通刷新/导航、原房clock/book/可见参与者统计不变，代理正常STOP退出0，业务POST0。

实际archive-failure.png已由root查看：当前视口在下载按钮与参与者区域，看不到失败文字。download-failure.json的“Failed to fetch”来自页面顶部world-message；工具仅waitFor(state:visible)不能证明它在当前视口内。保留工具uiDownloadInterruption=PASS原结果，但协调判断为传输/状态恢复PASS、失败就近可见反馈FAIL。完整子项不能因该DOM检查而通过。修复应同时处理下载开始、持续处理中、失败及成功的近按钮反馈。

首次v3在发起archive之前因Response.json inspector cache evicted停止（业务POST0/archiveGET0），原first-error与正常proxy_closed保留；v4仅修复GETworld实际采证缓存，不变真实ZIP/RST协议。服务器ZIP写入中断通过不替代orders写异常；后者未在实际日志触发，仍NOT_RUN。
