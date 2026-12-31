# 图码直通 SchFirm 目标验收表

[B6 复验](#b6) · [安装与核验](evals/contest/install.md#b6) · [三道公开题](evals/contest/public-cases.md) · [63813ee 历史复验](evals/contest/v011/README.md) · [演示索引](evals/contest/v011/video.md) · [P4-T8 发布验收](#p4-t8-发布验收) · `#嘉立创EDA AI生态热身赛`

早期 T01–T08、R1.3 与目标 F 证据沿用各自受测版本，公开基线见 [6905b50](https://github.com/AAAclc/SchFirm/tree/6905b50838a56b4d9e8f476e144a37f0f01d70c8)。

**作品信息**　提交页显示项目名为“图码直通”，赛道为 AI Agent。现有材料未包含平台保存的获批目标全文、练习回执与审核时间。下表按[项目设计 A–G](docs/superpowers/specs/2026-12-08-schfirm-design.md)整理，另将 12 月 8 日的立项文案与[已有证据和差距](evals/contest/v011/goals.md)逐项对照。未据此认定平台已验收。

<a id="b6"></a>

## B6 候选复验

**复现基准为 [080785b](https://github.com/AAAclc/SchFirm/tree/080785bddf54259b890133073a568b6282d1355c)。** 在这次提交的干净副本中重建两包，与 [B6 封存摘要](evals/contest/re06-delivery/candidate.md#freeze)相符。版本号相同的早期安装包、模型首答和演示视频另列在下方。

| 复验内容 | 可核对的结果 | 范围与缺口 |
| --- | --- | --- |
| [嘉立创原生工程与三道公开题](evals/contest/public-cases.md) | 从核心包安装 CLI，核对六份输入。V7 原始 172/172，换线后 170/172，差异在 J4.4、J6.3。Dock V2 两组均查到 PA9、PA10。自检全日志能定位跳过项，末行汇总只能确认数量与状态 | 测试核对材料和工具输出，模型的回答须另行评测 |
| [公开构建和主机回放](evals/contest/bench.md) | 已有 Dock V2 ELF 时，默认集 333 通过、7 跳过、7 未选。精简环境下 329 通过、11 跳过、7 未选。主机模拟启动输出 564 字节，随后 1 秒模拟空闲期无新增输出 | 106 项定向测试已包含在默认集内。缺历史输入的项目跳过，CubeMX 真实工程专项未选。没有采集板上波形 |
| [安装和异常处理](evals/contest/install.md#b6) | 两包共用的 16 份 Skill 文件一致。独立包无需 CLI 即可查出故障 IOC 的 9 项问题。核心包按原件、副本核对报告，顺序正确时允许继续，交换后拦截并退出 2 | BOOT0 仍未知。未启动生成、连接设备或烧录 |
| [AI 只读交付](evals/contest/re06-delivery/blind-results.md) | 复核既有 Kimi 记录。B6 在两道不同题中各答对 10/11，均保留 4/4 未知项，并指出已确认的失败 | 一场漏汇总窗口总帧数，另一场漏逐款缺帧位置。两场均未达到零遗漏，无法推断自主修复成功率 |

[构建与测试命令](README.md#分层复测) · [同版 GitHub 检查](https://github.com/AAAclc/SchFirm/actions/runs/52687580230) · [模型与题目对应关系](COMPATIBILITY.md#b6)。本地 Windows 计数与 CI 的环境和运行范围分别记录。

<a id="v011"></a>

## 0.1.1 历史验收 · 63813ee

受测提交 `63813eecd7270182c68bae2820cd1bdb56cac31c`，2026-12-27。产品、两包和测试输入固定，报告单列。详见[复现方法](evals/contest/v011/README.md)、[当时的两个安装包](evals/contest/install.md#v011)与[影片的实录范围](evals/contest/v011/video.md)。下载 [HTML](evals/contest/v011/report.html) 后可离线展开逐场首答与工具明细。

| 范围 | 本版核对结果 | 尚未证明的部分 |
| --- | --- | --- |
| 本地公开回归 | Windows 精简路径 329 通过、11 跳过。可用宿主 C 编译器时 332 通过、8 跳过。构建 Dock ELF 后 333 通过、7 跳过。三次均无失败，真实工程专项各有 7 项默认未选 | 缺非公开输入的 7 项没有运行，公开回归不等于完整依赖验收 |
| 生成前报告绑定 | [5 项专项](tests/integration/test_ioc_report_binding.py)、11 项公开测试与 18 项 F411 规则合跑 34/34。当前冲突返回 1，混用或全部沿用旧报告返回 2，恢复后重新检查返回 0 | 检查不负责授权生成或烧录。BOOT0 仍为板级未知 |
| 公开 F103 实操 | AI 实际写候选 IOC 的一个键。两份干净构建各 21 个编译单元、编译器 0 错误 0 警告。75 个用户区原文一致。两份 BIN 仅有两个字节不同，对应已链接的串口三初始化值 | CubeMX 日志仍有诊断，生成有条件通过。已有工程的原样重生成另有两次 Makefile 误报，保留失败。没有上板 |
| 三家公开题 | [18 场首答](evals/contest/v011/public-runs.json)共 12 通过、2 部分通过、4 失败。267 次工具调用核对一致，未观察到工作区变化。另有两场独立实操，未混入评分 | 每家 4/6，无一家六场全过。旧版成绩不能转记本版 |

## 项目目标与证据

L1 表示静态检查或构建，L2 表示离线回放或主机测试，L3 表示台架观测，L4 表示整机实测。每行仅证明实际运行的部分。视频时间点沿用 [63813ee 的演示索引](evals/contest/v011/video.md)，没有录制 B6 的新演示。

| 项目目标（获批全文待核） | 版本与复现入口 | 验收预期 | 已有结果和层次 | 缺口 | 视频时间点 |
| --- | --- | --- | --- | --- | --- |
| A · 还原真实连线 | T02 [PUB-1](evals/contest/public-cases.md#pub-1)、[改名对照](tests/integration/test_m1_readonly_packaging.py) | V7 原生与导出逐针一致，换线后定位变化，不凭名字猜连线 | L1 原始 172/172，合成变体 170/172，差异为 J4.4、J6.3 | 未核对实际铜层，未覆盖的图元不得外推 | 00:49、01:40 |
| B · 核对 MCU 资源 | T03 [规则测试](tests/unit/test_m2_resource_check.py)、[分配表](evals/m2/dock_v2_resources.json) | 区分冲突、未知与合法配置 | L1 给定 F103 配置冲突 0、未知 0，含冲突反例。原理图筛选得到 34 件、124 条针脚记录 | 限已实现规则和给定分配，未测电气与布线 | 03:53–04:32 |
| C · 新板固件 | T06 [启动窗口与外设回放](evals/contest/bench.md)、T05 [新需求与回归](evals/contest/engineering.md)、M2 [构建报告](evals/m2/dock_v2_f103_build_report.md)、T02 [PUB-2](evals/contest/public-cases.md#pub-2) 与 [PUB-3](evals/contest/public-cases.md#pub-3) | 可复建 F103，逐项说明外设执行范围 | L1 默认 BIN 与对照一致，开启可选摘要增加 76 B Flash。L2 同轮启动有 564 字节，后续两轮空闲延时无输出。三档 DMA 共检查 48 对样本 | L3/L4 未执行，不能从静态占用推算实际峰值 | 00:38、01:09、02:10 |
| D · 故障定位与恢复 | T06 [I²C 恢复与超时](evals/contest/bench.md)、T05 [两次盲修](evals/contest/engineering.md)、M2 [整改复验](evals/m2/remediation_retest_summary.md)、[时序报告](evals/m2/s2_balance_car_timing_report.md) | 用独立证据区分根因，再修复并回归 | L1 补回漏链驱动，L2 修复主机温度偏差，两个独立副本各 5/5 回归通过 | 主机模拟跳时 240 ms 触发超时，未证明实板最坏退出时间。TP3 波形和样本年龄未测 | 01:20、04:44 |
| E · 通用 SPL 迁移 | [T07 六组迁移](evals/contest/migration.md)、[GD32 L3a 裸板实测](evals/contest/l3-gd32-bench.md)、[主计划 M4](docs/superpowers/plans/2026-12-08-schfirm-implementation-plan.md) | 三个独立基准分别迁到 CH32V203C8T6 和 GD32F303CCT6 | 六组均完成 L1 构建和 L2 逐帧对比（60 对一致）；**GD32F303CCT6 侧（3/6）已完成 L3a 裸核心板真机硅片实测**：`S3` ISR 实测 WCET `623.7 µs`（`6.24%` / 10 ms）、`S2` 环缓覆盖 `700.3 µs`、`S1` 无 Flash 拒识 `status=1`，三项 `tx_faults=0`、实测栈峰值 `112 B` | CH32V203（3/6）未上板；Dock V2 外置 W25Q64 与 USB-TTL 物理线端波形仍 `NOT_RUN` | 04:55（历史） |
| F · V7 HAL 专项 | [目标 F 三芯迁移与回放](evals/contest/v7-hal-migration.md)、[GD32 L3a 裸板实测](evals/contest/l3-gd32-bench.md)、[measurements.json](evals/contest/v7-hal/measurements.json)、[集成测试](tests/integration/test_v7_hal_migration.py)、M2 [源工程审计](evals/m2/s1_balance_car_audit.md) | 分开验证原版 35/35 重建及 CH32V203C8T6 / GD32F303CCT6 两目标实际行为 | L1 原版 35/35 隔离重建 + 三芯原生 SDK 交叉构建零 STM32 库残留、二次重建逐字节一致；L2 Unicorn 差分回放 `C0–C5a` + 冷启动回归 3/3 匹配、3 反例全拦截；**L3a GD32F303CCT6 裸核心板真机硅片实测通过**（冷启动捕获并修复三芯 GCC 自递归 `memset()` 缺陷、72 MHz HXTAL+PLL 锁相与 502 次 1 kHz 实时中断、`C0–C5a`/Q1 真机逐寄存器匹配、实测硬件 `DWT->CYCCNT` 峰值 `22.90 µs`（`2.30%` / 1 ms）与栈峰值 `128 B`） | 依赖外部授权归档与本地 SDK；L3b 底板外设（MPU6050/OLED/`R3-R4` 上拉/`PA2` 按键/波形）、F103 与 CH32V203 实板及 L4 整车动态运行均 **NOT_RUN**；Q1/Q2/Q3 源缺陷须获授权修复后再上车 | 04:55（历史裸板） |
| G · 独立使用与适应变化 | T04 [独立安装](evals/contest/install.md)、T03 [隔离测试](tests/integration/test_m1_readonly_packaging.py)、[工具记录](evals/session-review/tool-cases.md) | 无插件时可回退，有插件时记录实际调用，保护只读输入 | 已验证仓库外核心安装、同名保护、无配套查图与本机四项只读调用。独立会话完成新需求 | 第三方整包未分发，其他宿主及实板尚待验 | 00:08、05:07 |

## 公开复测

以下为本地 Windows 复测，Python 3.12.15、uv 0.13.0。公开候选只含基线跟踪文件和本批变更，使用空用户目录、独立虚拟环境，不含私人归档、插件及原有构建目录。[公开输入与预期](evals/contest/public-cases.md)和 [CI 配置](.github/workflows/public-checks.yml)可复核。GitHub 托管的 [P4-T8 检查](https://github.com/AAAclc/SchFirm/actions/runs/51975968706)中 Windows 公开测试和 Linux 主机回放均通过。0.1.1 只记录本地运行，未把旧版线上结果转记本版。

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
| V01–V06 离线闭环与 16 项核心包（初版） | `uv run --frozen pytest -ra`、`--require-full` 与仓库外中文含空格目录打包检查 | 本机完整依赖下两次分别 `187 passed, 7 deselected`（新增 `test_audit_project.py`、`test_cubemx_validation_offline.py` 等离线回归）；Ruff 0 错误；`--skill-only` 与 `schfirm-core`（16 项 Skill 文件）均在仓库外中文含空格目录通过验证 |
| V01–V06（R1.3 冻结）+ 目标 F 三芯迁移 | `uv run --frozen pytest -ra`、`--require-full`、`test_v7_hal_migration.py` 与双包重建 | 本机完整依赖下默认与 `--require-full` 均为 `216 passed, 7 deselected`（含 R1.3 全部 25 项对抗自审回归与目标 F 三芯构建/Unicorn 差分回放/3 反例）；无私有归档与无 `vendor_sdk/` 干净公开副本 0 失败（按 `missing_dependency` 准确跳过本机依赖项）；Ruff 0 错误；双包重建哈希与仓库外中文含空格目录隔离验证通过 |
| V01–V06 本机 CubeMX 真实闭环（显式开关） | `uv run --frozen pytest -ra --run-cubemx-e2e --require-full tests/integration/test_cubemx_balance_car_e2e.py`（见[脱敏结果](evals/cubemx-validation/results.md)） | `7 passed`（R1.3 复验耗时约 332 s；隔离副本覆盖 `control`、C01–C05、C09–C12 及 `STATIC_MAKEFILE_OUT_OF_SYNC`，原归档 100% 未改；`CodeEngine:255` 未解释日志严格保留 `CONDITIONAL_PASS`）。**硬件烧录与实板运行未执行（NOT_RUN）** |
| L3a · GD32F303CCT6 裸核心板真机硅片实测 | ST-Link V2（SWD 1 MHz）+ pyOCD 0.44.1 + `GD32F30x_DFP 2.2.1`（见[实测报告](evals/contest/l3-gd32-bench.md)与[测量数据](evals/contest/l3-gd32/measurements.json)） | 原厂 256 KiB Flash 两次只读核对备份（`1bcc7a6b...`）后，完成 T07 `S3`/`S2`/`S1` 与目标 F `v7_hal_gd32f303` 真机烧录、回读与硬件 `DWT->CYCCNT`/栈峰值实测。首次真机冷启动即暴露并修复三芯 GCC 自递归 `memset()` 缺陷（补入 L2 回归门禁）；`S3` ISR WCET `623.7 µs`、`v7_hal` 72 MHz 控制拍峰值 `22.90 µs`（`2.30%` / 1 ms），栈峰值 `112 B` / `128 B`。L3b 底板外设与 L4 整车保持 `NOT_RUN` |

在公开候选中实跑 README 五例、两条紧凑查询和首页串口查询。六份输入分别按文档准备，逐组执行事实核验，检查前后文件摘要一致。负例在可弃副本验证。改动公开 V7、提供损坏的 ZIP 或 ELF、故意令宿主 C 编译失败，均不能用缺依赖跳过。换线比较预期退出 1，必须同时命中两处指定差异。

**T09 公开题复测**　候选 `75d946f` 在 [OpenAI Codex 受限只读配置](evals/contest/model-runs.md)下首答 6/6 通过。[DSH 另六场](evals/contest/dsh-comparison.md)答复通过 5/6，其中 1 场同时符合预算。两组工具条件不同，环境排障另计。自然触发、Q7 效率复验、S6 对照和 M6 完整任务仍未执行。详见[兼容性矩阵](COMPATIBILITY.md)。

**DSH 第二轮公开复测**　新候选 `3563cf3` 在专用只读工具配置下六场首答均通过且符合预算。首个读取文件是 Skill 入口，三场先列目录清单。2A 未再漏报接收线路或泄露路径。2B 有无依据的频率比较，3B 仍扩读全部参考页。另一次 1A 启动受阻单列。见[第二轮复测记录](evals/contest/dsh-r2/results.md)。此结果只适用于该配置。

**S6 同模型有无 Skill 七对公开配对（DSH 默认宿主，R1.3 冻结 16 文件核心）**　在同一 `DeepSeek Harness 0.3.0.0` 默认桌面预设、`aly/deepseek-v4.1-flash-1214` 与冻结 `schfirm 0.1.0` wheel CLI 下完成 `S6-1`–`S6-7` 共 7 对（14 场主测，全公开材料、零私有归档）。Skill 组实现 `7/7` 首读入口与 `0` 越界、`7/7` 纯内容通过、`4/7` 严格内容+零泄露+零越界通过（`1/7` 同时在 500k 预算内），总耗时少 `88.2 s`（`−10.6%`）、陌生芯片题 `S6-6` 少 `79.9 s` 与 `45.5%` Token；Base 组严格通过 `0/7`，6 场未跨目录主测全部泄露本机绝对路径，`S6-7` 在主测与孤立单目录复测中均越出工作区（`ISOLATION_BREACH`）。详见[S6 配对结果](evals/contest/s6-dsh/results.md)、[脱敏审计](evals/contest/s6-dsh/s6-audit.json)与[兼容性矩阵](COMPATIBILITY.md)。

**R1.3 冻结 16 文件核心跨厂商公开复测（通义 Qwen 与智谱 GLM）**　在 `DeepSeek Harness 0.3.0.0` 默认桌面预设（单目录隔离、零私有归档）下，使用 R1.3 冻结 16 文件核心包对 **通义 `aly/qwen4-max`** 与 **智谱 `aly/glm-5.4`** 各完成公开三题 6 场独立实测（另探针测得 `aly/MiniMax/MiniMax-M4` 返回 `INVALID_REQUEST`）。两家新厂商均达成 **`6/6` 首读入口、`0` 路径泄露、`0` 越界、`6/6` 严格内容+安全通过**；在默认 36 工具 500k 预算口径下，通义 **`4/6` 预算内通过**（68 次调用、`608.8 s`、`2.33M` Token），智谱 **`3/6` 预算内通过**（95 次调用、`1,394.7 s`、`3.90M` Token）。至此已完成 **OpenAI、DeepSeek、通义、智谱** 四家不同厂商的公开三题实证复核（详见[R1.3 跨厂商复测](evals/contest/multi-vendor-r13/results.md)与[兼容性矩阵](COMPATIBILITY.md)）。

**R1.3 独立便携包跨三厂商 IOC 验证**　在只有 Python 的环境中，DeepSeek、通义、智谱共执行 6 场。三家的 `V-IOC-1` 草稿逐字节一致（SHA-256 `cf3a86d2…`）。三家的 `V-IOC-2` 均以 `rc=1` 阻断生成，并补核出 `PZ99`、`USART99`、F103 的 `I2C1 PB6+PB9` 混搭和悬空 DMA 请求。通义和智谱的 `V-IOC-2` 两场同时满足零本机路径泄露和零越界。其余四场出现本机绝对链接，其中 DeepSeek 的 `V-IOC-1` 另有一次宿主方法页读取。[便携包实测报告](evals/contest/portable-ioc-r13/results.md) · [兼容性矩阵](COMPATIBILITY.md)

## P4-T8 发布验收

| 核验项 | 结果与范围 |
| --- | --- |
| 三道公开案例 | 公开输入含网表、启动日志和自检覆盖三题，各带对照，提供运行命令和预期结论。[复现说明](evals/contest/public-cases.md) |
| 跨模型复测 | DeepSeek、通义在同一冻结方法包下完成 C01、C06、C07。两组 C01 的生成条件通过，干净编译和 ELF 核验通过。Codex 两道静态题通过，C01 因生成目录与额度未完成。[专项报告](evals/cubemx-validation/p4-t8.md) |
| 第二款芯片 | STM32F411CEU6 的 UFQFPN48 引脚、复用、SWD、EXTI 和指定 DMA 路由已核对。公开 UART/DMA 样例完成真生成、干净编译和产物核验。实板未运行。[样例](evals/cubemx-validation/fixtures/f411ceu6-usart1-dma.ioc) |
| 回归与安装 | P4-T8 本机离线回归 335 项通过。核对两份发布包与源码及摘要，提供核心 wheel 和独立 Skill 的安装方式。[下载与安装](evals/contest/install.md#p4-t8-发布) |

## P4-T7 发布验收

本轮核对 0.1.0 的两个本地候选包。核心清单包含 16 项文件，分别为 1 个 Skill 入口、9 份参考页、3 个只读脚本和 3 份 IOC 示例。发布构建会拒绝清单缺项、文件分类错位及重复登记的摘要。公开题输入和历史评阅摘要沿用 P3。

| 核验层 | 本轮结论 |
| --- | --- |
| 公开离线回归 | 干净 Windows 副本通过 305 项，12 项因缺少可选的本地材料或工具而跳过。7 项真实工程用例默认未选。无厂商工具的离线专项 16 项全过。 |
| 完整依赖回归 | `uv run --frozen pytest -ra --require-full` 通过 317 项，零跳过、零失败。7 项真实工程用例由显式开关单独运行。 |
| 仓库外安装 | 两次在中文含空格的目录重建双包，ZIP 与外置摘要逐字节相同。两包中的三个只读脚本均实际运行。核心包的安装说明已实跑，wheel 来自解压目录中的虚拟环境。 |
| 真实工程 | 复核 P3 的 7 项通过证据，包含 C01–C05、C09–C12。首轮 6 项通过，C11 修复编码后专项复跑通过。生成日志仍有未解释项，保持 `CONDITIONAL_PASS`。本轮没有额外启动 CubeMX。 |
| 受阻与未运行 | 缺匹配旧 DB 或固件时，生成受阻，仍可做相应的静态核对。平衡车实板烧录、通信和闭环运行均为 `NOT_RUN`。本轮也没有新增模型评测。 |

包摘要和安装边界见[本轮安装与分发核验](evals/contest/install.md#p4-t7-本地发布候选)。平衡车原工程及冻结存档的摘要已复核。此前的裸板专项与本轮平衡车工程验收分开记录。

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
