# PR8 停止执行时的接续状态

用户已停止所有测试和修复。本交接只写资料，不运行测试、导出、构造、服务或浏览器，不应用补丁、不提交。现有分支 `feature/unified-market-world`，本次只读 HEAD 为 `4ab9f31eb561e99e7e5333cd7d2dd767f8a8d439`；引擎 FP `285b306d63688167010cc5f1e071b05b7bf7d83f122fc02794136cd274f336ef`。此状态不代表 PR8 验收通过。

下列地址均以本仓库根目录为基准。`E = ../../` 表示现有旁置证据根目录；证据没有复制进 Git。若移交到其他电脑，须另行提供经过白名单筛选的经济证据包并保存相对目录，不能只凭本分支获得历史数据。

## 各存档实际状态与不可重复动作

旧260源码为 `26037abbdabb7dd382d6bc7398325ec2042b9bbb`，旧 FP 为 `b23279708af34f465f0185fc217c12061af2ae1a8b69a5ce76cdd66c9eee02df`。其仓库相对位置 `../../../pr8-small-check-20261008/repo`。旧数据不可用新 FP 强制恢复，旧通过项不继承为最终4ab通过。

| 存档 | 已保存点数/阶段 | 已成功且禁止重复的操作 | 依据（相对 E） |
|---|---|---|---|
| 原局39660ecd66e0，1350/seed42/outage/NPCfalse | 768终场 | start、已成交/撤单/计划及全部推进；已有完整资金核算，November仍非完整自然月 | `round4/ORIGINAL-768-SUMMARY.md` |
| 七房baseline30fdef50f3ba、contract89f124e0dbf3、hydro75 **41120ddb8b22**、avoid_peak c698e43b8877、catch_up c8c7951922e1、cloudy915ce9635802、outage9083fa13e5aa | 全部768；各真实328/768ZIP，共14份 | 各start一次、已接受计划/单因素修改、合同房.01@200 Oct31h12 hydro→retailer成交及全部推进；不要沿用早期暂停记录再start avoid_peak | `physical-final-tools/actual-seven-18773/FINAL-SEVEN-SUMMARY.json`；`physical-final-tools/cf73-firstcollect-26037ab-data` |
| 储能1440A63f9a7ce5b84/B468332d6dc5a；390A8b81b2c8d275/B726cbd596403 | 全部768；全8日资金/物理/前缀核验已有各自限定PASS | start、B正常+1/−1计划及全部推进；不要重复充放电或重建房 | `physical-final-tools/storage-ui/RESUME-SOURCE260-HANDOFF-20261009.md` |
| 短四solarA ce00818eade7/B b8fb29223009；thermalA a787880c6e8c/B6cfacd727259，1350/Oct29–31 | 全部64/manual paused；64仅完成物理point63 | 各start一次；各SELL/BUY .01@200 Oct31h12已匹配trade1/order1/2、各用1机会；40→41、41→60、60→64已成功；不得重提原订单或重复开赛 | `physical-final-tools/R06-*-MATCH41-HANDOFF.json`；`round4/coordinator/r06-advance-prepared/actual-*-60-64-*/HANDOFF.json`；数据 `physical-final-tools/r06-short-data-2026-10-09T11-47-05-255Z` |
| 缺参考3d88f6acff8a | 287/manual paused | start40；GEN/LOAD Oct31h8 .010@284真实trade1，SELL1/BUY2；136/287推进已接受。原287采证因辅助端口忽略响应失败，不得重做业务 | `round3-audit/missing-reference/ui-firstcollect-tools/MISSING-ACTUAL-FIRST-COLLECTION-NOTE.md`、`MISSING-287-CAPTURE-FIRST-ERROR.md`；数据同目录 `data-firstcollect-26037ab` |
| 非零调整142dcdc17da0 | 50/trading paused，trade_step10 | start40、10次clock-step、两笔真实成交：trade1 .01@180(SELL1/BUY2)，trade2 .01@284(SELL3/BUY4)，均Oct31h12；两主体各used2/rem698。平均参考.232、总名义合同价4.64元已独立算，尚非月终调整PASS | `round3-audit/missing-reference/ui-firstcollect-tools/nonzero-second50-v1-20261009T1350/HANDOFF.json`；数据同目录 `data-nonzero-firstcollect-26037ab` |
| 关联练习60c29ee47904 | 424/768，Nov2交易窗口/manual paused | 关联create201、start、推进424、Nov5h0 GEN/RETAIL .638@200匹配已成功；用电练习目标未完成。不要把原局nov-load记录填入此房 | `round4/coordinator/MAIN-PRACTICE-RESUME-READONLY.md`；数据 `data-round4` |
| 普通盲建26febf70efa9 | 0未开赛（已有记录） | 普通create成功但不是关联练习；不得算关联目标完成 | `round4/ORIGINAL-768-SUMMARY.md` |
| be5/336/255小回归房 | 历史独立小fixture；255 A a6e07cdfd87c=60delivery/B51f1c279fe3d=40trading | 255两房各一次.01@200原POST200响应丢失，A BUY1/B SELL1，各used1/rem699，无成交；A一次endtrading40→60。原工具错保留，不能再提交原单 | `round5-20261010/live-regression-255-tools/HANDOFF-255-20261010T0153.md`；小fixture不代替默认1350验收 |
| 最终主房 **3540be05ea15**，1350/Oct29–Nov5/seed73/normal/NPCfalse | 40/manual paused（停止时最后UI记录） | 教师普通建房、三角色分配及start已成功；已批准三个虚拟账号重置已完成，不能为恢复盲验重复重置。GEN订单1 SELL1MWh@284 Oct31h10原POST200，随后cancel-period order_ids[1]200；used2/rem698、0fill/0open/0holding。LOAD无成功browser/0businessPOST；RETAIL未执行 | `round5-20261010/blind-generator255/RESULT.md`；数据 `round5-20261010/final255-business/data`；教师起源255，后4ab仅JS/CSS兼容同FP正常恢复 |

