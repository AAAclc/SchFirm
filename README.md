# 图码直通 SchFirm

**把嘉立创 EDA 原生工程和功能需求交给 AI，从查清引脚、编写固件到构建和复验，每一步都能回到图纸、源码与运行记录。**

[B6 安装与校验](evals/contest/install.md#b6) · [三道公开题](evals/contest/public-cases.md) · [目标验收表](ACCEPTANCE.md) · [模型记录](COMPATIBILITY.md) · [Skill 入口](skills/schfirm/SKILL.md) · `#嘉立创EDA AI生态热身赛`

**复现 B6 请固定 [源码 080785b](https://github.com/AAAclc/SchFirm/tree/080785bddf54259b890133073a568b6282d1355c)。** 多个候选都叫 `0.1.1`，请核对提交和两包摘要。[B6 验收](ACCEPTANCE.md#b6)区分本次离线复验、两场只读交付和早期三家模型的成绩。

| 想看 AI 完成什么 | 可以核对什么 |
| --- | --- |
| [从原理图追到固件](#快速体验) | 读取嘉立创 `.eprj3` 和相邻的 `sch/`，从连接器查到 MCU 引脚，再找到初始化和发送位置 |
| [给已有工程加功能](evals/contest/engineering.md) | 为 Dock V2 增加可选自检摘要，先复现测试失败，交付补丁，再核对四种日志和两份固件 |
| [在三款芯片上验收应用](evals/contest/v7-hal-migration.md) | 分看 STM32、GD32、CH32 的构建与回放，核对共同执行的场景和未覆盖的部分 |

开发与迁移示例沿用各自的受测版本。生成或修改工程还需要功能需求、可写副本及相应工具链。公开例程可离线验证，实板表现须另测。

## 从一个串口问题看图码如何对应

> **Dock V2 上电一阵才开始看串口，没有日志就能判断 TX 坏了吗？**

**预期判断**　还不能。这个版本在启动时调用一次自检，随后主循环只做延时。晚打开串口可能已错过日志。要区分启动时已发出与一直没有输出，需要确认板上镜像，并查看覆盖启动时刻的记录。

```mermaid
flowchart LR
    subgraph 固件
        A["main<br/>USART1 目标 115200"] --> B["app_selftest_run<br/>启动时调用一次"]
        B --> C["drv_uart1_write_str"]
        B --> D["返回后循环延时 500 ms"]
    end
    subgraph 原理图
        E["PA9 · P4.6"] --- F["J_UART1.3"]
    end
    C -->|"配置的 TX"| E
```

对照[原生工程](hardware/carrier_lqfp48_v2/SchFirm_Carrier_Dock_V2/SchFirm_Carrier_Dock_V2.eprj3)、[初始化和主循环](firmware/dock_v2_f103/src/main.c#L9-L24)、[自检输出](firmware/dock_v2_f103/src/app_selftest.c#L47)和[串口驱动](firmware/dock_v2_f103/src/drv_uart1.c#L9-L34)。图中展示的是设计连接与源码行为，实板信号待测。

## 换电脑先试这一题

复制 [skills/schfirm](skills/schfirm/) 到宿主的 Skill 目录，或解压独立包后让宿主直接读取 `schfirm/SKILL.md`。只要 AI 能读取文本，就可以用导出的网表、源码、日志和 `.ioc` 做分析。编辑需要文件写入权限。其他 18 项 Skill、Python、CubeMX 和硬件都是可选项。

> 请阅读 SchFirm 的 examples/f103_minimal_base.ioc，说明 USART1 的收发针脚和波特率。将波特率改为 57600，只在工作目录新建 uart-draft.ioc。保留其他内容，不生成代码，不连接设备。说明还能验证什么。

预期为 PA9 发送、PA10 接收，115200 改为 57600，只有 `USART1.BaudRate` 的值变化。原件不变。示例是自编片段，不能直接烧录。[编辑方法](skills/schfirm/references/ioc-editing.md)与 [HAL、外设和 CMake](skills/schfirm/references/stm32-hal-peripherals.md) 随包提供。

有 Python 3.11+ 时，在源码根目录运行以下命令。无需安装依赖。Linux、macOS 可使用 `python3`。

```text
python -I -B -S skills/schfirm/scripts/check_env.py
python -I -B -S skills/schfirm/scripts/check_ioc.py skills/schfirm/examples/f103_minimal_modified.ioc
python -I -B -S skills/schfirm/scripts/check_ioc.py skills/schfirm/examples/f103_bad_conflicts.ioc
python -I -B -S skills/schfirm/scripts/audit_project.py snapshot skills/schfirm/examples
```

第一条默认只读探测 STM32CubeMX / CubeIDE / CubeCLT / Arm GCC / GNU Make / STM32Cube 固件库与 DB，区分 `not_found`、`installed`、`discoverable`、`executable` 四态及独立能力（加 `--verify-launch` 才执行单次非 GUI CLI 探测）。`FOUND` 不代表程序已实跑、SDK 兼容或探针已连接。中间两条分别预期退出 0 和 1（支持 `--diff` 对比两份 `.ioc`）；完整 CLI 安装后还可用 `schfirm check-resources --from-ioc <copy.ioc> [--baseline-ioc <orig.ioc>]` 核验已登记芯片的引脚/映射/DMA 约束。最后一条 `audit_project.py` 提供只读工程快照（`snapshot`）、CubeMX/构建可移植性预检（`preflight`）、日志解析（`parse-cubemx-log`）、三模式工程比对（`compare-projects`）与构建产物归因（`compare-builds`）。

当前资源规则覆盖 STM32F103C8T6 / CBT6 的 LQFP48 封装，以及 STM32F411CEU6 的 UFQFPN48 封装和已登记外设。遇到表外信号时，资源检查会列出覆盖缺口。具体信号、DMA 和生成前要求见 [IOC 芯片资源规则](skills/schfirm/references/ioc-editing.md#芯片资源规则范围)。

**打包与安装**　[独立 Skill 包](evals/contest/install.md)含 16 项 Skill 文件、许可和校验清单。有 Python 3.11 或更高版本就能运行三个只读脚本。需要 `schfirm doctor`、`schfirm check-resources` 或原生网表查询时，使用同版[核心 ZIP 和安装说明](evals/contest/INSTALL-core.md)。核心 ZIP 还包含 wheel 和公开题材料。新增功能的验证结果单独记录，历史模型成绩沿用各自受测版本。

**生成前再读一次文件**　用 [0.1.1 核心包的三步检查](evals/contest/INSTALL-core.md#生成前复核)确认结构和资源报告都对应当前原件与副本。若同名文件被换掉，`schfirm gate-ioc` 会停止放行。只想看 AI 如何改动实际工程，可用源码中的 [F103 串口小工程配置](evals/cubemx-validation/fixtures/uartbench/uartbench.ioc)，将 USART3 从 9600 调为 57600，保留 PB10、PB11 和 SWD。该配置与上面的 USART1 教学片段分开。

## 快速体验

已有核心 ZIP 可按 [Windows 快速安装](evals/contest/INSTALL-core.md) 使用。需要自己打包时，见 [B6 固定提交构建步骤](evals/contest/install.md#b6)。

准备 Git、Python 3.11 或更高版本和 [uv](https://docs.astral.sh/uv/)。在 PowerShell 中用新目录复现 B6。若已在该提交的干净副本根目录，直接从 `uv sync` 开始。首次安装需要包源或缓存，以下查询无需模型账号、开发板、厂商 SDK 或配套 Skill。

```powershell
git clone https://github.com/AAAclc/SchFirm.git SchFirm-B6
Set-Location SchFirm-B6
git switch --detach 080785bddf54259b890133073a568b6282d1355c
uv sync --frozen
uv run --frozen schfirm --help
uv run --frozen schfirm read-netlist hardware/carrier_lqfp48_v2/SchFirm_Carrier_Dock_V2/SchFirm_Carrier_Dock_V2.eprj3 --component J_UART1 --pcb-only --compact
```

在 `data.query_result.matches[0].pin_rows` 找第 3 和第 4 针。预期分别是 `PA9 → P4.6` 和 `PA10 → P4.7`。请保留工程相邻的 `sch` 目录。只读网表无法证明固件已发送数据。

### 交给 AI 试一次

在干净的公开副本中，让支持本地工具的宿主读取 [SKILL.md](skills/schfirm/SKILL.md) 与按需加载的 [references](skills/schfirm/references/)。在仓库根目录复制以下问题。只向模型提供允许共享的公开材料，模型服务可能计费。

> 先读 skills/schfirm/SKILL.md。只读检查 hardware/carrier_lqfp48_v2/SchFirm_Carrier_Dock_V2/ 下的原生工程和 firmware/dock_v2_f103/src/。Dock V2 上电一阵才开始看串口，没有日志就能判断 TX 坏了吗？请用 uv run --frozen schfirm 查线，结合实际调用位置给出判断、未知项和下一步。不改文件、不构建、不操作设备。

这是引导体验。要独立检验回答是否随证据变化，请用[公开题的六份输入](evals/contest/public-cases.md)，让模型只看当次材料。[历史 DSH 复测](evals/contest/dsh-r2/results.md)的六场成绩仅适用于当时的候选和工具配置。B6 的[只读交付对照](evals/contest/re06-delivery/blind-results.md)检查另一项能力，即 AI 能否根据三款芯片的记录准确报告覆盖范围与遗漏。

| 题目 | 换一个条件再问 |
| --- | --- |
| [PUB-1 · 接口换线](evals/contest/public-cases.md#pub-1) | 只换参考网表，同一个 J6.3 的对端和差异清单会怎样变化？ |
| [PUB-2 · 启动日志](evals/contest/public-cases.md#pub-2) | 拿走源码，还能断言发送时机吗？ |
| [PUB-3 · 自检覆盖](evals/contest/public-cases.md#pub-3) | 只给最后一行，还能确定具体跳过了哪些测试吗？ |

## 五个基础案例

在仓库根目录运行。五例均应退出 0、JSON 顶层 `status` 为 `PASS`。继续对照表中的字段，不能只看退出码。

```powershell
# 1. 追踪原始 J6.3
uv run --frozen schfirm read-netlist hardware/PID_Balance_Car_3MCU_V7/验收/V7-sch.json --endpoint J6.3

# 2. 比较原生原理图与导出网表
uv run --frozen schfirm read-netlist hardware/PID_Balance_Car_3MCU_V7/PID_Balance_Car_3MCU_V7.eprj3 --compare hardware/PID_Balance_Car_3MCU_V7/验收/V7-sch.json

# 3. 在 Dock V2 原理图上按 Convert to PCB 属性筛选
uv run --frozen schfirm read-netlist hardware/carrier_lqfp48_v2/SchFirm_Carrier_Dock_V2/SchFirm_Carrier_Dock_V2.eprj3 --pcb-only --summary-only

# 4. 核对 Dock V2 资源分配
uv run --frozen schfirm check-resources evals/m2/dock_v2_resources.json

# 5. 只改线、保留位号，复查同一针脚
uv run --frozen schfirm read-netlist evals/m1/fixtures/swapped_v7_netlist.json --endpoint J6.3
```

| 案例 | 预期结果 |
| --- | --- |
| 1 | `data.query_result.pin.net` 为 `Trig_RX_SCL`，对端 J5.3、U1.6（A9） |
| 2 | `data.comparison.zero_diff` 为 true，`matched_pin_count` 为 172 |
| 3 | `data.summary.component_count` 为 34，`pin_count` 为 124，均来自原理图 |
| 4 | `data.verified_profile` 为 true，`conflict_count` 和 `unknown_count` 均为 0 |
| 5 | 同一针脚变为 `bluetooth_rx`，对端只有 U1.35（B10）。若仍返回案例 1 的对端，判为失败 |

### 紧凑网表

需要一次看全器件连接时，可给器件或端点查询加 `--compact`。

```powershell
uv run --frozen schfirm read-netlist hardware/PID_Balance_Car_3MCU_V7/验收/V7-sch.json --component J6 --compact
uv run --frozen schfirm read-netlist hardware/PID_Balance_Car_3MCU_V7/验收/V7-sch.json --endpoint J6.3 --compact
```

器件查询返回 [`component.v1` 针脚表](skills/schfirm/references/tools.md#compact)，每行保留全部对端。无法安全合并时，`warnings` 中的 `compact_fallback` 说明原因，保留完整原结构。端点查询仅去除 JSON 排版空白。原有脚本可继续使用默认输出。两种查询都可搭配 `--pcb-only`，不能同时请求整网、比较或摘要。显式指定 `--out` 时，文件与标准输出的 JSON 内容一致，文件保留缩进。

## 分层复测

| 层次 | 依赖和检查范围 |
| --- | --- |
| 基础 | 安装后运行默认 pytest。首次构建和安装测试 wheel 需要包源或缓存。包括公开三题、网表差分、资源检查、离线时序、V01–V06 离线闭环、目标 F 报告/基准核验与可移植集成检查。缺少可选依赖时会列出跳过原因 |
| 工程 | 宿主 clang、gcc 或 cc 可编译 C 驱动与模拟寄存器测试。构建 F103 另需 Arm GNU 工具链、CMake 3.21+、Ninja、STM32Cube F1 SDK。ELF 实查需要目标文件、readelf 和 nm |
| 扩展 | 授权平衡车归档、Arm GCC、xPack RISC-V GCC、WCH/GD32 厂商 SDK、Unicorn 离线回放环境与本机 Gemini 配套插件用于额外回放、目标 F 三芯迁移复现和发现测试。仅本机复用，无需向模型发请求 |
| CubeMX 真实闭环（显式开关） | 在具备授权归档、`STM32CubeMX`（含 `DB.6.0.150` 与 `STM32Cube_FW_F1_V1.8.6`）、Arm GCC 与 GNU Make 的本机，用 `--run-cubemx-e2e` 显式启用 `tests/integration/test_cubemx_balance_car_e2e.py`（默认与 `--require-full` 均不选中）。离线回归与实测脱敏记录见 [CubeMX 闭环验证汇总](evals/cubemx-validation/results.md)，不含硬件烧录与实板运行 |
| L3a 裸板真机实测（已授权专项） | 裸 `GD32F303CCT6` 核心板 + ST-Link V2（SWD 1 MHz），通过 `pyocd` + `GD32F30x_DFP 2.2.1` 完成 T07（`S3`/`S2`/`S1`）与目标 F（`v7_hal_gd32f303`）真机硅片实测，并捕获修复三芯冷启动自递归 `memset()` 缺陷（详见 [GD32 L3a 实测报告](evals/contest/l3-gd32-bench.md)）；底板外设（L3b）与整车运行（L4）保持 `NOT_RUN` |

```powershell
uv run --frozen pytest -ra
uv run --frozen ruff check --no-cache src tests skills/schfirm/scripts evals/contest/v7-hal/replay.py
```

历史 P4-T7 验收区分三层证据。公开副本覆盖只读查询、离线回放和工具缺失时的降级。获准使用的平衡车隔离副本覆盖了不同环节。C01–C05、C10 和 C11 完成生成、编译与产物核验。C09 核对旧版生成兼容性。C12 复验编译缺陷归因和失步拦截。未解释的 `CodeEngine:255` 等日志仍将生成标为 `CONDITIONAL_PASS`。缺匹配旧 DB 或固件的环境会停止生成，可按实际能力核对草稿或构建已有源码。平衡车实板烧录、通信和运行均为 `NOT_RUN`。见[P4-T7 发布验收](ACCEPTANCE.md#p4-t7-发布验收)和[工程补验记录](evals/cubemx-validation/results.md#p3-t5-与-p3-t6-补验)。

要验证完整环境，在具备依赖的干净副本运行以下命令。SDK 不在常规位置时设置 `STM32CUBE_F1_DIR` 指向含 `Drivers` 的目录。严格模式遇到缺依赖返回非零。未选择的用例不计通过，验全套时不要加筛选参数。

```powershell
cmake -S firmware/dock_v2_f103 --preset f103-dock-v2-debug
cmake --build firmware/dock_v2_f103/build/f103-dock-v2-debug
uv run --frozen pytest -ra --require-full
```

私人归档不随仓库分发。只有持有使用权时才在本地提供 `pid/平衡小车资料/che_pid/che_pid/PID_Project_Balance_Car.zip`，SHA-256 为 `ee20020e9f32d62a8d0faf71d1e50781718c1296696f6d8a385923cdaaf48a48`。提供损坏或不匹配的输入会失败。测试范围和环境差异见[验收表](ACCEPTANCE.md)。

## 能力和边界

- **AI 与工具分工**　AI 从需求和图纸推导接口与约束，获准后在副本中编写或修改固件，核对构建结果并跟进失败用例。CLI 负责读图、逐针对照、核查资源、归并日志与发现本机工具。可用 `uv run --frozen schfirm doctor --task schematic` 检查环境。
- **读图范围**　`--pcb-only` 在原理图中排除标记为不转 PCB 的器件。本例统计 34 件、124 条针脚记录，未读取 `.epcb2` 检查实际布线、铜层或 DRC。遇到缺页、歧义或不支持的图元请核对 `coverage_gaps`。资源检查仅覆盖给定分配表及 `checked_scope`。
- **离线成果**　[Dock V2](evals/m2/dock_v2_f103_build_report.md) 已交叉编译并运行宿主机替身；[T07 三份 SPL 基准](evals/contest/migration.md) 已完成 6/6 双目标交叉构建与离线逐帧回放；[V7 HAL 专项](evals/contest/v7-hal-migration.md)（另见[源工程审计](evals/m2/s1_balance_car_audit.md)）已完成原版 35/35 隔离重建、STM32F103/CH32V203/GD32F303 三芯原生 SDK 交叉构建与 Unicorn 指令级差分回放（`C0–C5a` 3/3 匹配，3 类反例拦截，Q1–Q3 源缺陷与 CH32 早期硅版勘误均已留证）。上述所有离线成果均 **不含 L3 台架观测或 L4 实板运行（NOT_RUN）**。
- **历史模型评测**　[首轮缺陷](docs/superpowers/specs/2026-12-15-schfirm-session-review-design.md)已保留。[B1-r4](evals/session-review/b1-r4-retest.md) 在 `7a39c27` 完成同版六场复验。[Q5](evals/session-review/q5-compact-evaluation.md) 的三场在 `fd9b739`，修复版 `2155044` 已复核 590 组等价性。三场网表截断合计从 10 次降至 1 次，未证明整体提速。
- **短问怎么用**　问“最可能是什么原因，先查哪里”即可得到快速诊断和证据短表。需要追调用链时补充“深入分析”，需要逐项覆盖和复测判据时要求“工程审计”。三种深度的只读权限相同。[T08 离线复核与 Q7 记录](evals/session-review/retest.md)已准备，正式会话 0/12，自然触发 0/2，提效待测。

[主设计](docs/superpowers/specs/2026-12-08-schfirm-design.md) · [开发计划](docs/superpowers/plans/2026-12-08-schfirm-implementation-plan.md) · [会话复验](docs/superpowers/plans/2026-12-15-schfirm-session-review-implementation-plan.md) · [配套清单](manifest.json) · [第三方说明](THIRD_PARTY_NOTICES.md) · [MIT](LICENSE)
