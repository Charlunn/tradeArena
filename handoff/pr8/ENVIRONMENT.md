# 实际环境和可移植恢复

Windows / PowerShell，身份 CHARLUNCPT-WORK\Lenovo，工作目录 C:/Users/Lenovo/Documents/ChatGPT/gamble。测试源码在output/playwright/pr8-full-20261008/round4/fix-repo。外层gamble初始main不是PR8。

Python完整路径 C:/Users/Lenovo/Documents/Codex/2026-10-05/task/pr8-acceptance/venv312/Scripts/python.exe，实查3.12.14；所有实际调用 -B -X utf8。依赖来自既有venv（本轮未重新安装）；此前实查NumPy2.5.3、SciPy1.18.1，项目要求scipy>=1.11,<2。其他电脑须自行提供Python3.12并按requirements.txt安装，不能假设相同目录。

Node C:/Program Files/nodejs/node.exe；Playwright SDK既有缓存 C:/Users/Lenovo/AppData/Local/npm-cache/_npx/31e32ef8478fbf80/node_modules/playwright。真实浏览器成功方式为单Node SDK进程内创建/操作/关闭context，chromium.launch({channel:'chrome',headless:true,chromiumSandbox:true})；不跨Windows用户复用CLI daemon，不关沙箱、不加--no-sandbox。浏览器/Node精确版本在version-inventory.txt；若无法实查标UNKNOWN。无新连接或远程登记。

最后服务命令（在源码目录运行）：
```powershell
& 'C:/Users/Lenovo/Documents/Codex/2026-10-05/task/pr8-acceptance/venv312/Scripts/python.exe' -B -X utf8 -m arena.server --host 127.0.0.1 --port 18778 --home room --data-dir 'C:/Users/Lenovo/Documents/ChatGPT/gamble/output/playwright/pr8-full-20261008/round5-20261010/final255-business/data'
```
外层windows-resource-run.py负责资源采样，实际监听32220是PID不是端口。正常身份启动及操作一致，浏览器仅访问http://127.0.0.1:18778/login。用户已要求停止，不要自动执行本命令。

失败方法：py -3.12失败不证明机器无3.12；默认3.14曾与copy/deepcopy不兼容，裸3.12又缺numpy。CLI成功打开/失败操作/成功关闭曾跨执行身份和daemon目录而不共享session，后改单SDK；同名session不是共享证据。bundled Chromium missing executable一次0GET/0POST，改用已安装Chrome，不下载/绕权限；一次PID被误作端口ERR_CONNECTION_REFUSED，0POST。cold202是恢复期，10秒工具误超时不能当业务失效。长POST15/180秒工具超时后业务可能仍200，必须核实不能重发。必要600秒等待来自实际长档案约187秒，不是任意无限重试。SSH保留StrictHostKeyChecking=yes，正常账号处理主机/密钥确认；本次ls-remote成功。

账号/密码/session/management文件不交付。仅用户授权的三个虚拟账号经本地UI重置200；初始GEN403原因UNKNOWN。接手者用新的合成账号通过页面创建，不沿用本机登录存储。