七房物理/独立配对已完成的限定结果不能掩盖旧D45整体UI FAIL。原hydro effects FAIL为隐式默认计划与显式单命令结构差异；补充独立隔离核验仅解释该差异，原失败保留。两排产实际物理/生产/账单非零已核；交易限额/真实成交UI仍须按明确R06缺口判断。

原cancel-vs-fill BUY_FIRST已有1440 trade15(sell89/buy90 Nov5h12)、390 trade16(sell91/buy92 Nov5h13)；CANCEL_FIRST受控请求重叠v2只有准备，不能称执行。原局已终场，不可再拿原局开新委托凑竞争证明。

## 停止与源码边界

最终自有18778服务session75473已由根正常Ctrl+C关闭，exit1属中断；根确认端口及已知PID32220/22624/32040无返回。本交接未重新查进程或启动服务。本人255回归全部SDK/18777已正常关闭；历史七房、储能、短四、ref/nonzero服务关闭状态见各handoff。未知进程不处理。

源码历史：260/FPb232 → be5a1014b8f00d2102be10951174cbd33645faf6/D45修复/FP285b →336c2e8d23f42321e4b708a21b3ac5de46d40f5a →255e00eec97fdafbeebb3756e8b9851fc5be217d/日期修复 →4ab9f31eb561e99e7e5333cd7d2dd767f8a8d439/mobile修复。后三者FP同285b，但UI验收与单测仍须绑定实际SHA，不能把336全unit写成4ab已测。

## 安全移交范围

不要复制或提交management文件、密码、登录helper内容、浏览器session/storage/cookie、auth数据库或含host/invite/token digest的原始room持久化文件。原data目录只在本机原样保留；不是可直接发送的数据包。本交接没有打开这些凭据/会话内容。

按 `arena/server.py::write_training_archive` 的源码schema，经济ZIP包含manifest/configuration、过滤token_digest/name的commands、market_events、physical_rows、interval_ledger、initial_contracts、trades、order_outcomes、settlements、final_settlements、settlement_adjustments、monthly_adjustment_ledger、decisions与expert_annotations等合成经济记录。既有teacher ZIP、成员CSV/公开复盘JSON、独立报告和脱敏截图/日志可作为白名单候选；移交前只选择这些具体文件，不整目录复制。交易资料是虚拟经济，仍保留source/FP/room/actor/count归属及隐私范围。

训练ZIP不是server data-dir，不能直接当冷恢复存档；新机若需恢复业务，须另获授权并确认经济档案合法导入/commands-only恢复工具、创建新的虚拟账号关联，不能迁移旧凭据或强行跨FP载入。当前没有执行移交/导入/重放。

必要候选文件、字节数及已有hash见本文附录。建议未来复制前后对同一文件算SHA256，保存逻辑相对路径/bytes/hash/source/FP/room/count清单；已有hash是历史记录，未在本次重新读大ZIP计算。文件大小只读元数据，不是档案有效性复验。14七房328/768ZIP共1360564276 bytes（约1.267GiB）；不要上传这类大档到Git分支。


### 七房已有档案（历史报告hash，未重新计算）

