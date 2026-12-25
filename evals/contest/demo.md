# 图码直通 SchFirm 演示与复现手册

AI Agent 赛道（Agent / Skill / Workflow） · #嘉立创EDA AI生态热身赛

**本地试讲版，时长 04:16。** 对象是拿到原理图、固件和一段不完整日志的嵌入式开发者。视频用本轮公开工程的命令输出、主机记录和历史 AI 会话分镜回放。旁白为离线合成。尚未公开发布，未做实板测量，未提交作品。

## 版本和资料

- [公开复跑版本 71347b4](https://github.com/AAAclc/SchFirm/tree/71347b4bedf9e907dd4f4c08d5e9d20427d0be22)提供了命令、数据和历史记录。本地视频名为 `SchFirm-T10.mp4`，字幕为 `SchFirm-T10.srt`。配图 `Dock-V2-UART.png` 和 `Boot-window.png` 均来自同一次准备工作。媒体文件留在本地交接包。
- [DSH 第二轮记录](dsh-r2/results.md)来自受测提交 `3563cf3`，沿用该轮的[题面、输入摘要](dsh-r2/inputs.json)和[回答及动作](dsh-r2/dsh-public.json)。视频剪去了等待，画面给出相关会话的原耗时。六场合计 324.853 秒、87 次工具调用。片中没有重新调用模型。旧版 [Codex 六场](model-runs.md)单独登记。
- [官方比赛页面](https://oshwhub.com/activities/ai-hardware-tool-ecosystem)要求对照立项目标。提交页截图可确认项目名和赛道，未展示获批目标。下列字母沿用[仓库验收表](../../ACCEPTANCE.md)，收到原文再逐条校对。

## 试讲分镜

| 起点 | 画面与操作 | 可核对的结论 | 仓库目标 |
| --- | --- | --- | --- |
| 00:00 | 原题及公开的图纸、固件目录 | 晚开串口无日志，能否判断 TX 已坏 | C |
| 00:17 | PUB-2-A 首答及读取顺序 | AI 查入口、主函数、自检、驱动和网表 | G |
| 00:34 | 从 J_UART1 的两个返回行画出收发方向 | TX 由 PA9 经 P4.6 至 J_UART1.3，RX 由 J_UART1.4 经 P4.7 至 PA10 | A、C |
| 00:50 | [main.c](../../firmware/dock_v2_f103/src/main.c#L9-L24) 和 [自检](../../firmware/dock_v2_f103/src/app_selftest.c#L47) | 目标 115200。启动调用一次，随后每轮延时 500 ms | C |
| 01:07 | [同轮事件记录](bench.md)与发送曲线 | 主机启动发送 564 B，随后两个延时窗口新增 0 B。模拟时间不代表实物耗时 | C |
| 01:25 | PUB-2-B 移除三份源码再问 | 保留连线判断，发送时机未知，需对应固件和覆盖启动的采集 | G |
| 01:42 | 切换到 V7，原生工程与原始导出比较 | 172 针匹配，J6.3 的对端为 J5.3、U1.6 | A |
| 02:00 | 只换参考网表，查看结构化差异 | 170 针匹配，J4.4 与 J6.3 互换网络。合成样本未改变实物 | A |
| 02:17 | 对照 PUB-1-B 的三个受影响对端 | J5.3、U1.6、U1.35 自身网名不变，所接连接器针位变化 | A、G |
| 02:32 | 逐项查看 [PUB-3-A](fixtures/subset-4.txt) | 六项执行四项，跳过写入和故障注入，受阻零项 | G |
| 02:49 | 只给[汇总行](fixtures/summary.txt)再问 | 无法恢复跳过项名称及原因，应索取同轮明细 | G |
| 03:04 | 回顾 T05 隔离副本中注入的换算错误 | 固定输入 0x6666，实际 23°C，预期 25°C | D |
| 03:22 | 对比[修复补丁](engineering/temperature-fix.patch)和[回归](engineering.md) | 17000 恢复为 17500，原有五项回归通过。正常工程无需套补丁 | D |
| 03:39 | [六组迁移](migration.md)与[逐帧记录](migration/measurements.json) | 三个独立 SPL 样例各迁往两款目标，60 对帧一致。未做实板验证 | E |
| 03:56 | 返回公开仓库、安装与测试入口 | 五项工程测试核实三道题的事实，六场 AI 判断另查会话记录 | G |

## 复现画面

在新目录使用 PowerShell、Git、Python 3.11 及以上、uv。主机 C 回放需要 Clang、GCC 或 cc。首次同步可能下载依赖。执行时保留原生工程相邻的 `sch` 目录。

```powershell
git clone https://github.com/AAAclc/SchFirm.git
Set-Location SchFirm
git switch --detach 71347b4bedf9e907dd4f4c08d5e9d20427d0be22
uv sync --frozen
$dock = 'hardware/carrier_lqfp48_v2/SchFirm_Carrier_Dock_V2/SchFirm_Carrier_Dock_V2.eprj3'
$v7 = 'hardware/PID_Balance_Car_3MCU_V7/PID_Balance_Car_3MCU_V7.eprj3'
$ref = 'hardware/PID_Balance_Car_3MCU_V7/验收/V7-sch.json'
$pins = uv run --frozen schfirm read-netlist $dock --component J_UART1 --pcb-only --compact | ConvertFrom-Json
ConvertTo-Json -InputObject ($pins.data.query_result.matches[0].pin_rows[2..3]) -Depth 8 -Compress
Get-Content -Encoding utf8 firmware/dock_v2_f103/src/main.c | Select-Object -First 25
uv run --frozen pytest -ra -s evals/contest/bench/test_replay.py

$original = uv run --frozen schfirm read-netlist $v7 --compare $ref | ConvertFrom-Json
$original.data.comparison | Select-Object matched_pin_count,pin_diff_count,coverage_gap_count
$ref = 'evals/m1/fixtures/swapped_v7_netlist.json'
$changed = uv run --frozen schfirm read-netlist $v7 --compare $ref | ConvertFrom-Json
$LASTEXITCODE
$changed.data.comparison | Select-Object matched_pin_count,pin_diff_count,coverage_gap_count
$changed.data.comparison.pin_mismatches | ConvertTo-Json -Depth 8

Get-Content -Encoding utf8 evals/contest/fixtures/subset-4.txt
Get-Content -Encoding utf8 evals/contest/fixtures/summary.txt
uv run --frozen pytest -ra tests/integration/test_contest_public_cases.py
```

对换线样本预期退出 1，须同时核实 `pin_diff_count=2`、`coverage_gap_count=0` 和两条 `pin_mismatches`。若仅有执行错误就停下排查。回放与公开题测试在此环境分别通过 8 项与 5 项，两组与默认测试有重叠的可能，不合并计数。

要复核 AI 的结论，可先对照[三道公开题](public-cases.md)与[输入清单](fixtures/inputs.json)查每场能看到的文件。在评测之外阅读作答记录。实际复测时分开六个会话，只给当前题的材料和对应版本的 Skill，勿将本分镜或答案交给答题模型。工具权限、宿主和提示差异按[兼容性记录](../../COMPATIBILITY.md)单列。

## 正式发布前

1. 按获批原文核对每个目标，补齐要求展示的镜头。B 资源检查可运行 `uv run --frozen schfirm check-resources evals/m2/dock_v2_resources.json`，给定分配冲突 0、未知 0，本片未展示。F 的 [V7 HAL 专项](../m2/s1_balance_car_audit.md)仍缺完整双目标迁移及实板验证，E 的六组结果不能代替它。
2. 补拍建议优先保留真实操作过程。00:34 从输入命令拍到针脚返回。02:00 展示只更换对照文件、查看差异及退出码。若加长，重排字幕和时间点。另备 [T05 临时摘要需求、链接故障和运行偏差](engineering.md)、[T07 跨芯](migration.md)与 [S6 输入](s6-inputs.json)。S6 只有准备资料，尚无时延验收成绩。
3. 固定参赛作品提交、工具环境与用例。每家模型逐项附版本、运行方法、预期和原答。检查评委能否独立复现模型调用。核心包生成、工程测试和模型作答分别记录。
4. 经允许后再发布视频、同步 README 和验收表，核实 README 与视频发布信息均含完整话题。用未登录窗口复查仓库和视频，最后留存平台回执。
5. [GitHub Issues](https://github.com/AAAclc/SchFirm/issues)可收集试用反馈，暂未取得外部试用结果。建议仅提供公开题号、提交号、宿主与模型版本、预期、实际和脱敏输出，勿上传私有工程、密钥和绝对路径。用修复提交和复验结果关联原问题。
