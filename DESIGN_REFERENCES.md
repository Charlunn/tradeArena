# 虚拟青海的现有方案借鉴

这是 2026 年 9 月 30 日的静态源码与文档研究，尚未安装或跑通这些框架。候选方向是现有 tradeArena 加一个可选的 PyPSA 与 HiGHS 优化后端，先验证小场景，再决定是否采用。现有撮合、青海规则与结算继续单独维护，不把多个仿真框架直接拼接。

## 优先验证 PyPSA

[官方代码及功能](https://github.com/PyPSA/PyPSA)包含机组、储能、线性网络约束和多时段优化。[代码许可证](https://github.com/PyPSA/PyPSA/blob/master/LICENSE)为 MIT；文档与依赖须分别核对许可。它包含 NumPy、SciPy、pandas、Linopy、HiGHS 等依赖，不是一个零依赖小模块。[依赖定义](https://github.com/PyPSA/PyPSA/blob/master/pyproject.toml)

建议以独立可选进程接受资产、负荷、可用容量、网络和初始状态，返回调度及约束结果。需要明确 MW 与 MWh 换算、时间步、失败处理和版本；不是每笔融合委托都重算全网。

[供需报价示例](https://docs.pypsa.org/latest/examples/demand-supply-bids/)可参考报价映射。但成本最小化、报价出清与青海价格结算是不同问题，不能把优化目标或节点影子价格直接充当青海结算价格。

[滚动时域示例](https://docs.pypsa.org/latest/examples/rolling-horizon/)没有自动构建真实预报误差或预报发布时间，必须由我们的信息层管理。含整数启停的优化不能直接保证提供可用的价格对偶；参见[机组组合示例](https://docs.pypsa.org/latest/examples/unit-commitment/)。

## ASSUME 用于独立研究对照

[ASSUME](https://github.com/assume-framework/assume)适合借鉴策略接口、多主体实验与出清流程。[许可证](https://github.com/assume-framework/assume/blob/main/LICENSE.txt)为 AGPL-3.0-or-later，涉及源码提供等义务，不能未经部署及许可审查整体移植，也不能以拆服务就自动豁免。其自身管理时钟、代理容器和输出，与 room 职责重叠。[world.py](https://github.com/assume-framework/assume/blob/main/assume/world.py)

## 其他设计参考

- [AMES](https://github.com/ames-market/AMES-V5.0)：日前与实时出清、机组状态衔接、基准算例。V5 的 Java 和外部工具链使整体移植成本较高，许可证是自定义 Battelle 文本，不能笼统叫 MIT
- [Power TAC](https://github.com/powertac/powertac-server)：公开与私有信息、天气与负荷、比赛账户和复盘。Java 多模块；仓库标 Apache-2.0，本次未完成所有许可证文件及依赖的全文审计
- [TESP](https://www.pnnl.gov/projects/transactive-systems-program/simulation-platform-tesp)：合成电网、输配电与交易代理联合仿真。优先借接口和同步设计，需要细到楼宇、配网和通信时再评估整套采用

这些项目证明宽口径“行业首创”不合适。青海专属规则、主体级供需因果、信息边界和可证明的训练效果，仍然是值得做深的方向。代码与数据许可应针对最后选定版本逐项核验；以上不是完成商业合规审计的结论。
