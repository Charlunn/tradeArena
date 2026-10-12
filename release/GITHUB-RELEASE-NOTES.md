## Windows 免安装候选

请下载 Assets 中的 **tradeArena-0.1.0-rc.3-Windows-x64-portable.zip**，完整解压后双击 **Start.cmd**。无需安装系统 Python、pip、NumPy 或 SciPy；运行时已包含。GitHub 自动生成的 Source code 不含运行时，请不要把它当作可运行发行包。

首次仅本机创建管理员，正常 Ctrl+C 停止并重新启动后选择可信局域网地址；Windows网络授权需按实际专用网络确认，程序不自动修改防火墙。数据独立保存在当前用户LOCALAPPDATA/tradeArena/data。Configure.cmd更换访问范围，Backup.cmd停服备份。详情见包内release/INSTALL.md。

### 发布前检查

此Release仅由Windows构建任务在以下检查通过后创建：官方Python可执行文件签名、包内文件校验、Python3.13.5/NumPy2.2.4/SciPy1.15.3及求解器预检、临时空数据目录的HTTP登录页与静态文件启动检查。检查无需预装系统Python来运行解包后的系统。

此前Linux原生Edge已完成限定的前端交易与恢复验收。Windows CI检查不等于目标个人电脑上的浏览器全流程、多设备局域网、备份恢复或并发容量验收；这些仍需完成，因此标记为预发布候选。

### 范围与已知限制

合成教学市场，无真实资金或真实交易接口，不是青海市场官方数字孪生。成员画像仅本场，不作能力评分。月中结束训练仍可能暂计；管理员不是隔离租户。世界建房页在首交割日跨月、自动月底范围下存在日期摘要边界风险，首轮使用短练习或明确自定义截止日并核对实际范围。详细说明见release/NOTES.md。

ZIP不含用户账号、会话或训练数据。内置组件的许可证和来源校验清单随包保留。SHA256见同名校验文件。
