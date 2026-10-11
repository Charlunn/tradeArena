# D43：本人交易表横滑同时卷走筛选与底部关闭

非阻塞 UX 缺陷，已真实原生横滚复现，待集中修复。26037abbdabb7dd382d6bc7398325ec2042b9bbb，原局39660ecd66e0，390×900，Nov5/h13。

复现：正常登录发电成员→本人交易信息→选择Nov5/h13→在表格行上使用普通鼠标水平滚轮650px查看右侧状态。没有JS设置scrollLeft、force点击、业务POST或修改状态。case exit0仅表示诊断完成，controlsStayInViewport=false是UI失败。

实际：.cancel-list宽374、scrollWidth924、原生scrollLeft由0到550。交割日筛选x74→−476、查询按钮x210→−340、底部关闭x169.1875→−380.8125，全部离开视口。右侧状态可见，但上方留下大块空白，用户需横滚回去才能再次筛选或使用底部关闭。顶部×仍可正常关闭，此问题不称为完全无法关闭。

预期：只让数据表列横滚，筛选、计数及弹窗动作仍在正常可见布局，保留源列序、表格密度与既有modal比例。多个旧/新交割日筛选和右侧成交/已撤状态应在两宽正常操作。

根因候选已由源码证实：room.js openMyTrades把info-filter、table、info-count及modal-actions全部放入.cancel-list；room-reference.css .cancel-list overflow:auto，而table min-width900。需拆出仅表格滚动容器，不改账本或交易规则。

证据：my-trades-native-scroll/{before-wheel-390.png,after-wheel-390.png,results.json}、同名log/status，after已由root查看；0业务POST、context/browser正常关闭、source unchanged。先前cancel-fill脚本滚动所有祖先的截图不能单独证明普通用户行为，本次原生轮事件已补实证。
