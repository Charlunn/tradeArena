# D40 favicon资源404（待集中处理）

独立Nov发电盲测在26037ab普通页面登录/重进实际控制台：Failed to load resource: the server responded with a status of 404 (Not Found)，location pathname=/favicon.ico；没有API404。保存原始控制台定位在nov-generator证据，不能报告该测试控制台0错误。

此为浏览器默认图标缺失，非交易失败；业务继续。检查server静态明确allowlist未提供favicon，集中修复时提供合成通用图标或等价显式图标响应，不引入真实平台logo/品牌。新静态资源需按AGENTS加入allowlist并HTTP检查，普通浏览器复验404消除。

当前只有该实际报告的浏览器触发404；root其它headless专项无对应错误也应按各自真实记录写，不将本错误伪造成所有脚本都出现，或抹成无错误。原局+练习收集前不改业务代码。
