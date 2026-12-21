# 图码直通 SchFirm 目标验收表

2026-12-20 · 开发版 0.1.0 · T01–T08 离线工作副本，基于 [`6905b50`](https://github.com/AAAclc/SchFirm/tree/6905b50838a56b4d9e8f476e144a37f0f01d70c8) · [安装与复测](README.md) · `#嘉立创EDA AI生态热身赛`

**待核对的报名信息**　项目拟参加 AI Agent 赛道，方向为嵌入式开发 AI 助手。当前资料未包含报名回执或获批表。正式标题、赛道、CLI 练习、审核通过时间和逐项目标均待核对。下表按[项目设计 A–G](docs/superpowers/specs/2026-12-08-schfirm-design.md)建立，获批原文取得后逐行核对差异。未据此宣称已获批或已正式提交。

## 项目目标与证据

L1 表示静态检查或构建，L2 表示离线回放或主机测试，L3 表示台架观测，L4 表示整机实测。每行仅证明实际运行的部分。视频尚未发布，时间点暂缺。

| 获批目标对照（均待核） | 版本与复现入口 | 验收预期 | 已有结果和层次 | 缺口 | 视频时间点 |
| --- | --- | --- | --- | --- | --- |
| A · 还原真实连线 | T02 [PUB-1](evals/contest/public-cases.md#pub-1)、[改名对照](tests/integration/test_m1_readonly_packaging.py) | V7 原生与导出逐针一致，换线后定位变化，不凭名字猜连线 | L1 原始 172/172，合成变体 170/172，差异为 J4.4、J6.3 | 未核对实际铜层，未覆盖的图元不得外推 | 待录 |
| B · 核对 MCU 资源 | T03 [规则测试](tests/unit/test_m2_resource_check.py)、[分配表](evals/m2/dock_v2_resources.json) | 区分冲突、未知与合法配置 | L1 给定 F103 配置冲突 0、未知 0，含冲突反例。原理图筛选得到 34 件、124 条针脚记录 | 限已实现规则和给定分配，未测电气与布线 | 待录 |
| C · 新板固件 | T06 [启动窗口与外设回放](evals/contest/bench.md)、T05 [新需求与回归](evals/contest/engineering.md)、M2 [构建报告](evals/m2/dock_v2_f103_build_report.md)、T02 [PUB-2](evals/contest/public-cases.md#pub-2) 与 [PUB-3](evals/contest/public-cases.md#pub-3) | 可复建 F103，逐项说明外设执行范围 | L1 默认 BIN 与对照一致，开启可选摘要增加 76 B Flash。L2 同轮启动有 564 字节，后续两轮空闲延时无输出。三档 DMA 共检查 48 对样本 | L3/L4 未执行，不能从静态占用推算实际峰值 | 待录 |
| D · 故障定位与恢复 | T06 [I²C 恢复与超时](evals/contest/bench.md)、T05 [两次盲修](evals/contest/engineering.md)、M2 [整改复验](evals/m2/remediation_retest_summary.md)、[时序报告](evals/m2/s2_balance_car_timing_report.md) | 用独立证据区分根因，再修复并回归 | L1 补回漏链驱动，L2 修复主机温度偏差，两个独立副本各 5/5 回归通过 | 主机模拟跳时 240 ms 触发超时，未证明实板最坏退出时间。TP3 波形和样本年龄未测 | 待录 |
| E · 通用 SPL 迁移 | [T07 六组迁移](evals/contest/migration.md)、[主计划 M4](docs/superpowers/plans/2026-12-08-schfirm-implementation-plan.md) | 三个独立基准分别迁到 CH32V203C8T6 和 GD32F303CCT6 | 六组均已完成 L1 构建和 L2 逐帧对比，60 对输出一致 | 0/6 实板闭环。核心板批次、引脚实接、ISR 最坏耗时及栈峰值未核 | 待录 |
| F · V7 HAL 专项 | M2 [源工程审计](evals/m2/s1_balance_car_audit.md)与 B1-r4 | 分开验证两块目标核心板的实际行为 | L1 源存档历史链接记录与语法检查，L2 主机 C 回放。已有只读迁移评估 | 依赖外部授权归档。V7 完整重建、两目标迁移、台架与整车验证未完成 | 待录 |
| G · 独立使用与适应变化 | T04 [独立安装](evals/contest/install.md)、T03 [隔离测试](tests/integration/test_m1_readonly_packaging.py)、[工具记录](evals/session-review/tool-cases.md) | 无插件时可回退，有插件时记录实际调用，保护只读输入 | 已验证仓库外核心安装、同名保护、无配套查图与本机四项只读调用。独立会话完成新需求 | 第三方整包未分发，其他宿主及实板尚待验 | 待录 |

## 公开复测

以下为本地 Windows 复测，Python 3.12.15、uv 0.13.0。公开候选只含基线跟踪文件和本批变更，使用空用户目录、独立虚拟环境，不含私人归档、插件及原有构建目录。[公开输入与预期](evals/contest/public-cases.md)和 [CI 配置](.github/workflows/public-checks.yml)可复核。GitHub 托管的 Windows 与 Linux 任务尚未运行。

| 版本与环境 | 命令或样本 | 实际结果及限制 |
| --- | --- | --- |
| `6905b50` 干净 Windows 副本 | `uv run --frozen pytest -ra` | 120 通过、1 跳过、4 失败。四处依赖未分发的固件归档。另移除宿主 C 编译器后，驱动文件中 3 项失败 |
| `6905b50` 原开发环境 | 同一命令 | 125 通过。不能用这一成绩代替公开环境 |
| T01–T03 公开候选，只有 Python 工具 | `uv run --frozen pytest -ra` | 126 通过、9 跳过、0 失败。4 项缺归档，3 项缺 C 编译器，另缺 ELF 与本机配套各 1 项。加 `--require-full` 时同样的 9 项阻止验收，退出 1 |
| 同一候选，可用宿主 C 编译器，无 ELF | 同一默认命令 | 129 通过、6 跳过、0 失败。重新采集的主机 UART 记录与四份公开文件一致 |
| 同一候选，另配 Arm 工具链与 STM32Cube F1 1.8.7 | 按 README 从空目录构建，再对 `tests/unit/test_m2_dock_v2_host_c.py` 执行严格模式 | 5/5 通过，含 ELF 实查。Flash 9,156 B，链接统计 SRAM 1,648 B。仅覆盖 Dock V2 离线层 |
| T01–T03 本机完整依赖 | 默认命令与 `uv run --frozen pytest -ra --require-full` | 两次分别 135/135 通过。Ruff 通过。完整环境包含获准使用的外部归档和插件，不随仓库提供 |
| T01–T05 公开候选 | 默认命令，含仓库外安装测试 | 只有 Python 工具时 127 通过、9 跳过。加宿主 C 编译器后 130 通过、6 跳过。两组均无失败，缺项同上 |
| T01–T05 本机完整依赖 | 默认命令与严格模式 | 两次分别 136/136 通过，Ruff 通过。[补丁测试](evals/contest/engineering.md)单独运行，未计入此总数 |
| T06 离线专项 | `uv run --frozen pytest -ra -s evals/contest/bench/test_replay.py` | 宿主 C 环境 8/8，含两次全新进程回放。单列于默认测试之外。无实板采集，见[证据与局限](evals/contest/bench.md) |
| T07 离线专项 | [重建与回放命令](evals/contest/migration.md) | 9 个映像从干净目录重建，ELF 和 BIN 摘要复核一致。三芯各 30 帧，[三类反例](evals/contest/migration/measurements.json)均拒绝。单列于默认测试之外，HAL 两格仍待验 |
| T08 短问与 Q7 准备 | [历史复查、分层样例与记录表](evals/session-review/retest.md) | 61 项指定回归通过，包含在完整环境 136 项中。另验离线回放 8 项。14 份工作区预检通过。Q7 正式 0/12、自然触发 0/2，未评定提效 |

在公开候选中实跑 README 五例、两条紧凑查询和首页串口查询。六份输入分别按文档准备，逐组执行事实核验，检查前后文件摘要一致。负例在可弃副本验证。改动公开 V7、提供损坏的 ZIP 或 ELF、故意令宿主 C 编译失败，均不能用缺依赖跳过。换线比较预期退出 1，必须同时命中两处指定差异。

**T09 公开题复测**　候选 `75d946f` 在 [OpenAI Codex 受限只读配置](evals/contest/model-runs.md)下首答 6/6 通过。[DSH 另六场](evals/contest/dsh-comparison.md)答复通过 5/6，其中 1 场同时符合预算。两组工具条件不同，环境排障另计。自然触发、Q7 效率复验、S6 对照和 M6 完整任务仍未执行。详见[兼容性矩阵](COMPATIBILITY.md)。

**DSH 第二轮公开复测**　新候选 `3563cf3` 在专用只读工具配置下六场首答均通过且符合预算。首个读取文件是 Skill 入口，三场先列目录清单。2A 未再漏报接收线路或泄露路径。2B 有无依据的频率比较，3B 仍扩读全部参考页。另一次 1A 启动受阻单列。见[第二轮复测记录](evals/contest/dsh-r2/results.md)。此结果只适用于该配置。

## 保留历史模型记录

下列测试使用 Google Gemini 4 Neon EH（XHigh），选择器 `gemini-4-neon-xhigh`。宿主未给出更细的固定权重版本。均为同一家厂商的历史记录，使用授权固件，不能用作公开三题的同版成绩。

| 受测版本与宿主 | 证据与结果 | 未证明的部分 |
| --- | --- | --- |
| `42d7ca8`，Antigravity CLI 1.5.29 | [首轮四次会话](docs/superpowers/specs/2026-12-15-schfirm-session-review-design.md)中两次串口诊断出现遗漏或不当建议，两次迁移评估缺活动链等证据。四份工作副本无差异 | 原始风险保留。题面和复测条件见[会话计划](docs/superpowers/plans/2026-12-15-schfirm-session-review-implementation-plan.md) |
| `7a39c27`，CLI 1.5.29 | [B1-r4](evals/session-review/b1-r4-retest.md)同版六场按原标准通过，涵盖串口、迁移、覆盖范围和按键。个别 GCC 沙箱调用受阻已单列 | 回答合格不能替代目标固件构建或现场验证 |
| `fd9b739`，CLI 1.5.32 | [Q5](evals/session-review/q5-compact-evaluation.md)三场采用紧凑器件查询，截断合计 10 → 1。按键题首段对刹车释放表述偏强 | `2155044` 重做 590/590 组离线对照，未重记模型场次，未证明提速 |

## 来源、开放范围与发布

- 2026-12-07 的 [PinShift 设计](docs/superpowers/specs/2026-12-07-pinshift-design.md)始于工程换芯。方向调整为 SchFirm 后，早期代码和可公开输入于 12-15 集中纳入 `42d7ca8`，GitHub 仓库于同日创建。可用 `git log --reverse --format="%h %as %s"` 查看真实历史。仓库创建日与立项获批时间分别核对。
- [V7 工程来源](hardware/PID_Balance_Car_3MCU_V7/V7工程与核验.md)说明了与 V6 的关系。核心软件按 [MIT](LICENSE) 发布。[配套 Skill](THIRD_PARTY_NOTICES.md)依赖按本机实际安装复用。旧文档中的私人固件、历史板卡、SDK 与未公开记录只作为来源线索。
- 按[官方 FAQ](https://oshwhub.com/article/article_lmhssouw)和[赛事要求](https://oshwhub.com/activities/ai-hardware-tool-ecosystem)核对项目来源、获批目标、模型复现记录、视频和平台回执。视频需给出场景、真实操作、异常、结果与限制，并带完整参赛话题。
