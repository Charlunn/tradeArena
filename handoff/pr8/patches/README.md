# 补丁状态，禁止盲目应用

当前代码4ab9f31。historical-16-on-be5.patch原基线be5a1014，已应用并纳入336c2e8，不能再应用；随后255和4ab又有增量。historical-D21-prepared.patch基线336，曾仅准备，最终255按实际复现应用了对应思路，不能再应用到当前。historical-resource-minimum.patch为外部工具原版基线，当前windows-resource-run.py已应用，实际局部运行成功，原全unit资源采样失败保留。

tools/prepared-not-run下为已有续接工具，不是已执行证据；没有在交接期间执行或应用。旧fix-preparation中的01/03/05/07/09/11/13/15是互相覆盖的演进候选，不是顺序补丁；最终16取代它们。尚未应用的独立业务补丁：目前没有确认的独立剩余业务补丁；未知候选不得自动应用。原外部nonzero STATIC-DIFF是工具准备，不是业务修复。

操作顺序：先核实HEAD及本状态，再阅读剩余清单和真实页面。用户要求后续不再编写其他脚本测试用例；保留现有工具，但未执行状态不能写通过。

nonzero-tool-static-diff.patch：原旧260 coordinator工具准备的差异，仅归档；精确工具文件基线未进一步实查，UNKNOWN，没有对当前代码的应用顺序，不要应用。原01–15候选未交付可执行顺序，因为已被16替代；保留本机原件的索引见下。
