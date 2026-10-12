# Windows 双击候选验证边界

2026-10-12，北京时间15:13。用户希望个人电脑局域网一键部署。

候选源码767cf67dc5ed4a1e05958bf4fee7cf62f87f77bf；版本0.1.0-rc.2；交付ZIP tradeArena-0.1.0-rc.2-Windows.zip，SHA256 6b25d946840263de3d462593fdb0825f187613ba508eebb51fc6c9512444ee32。

新增Start.cmd、Configure.cmd、Backup.cmd及release/windows_start.py。独立venv、固定PyPI依赖、首次仅loopback管理员初始化、选择并保存可信内网地址、稳定私有数据目录、版本更换前冷备份，均不改防火墙或创建系统服务。Python未安装需先从官网安装64位3.13，因此不宣称完全免安装。

已执行：Python语法检查、包逐文件哈希检查、仅允许私有IPv4候选筛选、首次未初始化强制loopback、保存地址失效重新选择、活动数据锁阻止备份、备份数据完整、前后版本manifest分别保留。全部通过。这些是Linux上的辅助逻辑与封装检查。

未执行：Windows批处理实际运行、venv首次安装、Windows文件锁、Ctrl+C停服、目标局域网跨设备、防火墙与目标机恢复。不能据此判断Windows部署验收通过。目标个人电脑显示离线；工作电脑虽在线，未擅自改用。未合并或正式发布。

后续必须在目标Windows环境完成首次安装/首次管理员/局域网两角色访问、再次双击、重复启动、停止备份恢复；继续保持业务版本与既有验收范围，不重启整轮UIUX设计。