| E相对文件 | bytes | SHA256 |
|---|---:|---|
| `physical-final-tools/actual-seven-18773/avoid_peak-advance-328/snapshot-c698e43b8877-328.zip` | 58896915 | `94c9d191294e4d7ff8b1be96bed25f4a901ae24694bf7e5e2ab89c5522f39637` |
| `physical-final-tools/actual-seven-18773/avoid_peak-advance-768/snapshot-c698e43b8877-768.zip` | 134930314 | `99d0757f8102be13ab0ddeafdb9d680b9353538cee23c77b474e8e37b8ba243d` |
| `physical-final-tools/actual-seven-18773/baseline-advance-328/snapshot-30fdef50f3ba-328.zip` | 58890766 | `86bbb2d473ded3376861a4ef485bb670d3c270747d5e893b219e6836738ad85c` |
| `physical-final-tools/actual-seven-18773/baseline-advance-768/snapshot-30fdef50f3ba-768.zip` | 134923967 | `623007f6ffd7afc84a3da474e017912ef3dda6c6b0b7f1f5c498a12a5f3120b0` |
| `physical-final-tools/actual-seven-18773/catch_up-advance-328/snapshot-c8c7951922e1-328.zip` | 58890498 | `f5916e44a19127977fc9c8ff489631d7111496c8fb75e850f3260d47319d69fb` |
| `physical-final-tools/actual-seven-18773/catch_up-advance-768/snapshot-c8c7951922e1-768.zip` | 134925272 | `326b6cf511f69e33c8d06b9d83bc8826d6d3c6bab06aaccd335688233371fe31` |
| `physical-final-tools/actual-seven-18773/cloudy-advance-328/snapshot-915ce9635802-328.zip` | 58826325 | `dc8dddfd4fb1f1fa31af723f17ef9bf27cb4a8c5e0b8b100efaf1af2a659b394` |
| `physical-final-tools/actual-seven-18773/cloudy-advance-768/snapshot-915ce9635802-768.zip` | 134758682 | `8f935577a06fab04bc43a431aa97b188c05d76aebe71b13a3c649a1b39a3fefc` |
| `physical-final-tools/actual-seven-18773/contract-advance-328/snapshot-89f124e0dbf3-328.zip` | 58917123 | `59ebfd9fc912477f60e2a61da9cbd78f90ff270a00b2385369f763925928e118` |
| `physical-final-tools/actual-seven-18773/contract-advance-768/snapshot-89f124e0dbf3-768.zip` | 134941976 | `46aadaf0d3e5e138712b9898a6d78dcad4281fc6f659f0641198abefdb34899d` |
| `physical-final-tools/actual-seven-18773/hydro75-advance-328/snapshot-41120ddb8b22-328.zip` | 58861159 | `62d86f4302e79165747169056f4f093ec0dae5c90b0e7a37f7d6fa6395505154` |
| `physical-final-tools/actual-seven-18773/hydro75-advance-768/snapshot-41120ddb8b22-768.zip` | 134872287 | `6218a98ba4f4189169f5944d1b5ae500feb634f0b229dc75fe2f2ad43dd55e18` |
| `physical-final-tools/actual-seven-18773/outage-advance-328/snapshot-9083fa13e5aa-328.zip` | 60100525 | `a44461c323ee5ead9c49f011ea6b0ece5e6c146bef35463c1a18bba6c4519a78` |
| `physical-final-tools/actual-seven-18773/outage-advance-768/snapshot-9083fa13e5aa-768.zip` | 137828467 | `7b8f745e518d2a7891137fd276499dce0c7878ec2da1c057975fb69c8030f371` |

### 其他必要经济档案（本次只读文件大小；hash由已有报告或未来移交核对）

| E相对文件 | bytes | hash建议 |
|---|---:|---|
| `round4/original-final768/snapshot-39660ecd66e0-768.zip` | 139852687 | 记录SHA256 `85cb8c3c14231ff049485533c01ab2222925f205aa19ce75019fb22efd63c635` |
| `round4/practice-advance328/snapshot-60c29ee47904-328.zip` | 59640619 | 引用对应原audit输入hash；复制前后独立SHA256核对 |
| `physical-final-tools/storage-ui/actual-1440-baseline-complete/snapshot-63f9a7ce5b84-328.zip` | 58890699 | 引用对应原audit输入hash；复制前后独立SHA256核对 |
| `physical-final-tools/storage-ui/actual-1440-storage-complete/snapshot-468332d6dc5a-328.zip` | 58918867 | 引用对应原audit输入hash；复制前后独立SHA256核对 |
| `physical-final-tools/storage-ui/actual-1440-storage-complete/snapshot-468332d6dc5a-768.zip` | 134950772 | 引用对应原audit输入hash；复制前后独立SHA256核对 |
| `physical-final-tools/storage-ui/resume-1440-baseline-finalzip-20261009/snapshot-63f9a7ce5b84-768.zip` | 134923897 | 引用对应原audit输入hash；复制前后独立SHA256核对 |
| `physical-final-tools/storage-ui/resume-390-baseline-complete-20261009/snapshot-8b81b2c8d275-328.zip` | 58890702 | 引用对应原audit输入hash；复制前后独立SHA256核对 |
| `physical-final-tools/storage-ui/resume-390-baseline-finalzip-v6-20261009/snapshot-8b81b2c8d275-768.zip` | 134923899 | 引用对应原audit输入hash；复制前后独立SHA256核对 |
| `physical-final-tools/storage-ui/resume-390-storage-complete-v6-20261009/snapshot-726cbd596403-328.zip` | 58918859 | 引用对应原audit输入hash；复制前后独立SHA256核对 |
| `physical-final-tools/storage-ui/resume-390-storage-complete-v6-20261009/snapshot-726cbd596403-768.zip` | 134950764 | 引用对应原audit输入hash；复制前后独立SHA256核对 |
| `round3-audit/missing-reference/ui-firstcollect-tools/missing-readonly136-v3/teacher-day136-1440.zip` | 18698148 | 引用对应原audit输入hash；复制前后独立SHA256核对 |

